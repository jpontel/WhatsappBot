"""Testes do repo de cota diária genérica (`permissoes_repo`)."""

import repo.permissoes_repo as permissoes_repo
from config import settings


def _reset(monkeypatch, tmp_path, nome="perm.db"):
    permissoes_repo._conn = None
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/{nome}")


async def test_debitar_uso_default_sem_config(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "limite_diario_default", 2)
    try:
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        erro = await permissoes_repo.debitar_uso("gerar-video", "5541999999999")
        assert erro is not None and "limite" in erro.lower()
    finally:
        permissoes_repo._conn = None


async def test_debitar_uso_override_global(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "limite_diario_default", 5)
    try:
        await permissoes_repo.definir_limite("gerar-video", None, 1)
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        erro = await permissoes_repo.debitar_uso("gerar-video", "5541999999999")
        assert erro is not None
    finally:
        permissoes_repo._conn = None


async def test_debitar_uso_override_pessoa_tem_prioridade_sobre_global(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "limite_diario_default", 5)
    try:
        await permissoes_repo.definir_limite("gerar-video", None, 1)
        await permissoes_repo.definir_limite("gerar-video", "5541999999999", 3)
        # a pessoa com override tem 3, não o global (1) nem o default (5)
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        erro = await permissoes_repo.debitar_uso("gerar-video", "5541999999999")
        assert erro is not None

        # outra pessoa sem override continua no global (1)
        assert await permissoes_repo.debitar_uso("gerar-video", "5541888888888") is None
        erro2 = await permissoes_repo.debitar_uso("gerar-video", "5541888888888")
        assert erro2 is not None
    finally:
        permissoes_repo._conn = None


async def test_devolver_uso_destrava_limite(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "limite_diario_default", 1)
    try:
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is not None

        await permissoes_repo.devolver_uso("gerar-video", "5541999999999")
        assert await permissoes_repo.debitar_uso("gerar-video", "5541999999999") is None
    finally:
        permissoes_repo._conn = None


async def test_debitar_uso_normaliza_numero_jid_completo_e_so_digitos(monkeypatch, tmp_path):
    _reset(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "limite_diario_default", 1)
    try:
        # debita com JID completo...
        assert (
            await permissoes_repo.debitar_uso("gerar-video", "5541999999999@s.whatsapp.net") is None
        )
        # ...e a MESMA pessoa, só em dígitos, já está sem saldo (bateu o teto de 1)
        erro = await permissoes_repo.debitar_uso("gerar-video", "5541999999999")
        assert erro is not None
    finally:
        permissoes_repo._conn = None


async def test_definir_limite_global_upsert_nao_duplica(monkeypatch, tmp_path):
    """Regressão: `numero=NULL` em SQLite não é único entre si (cada NULL é
    distinto) — se o sentinela de 'global' usasse NULL, duas chamadas de
    `definir_limite` criariam DUAS linhas em vez de atualizar uma, e a
    resolução pegaria qualquer uma (comportamento indeterminado)."""
    _reset(monkeypatch, tmp_path)
    try:
        await permissoes_repo.definir_limite("gerar-video", None, 10)
        await permissoes_repo.definir_limite("gerar-video", None, 2)

        conn = permissoes_repo._conexao()
        linhas = conn.execute(
            "SELECT limite_diario FROM limites WHERE feature = ?", ["gerar-video"]
        ).fetchall()
        assert len(linhas) == 1
        assert linhas[0]["limite_diario"] == 2
    finally:
        permissoes_repo._conn = None
