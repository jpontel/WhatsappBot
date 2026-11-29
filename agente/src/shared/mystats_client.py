"""Cliente MCP server-to-server para o MyStats (nutrição/peso/medidas).

Mesmo princípio de `shared/mcp_client.py` (chamar uma tool MCP sem o LLM
decidir sozinho os argumentos), mas apontando para o servidor MyStats — um
MCP diferente do servidor do próprio bot — e com Bearer token (D8 do
MyStats: o token do BOT é compartilhado entre todos os contatos; a
identidade de cada um vem do argumento `numero_whatsapp`, injetado pelos
wrappers em `tools.py` a partir da identidade confiável do turno, nunca
pelo LLM).
"""

import logging

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from config import settings

logger = logging.getLogger("google_adk.agente.mystats_client")


async def chamar_mystats(tool: str, args: dict) -> str:
    """Invoca uma tool do MyStats; devolve o texto (JSON) da resposta.

    Levanta exceção se a tool retornar erro. Quem chama normalmente faz
    `json.loads(...)` no retorno — ver wrappers em `tools/tools.py`.
    """
    headers = {"Authorization": f"Bearer {settings.mystats_mcp_token}"}
    async with streamablehttp_client(
        settings.mystats_mcp_url,
        headers=headers,
        timeout=settings.mystats_mcp_timeout_seg,
        sse_read_timeout=settings.mystats_mcp_sse_timeout_seg,
    ) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            resultado = await session.call_tool(tool, args)
    if getattr(resultado, "isError", False):
        raise RuntimeError(f"MyStats {tool} falhou: {resultado.content}")
    partes = [getattr(c, "text", "") for c in (resultado.content or [])]
    return "".join(partes)
