"""Fila persistida de interações de geração de VÍDEO em andamento.

`jid` (destino de ENTREGA, pode ser um GRUPO) e `numero` (quem teve a cota
debitada, sempre uma pessoa) são guardados SEPARADOS — se a desistência (estouro
de tentativas) devolvesse a cota usando `jid`, uma geração pedida num grupo
devolveria pro JID do grupo em vez de pra pessoa que gastou a cota.

`gerar_video`/`gerar_video_com_pessoas` disparam só o INÍCIO da operação (rápido)
e gravam uma linha aqui; `client/loop_poll_videos.py` varre essa fila em
background, faz o polling da operação e entrega via MCP quando terminar — fora
do ciclo request/response do `/chat` (ver docs/PLANO-gerar-video.md, Abordagem 1).

Sobrevive a um restart do processo: ao contrário de uma tarefa `asyncio` solta,
a linha fica no SQLite — o loop retoma o polling pelo `interaction_id` salvo.

Mesmo molde de `pendencias_repo`: conexão única, `threading.Lock`, timestamps no
fuso de `settings.timezone`, funções síncronas expostas via `asyncio.to_thread`.
Resolvido (entregue) ou desistido (estourou tentativas) = linha APAGADA — não há
status intermediário, só "pendente" (está na tabela) ou não.
"""

import asyncio
import json
import sqlite3
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from config import settings

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()


def _agora() -> str:
    return datetime.now(ZoneInfo(settings.timezone)).isoformat()


def _caminho_db() -> str:
    url = settings.database_url
    return url.split("///", 1)[1] if "///" in url else "agente.db"


def _migrar_coluna_antiga(conn: sqlite3.Connection) -> None:
    """`CREATE TABLE IF NOT EXISTS` não evolui uma tabela já existente — se o
    processo já tinha criado `videos_pendentes` com o nome antigo da coluna
    (`operation_name`, de antes da migração Veo→Interactions API), o INSERT
    quebraria com "no such column: interaction_id". Renomeia a coluna (sem
    perder as linhas) se encontrar o schema antigo."""
    colunas = {row[1] for row in conn.execute("PRAGMA table_info(videos_pendentes)")}
    if "operation_name" in colunas and "interaction_id" not in colunas:
        conn.execute("ALTER TABLE videos_pendentes RENAME COLUMN operation_name TO interaction_id")
        conn.commit()


def _conexao() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        conn = sqlite3.connect(_caminho_db(), check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """CREATE TABLE IF NOT EXISTS videos_pendentes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                jid TEXT NOT NULL,
                numero TEXT NOT NULL,
                interaction_id TEXT NOT NULL,
                prompt TEXT NOT NULL,
                nomes_pessoas TEXT,
                tentativas INTEGER NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL
            )"""
        )
        conn.commit()
        _migrar_coluna_antiga(conn)
        _conn = conn
    return _conn


def _criar_sync(
    jid: str, numero: str, interaction_id: str, prompt: str, nomes_pessoas: list[str] | None
) -> int:
    with _lock:
        conn = _conexao()
        nomes_json = json.dumps(nomes_pessoas) if nomes_pessoas else None
        cursor = conn.execute(
            """INSERT INTO videos_pendentes
               (jid, numero, interaction_id, prompt, nomes_pessoas, tentativas, criado_em)
               VALUES (?, ?, ?, ?, ?, 0, ?)""",
            [jid, numero, interaction_id, prompt, nomes_json, _agora()],
        )
        conn.commit()
        return cursor.lastrowid


def _listar_pendentes_sync(limite: int) -> list[dict]:
    with _lock:
        conn = _conexao()
        rows = conn.execute(
            "SELECT * FROM videos_pendentes ORDER BY criado_em ASC, id ASC LIMIT ?",
            [limite],
        ).fetchall()
        return [dict(r) for r in rows]


def _incrementar_tentativa_sync(id_: int) -> int:
    with _lock:
        conn = _conexao()
        conn.execute("UPDATE videos_pendentes SET tentativas = tentativas + 1 WHERE id = ?", [id_])
        conn.commit()
        row = conn.execute("SELECT tentativas FROM videos_pendentes WHERE id = ?", [id_]).fetchone()
        return row["tentativas"] if row else 0


def _resolver_sync(id_: int) -> None:
    with _lock:
        conn = _conexao()
        conn.execute("DELETE FROM videos_pendentes WHERE id = ?", [id_])
        conn.commit()


async def criar(
    jid: str,
    numero: str,
    interaction_id: str,
    prompt: str,
    nomes_pessoas: list[str] | None = None,
) -> int:
    return await asyncio.to_thread(_criar_sync, jid, numero, interaction_id, prompt, nomes_pessoas)


async def listar_pendentes(limite: int) -> list[dict]:
    return await asyncio.to_thread(_listar_pendentes_sync, limite)


async def incrementar_tentativa(id_: int) -> int:
    return await asyncio.to_thread(_incrementar_tentativa_sync, id_)


async def resolver(id_: int) -> None:
    """Entregue OU desistido (estourou tentativas) — linha sempre APAGADA."""
    await asyncio.to_thread(_resolver_sync, id_)


# Cria a tabela no import (como pendencias_repo/memoria_repo fazem).
_conexao()
