"""Cota diária GENÉRICA por (feature, numero), admin-configurável via `/permissoes`.

Duas tabelas: `limites` (override por pessoa OU padrão global da feature) e
`uso_diario` (contador por dia corrido, fuso de `settings.timezone`).
`debitar_uso` é a ÚNICA operação de leitura+escrita, atômica (mesmo lock) — não
duas chamadas separadas de "checar" e "incrementar", que abririam uma janela de
corrida entre duas gerações quase simultâneas da mesma pessoa.

`numero` é sempre normalizado com `rosto_repo.normalizar_numero` (mesma função
já usada no resto do código) — sem isso, um número gravado como JID completo e
lido como dígitos puros (ou vice-versa) nunca bateria, e o override por pessoa
falharia silenciosamente, caindo sempre no default.

Padrão global da feature é gravado com o sentinela `_GLOBAL` (não `NULL`): em
SQLite, colunas de PRIMARY KEY com `NULL` não são únicas entre si (cada `NULL`
é distinto para fins de unicidade) — usar `NULL` como "sem override de pessoa"
deixaria `definir_limite(feature, None, ...)` criar uma linha nova a cada
chamada em vez de atualizar, e a leitura pegaria uma linha arbitrária.

Segue o molde de `pendencias_repo`/`rosto_repo`: conexão única,
`threading.Lock`, funções síncronas expostas ao resto do código (async) via
`asyncio.to_thread`.
"""

import asyncio
import sqlite3
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from config import settings
from repo.rosto_repo import normalizar_numero

_GLOBAL = "*"

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()


def _hoje() -> str:
    return datetime.now(ZoneInfo(settings.timezone)).date().isoformat()


def _caminho_db() -> str:
    url = settings.database_url
    return url.split("///", 1)[1] if "///" in url else "agente.db"


def _conexao() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        conn = sqlite3.connect(_caminho_db(), check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """CREATE TABLE IF NOT EXISTS limites (
                feature TEXT NOT NULL,
                numero TEXT NOT NULL,
                limite_diario INTEGER NOT NULL,
                PRIMARY KEY (feature, numero)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS uso_diario (
                feature TEXT NOT NULL,
                numero TEXT NOT NULL,
                data TEXT NOT NULL,
                contagem INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (feature, numero, data)
            )"""
        )
        conn.commit()
        _conn = conn
    return _conn


def _resolver_limite(conn: sqlite3.Connection, feature: str, numero: str) -> int:
    """Pessoa (override) > padrão global da feature > default de código."""
    row = conn.execute(
        "SELECT limite_diario FROM limites WHERE feature = ? AND numero = ?",
        [feature, numero],
    ).fetchone()
    if row:
        return row["limite_diario"]
    row = conn.execute(
        "SELECT limite_diario FROM limites WHERE feature = ? AND numero = ?",
        [feature, _GLOBAL],
    ).fetchone()
    if row:
        return row["limite_diario"]
    return settings.limite_diario_default


def _debitar_uso_sync(feature: str, numero_bruto: str) -> str | None:
    numero = normalizar_numero(numero_bruto)
    with _lock:
        conn = _conexao()
        limite = _resolver_limite(conn, feature, numero)
        hoje = _hoje()
        row = conn.execute(
            "SELECT contagem FROM uso_diario WHERE feature = ? AND numero = ? AND data = ?",
            [feature, numero, hoje],
        ).fetchone()
        contagem = row["contagem"] if row else 0
        if contagem >= limite:
            return f"Limite diário de {feature} atingido ({limite}/dia) — tenta de novo amanhã."
        if row:
            conn.execute(
                "UPDATE uso_diario SET contagem = contagem + 1 "
                "WHERE feature = ? AND numero = ? AND data = ?",
                [feature, numero, hoje],
            )
        else:
            conn.execute(
                "INSERT INTO uso_diario (feature, numero, data, contagem) VALUES (?, ?, ?, 1)",
                [feature, numero, hoje],
            )
        conn.commit()
        return None


def _devolver_uso_sync(feature: str, numero_bruto: str) -> None:
    """Desfaz um débito (ex.: geração que nunca terminou) — nunca deixa negativo."""
    numero = normalizar_numero(numero_bruto)
    with _lock:
        conn = _conexao()
        conn.execute(
            "UPDATE uso_diario SET contagem = MAX(contagem - 1, 0) "
            "WHERE feature = ? AND numero = ? AND data = ?",
            [feature, numero, _hoje()],
        )
        conn.commit()


def _definir_limite_sync(feature: str, numero_bruto: str | None, limite: int) -> None:
    """`numero_bruto=None` grava o padrão GLOBAL da feature (sentinela `_GLOBAL`)."""
    numero = _GLOBAL if numero_bruto is None else normalizar_numero(numero_bruto)
    with _lock:
        conn = _conexao()
        conn.execute(
            """INSERT INTO limites (feature, numero, limite_diario) VALUES (?, ?, ?)
               ON CONFLICT (feature, numero) DO UPDATE SET limite_diario = excluded.limite_diario""",
            [feature, numero, limite],
        )
        conn.commit()


async def debitar_uso(feature: str, numero: str) -> str | None:
    """Atômico: resolve o limite, confere o uso de hoje E incrementa — nunca em
    duas chamadas separadas. Retorna `None` se pôde debitar, ou a mensagem de
    erro (limite atingido) sem debitar nada."""
    return await asyncio.to_thread(_debitar_uso_sync, feature, numero)


async def devolver_uso(feature: str, numero: str) -> None:
    await asyncio.to_thread(_devolver_uso_sync, feature, numero)


async def definir_limite(feature: str, numero: str | None, limite: int) -> None:
    await asyncio.to_thread(_definir_limite_sync, feature, numero, limite)


# Cria a tabela/índices no import (como pendencias_repo/memoria_repo fazem).
_conexao()
