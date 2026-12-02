"""Testes da fila persistida de operações de vídeo (Veo) em andamento."""

import json

import repo.videos_pendentes_repo as videos_pendentes_repo
from config import settings


def _reset(monkeypatch, tmp_path, nome="videos.db"):
    videos_pendentes_repo._conn = None
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/{nome}")


async def test_criar_e_listar_pendentes(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    try:
        id_ = await videos_pendentes_repo.criar(
            jid="5541999999999@s.whatsapp.net",
            numero="5541999999999",
            operation_name="operations/abc123",
            prompt="um gato surfando",
            nomes_pessoas=["Ana"],
        )
        assert isinstance(id_, int)

        pendentes = await videos_pendentes_repo.listar_pendentes(10)
        assert len(pendentes) == 1
        p = pendentes[0]
        assert p["jid"] == "5541999999999@s.whatsapp.net"
        assert p["numero"] == "5541999999999"
        assert p["operation_name"] == "operations/abc123"
        assert p["prompt"] == "um gato surfando"
        assert json.loads(p["nomes_pessoas"]) == ["Ana"]
        assert p["tentativas"] == 0
    finally:
        videos_pendentes_repo._conn = None


async def test_criar_jid_de_grupo_difere_do_numero_debitado(monkeypatch, tmp_path):
    """`jid` (destino de entrega) pode ser um GRUPO; `numero` (quem teve a cota
    debitada) é sempre a pessoa que pediu — os dois precisam ficar separados,
    senão a devolução de cota na desistência vai pro alvo errado (bloqueante).
    """
    _reset(monkeypatch, tmp_path)
    try:
        await videos_pendentes_repo.criar(
            jid="123456-group@g.us",
            numero="5541999999999",
            operation_name="op",
            prompt="p",
        )
        p = (await videos_pendentes_repo.listar_pendentes(10))[0]
        assert p["jid"] == "123456-group@g.us"
        assert p["numero"] == "5541999999999"
    finally:
        videos_pendentes_repo._conn = None


async def test_criar_sem_pessoas_grava_nulo(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    try:
        await videos_pendentes_repo.criar(
            jid="j", numero="n", operation_name="op", prompt="p", nomes_pessoas=None
        )
        pendentes = await videos_pendentes_repo.listar_pendentes(10)
        assert pendentes[0]["nomes_pessoas"] is None
    finally:
        videos_pendentes_repo._conn = None


async def test_incrementar_tentativas(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    try:
        id_ = await videos_pendentes_repo.criar(
            jid="j", numero="n", operation_name="op", prompt="p"
        )
        assert await videos_pendentes_repo.incrementar_tentativa(id_) == 1
        assert await videos_pendentes_repo.incrementar_tentativa(id_) == 2
    finally:
        videos_pendentes_repo._conn = None


async def test_resolver_remove_linha(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    try:
        id_ = await videos_pendentes_repo.criar(
            jid="j", numero="n", operation_name="op", prompt="p"
        )
        assert len(await videos_pendentes_repo.listar_pendentes(10)) == 1

        await videos_pendentes_repo.resolver(id_)
        assert len(await videos_pendentes_repo.listar_pendentes(10)) == 0
    finally:
        videos_pendentes_repo._conn = None


async def test_listar_pendentes_ordem_mais_antiga_primeiro(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    try:
        id1 = await videos_pendentes_repo.criar(
            jid="j1", numero="n1", operation_name="op1", prompt="p1"
        )
        id2 = await videos_pendentes_repo.criar(
            jid="j2", numero="n2", operation_name="op2", prompt="p2"
        )
        pendentes = await videos_pendentes_repo.listar_pendentes(10)
        assert [p["id"] for p in pendentes] == [id1, id2]
    finally:
        videos_pendentes_repo._conn = None
