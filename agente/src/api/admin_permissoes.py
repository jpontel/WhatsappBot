"""Endpoint administrativo pra configurar a cota diária genérica por feature.

A rede do agente é mais larga que a do `/chat` (compartilhada com outro
projeto via Docker) — este é um endpoint de ESCRITA administrativa, então,
diferente de `/chat`/`/health`/`/logs`, exige um segredo compartilhado no
header `X-Admin-Secret` (o `whatsapp-bot` manda o mesmo valor do seu `.env`).
`admin_api_secret` vazio recusa SEMPRE (fail-safe: não existe "sem segredo
configurado = aberto").
"""

from fastapi import APIRouter, Header, HTTPException

from config import settings
from repo import permissoes_repo
from schemas.permissoes import PermissaoRequest

router = APIRouter()


@router.post("/admin/permissoes")
async def definir_permissao(
    req: PermissaoRequest, x_admin_secret: str = Header(default="")
) -> dict:
    if not settings.admin_api_secret or x_admin_secret != settings.admin_api_secret:
        raise HTTPException(status_code=401, detail="não autorizado")
    await permissoes_repo.definir_limite(req.feature, req.numero, req.limite)
    return {"status": "ok"}
