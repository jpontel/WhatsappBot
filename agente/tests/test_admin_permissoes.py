"""Testes do endpoint administrativo `POST /admin/permissoes`.

Chamado direto (mesmo estilo de `test_chat_lock.py`) — sem subir servidor HTTP:
`x_admin_secret` é só um parâmetro de função normal quando chamada assim (o
FastAPI só o preenche a partir do header `X-Admin-Secret` em produção).
"""

from fastapi import HTTPException

import api.admin_permissoes as admin_permissoes
import repo.permissoes_repo as permissoes_repo
from config import settings
from schemas.permissoes import PermissaoRequest


def _mock_definir_limite(monkeypatch):
    chamadas = []

    async def fake(feature, numero, limite):
        chamadas.append((feature, numero, limite))

    monkeypatch.setattr(permissoes_repo, "definir_limite", fake)
    return chamadas


async def test_sem_secret_configurado_recusa_mesmo_header_vazio(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_secret", "")
    chamadas = _mock_definir_limite(monkeypatch)

    req = PermissaoRequest(feature="gerar-video", numero=None, limite=5)
    try:
        await admin_permissoes.definir_permissao(req, x_admin_secret="")
        assert False, "deveria ter recusado"
    except HTTPException as exc:
        assert exc.status_code == 401
    assert chamadas == []


async def test_secret_errado_recusa(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_secret", "segredo-certo")
    chamadas = _mock_definir_limite(monkeypatch)

    req = PermissaoRequest(feature="gerar-video", numero=None, limite=5)
    try:
        await admin_permissoes.definir_permissao(req, x_admin_secret="errado")
        assert False, "deveria ter recusado"
    except HTTPException as exc:
        assert exc.status_code == 401
    assert chamadas == []


async def test_secret_correto_grava_limite_global(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_secret", "segredo-certo")
    chamadas = _mock_definir_limite(monkeypatch)

    req = PermissaoRequest(feature="gerar-video", numero=None, limite=3)
    res = await admin_permissoes.definir_permissao(req, x_admin_secret="segredo-certo")

    assert res == {"status": "ok"}
    assert chamadas == [("gerar-video", None, 3)]


async def test_secret_correto_grava_limite_por_pessoa(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_secret", "segredo-certo")
    chamadas = _mock_definir_limite(monkeypatch)

    req = PermissaoRequest(feature="gerar-video", numero="5541999999999", limite=10)
    res = await admin_permissoes.definir_permissao(req, x_admin_secret="segredo-certo")

    assert res == {"status": "ok"}
    assert chamadas == [("gerar-video", "5541999999999", 10)]
