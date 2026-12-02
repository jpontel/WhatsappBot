"""Loop de polling das interações de geração de VÍDEO em andamento.

Mesmo padrão de `client/retry_pendencias.py`: um loop ÚNICO, de vida longa,
registrado 1x no startup do FastAPI (`main.py`, `lifespan()`), que varre uma
fila PERSISTIDA (`videos_pendentes_repo`) a cada ciclo e entrega via
`chamar_mcp("enviar_video", ...)` — fora do ciclo request/response do `/chat`
(ver docs/PLANO-gerar-video.md, Abordagem 1).

Como a interação é consultada só pelo `interaction_id` (sem estado do client
que a criou), a fila sobrevive a um restart do processo: a linha fica no
SQLite, o loop retoma o polling de onde parou.
"""

import asyncio
import base64
import logging

import httpx
from google import genai

from config import settings
from repo import permissoes_repo, videos_pendentes_repo
from shared.mcp_client import chamar_mcp

logger = logging.getLogger(__name__)

# Status terminais da Interactions API (ver google.genai.interactions.Interaction.status):
# "completed" é sucesso; os demais terminais são falha — não adianta insistir.
_STATUS_FALHA_TERMINAL = {"failed", "cancelled", "incomplete", "budget_exceeded"}


async def loop_poll_videos() -> None:
    """Loop infinito. Dorme ANTES do 1º ciclo e nunca morre: qualquer exceção
    de um ciclo é logada e o loop segue (mesmo contrato de `loop_retry`)."""
    while True:
        await asyncio.sleep(settings.video_poll_intervalo_seg)
        try:
            await _rodar_ciclo()
        except Exception:  # noqa: BLE001 - o loop jamais pode morrer
            logger.exception("Falha no ciclo de polling de vídeos")


async def _rodar_ciclo() -> None:
    """Uma varredura: processa as pendentes em SÉRIE (uma por vez)."""
    pendentes = await videos_pendentes_repo.listar_pendentes(settings.pendencia_lote_max)
    for p in pendentes:
        try:
            await _processar(p)
        except Exception:  # noqa: BLE001 - um item com erro não aborta o ciclo
            logger.exception("Falha ao processar vídeo pendente %s", p.get("id"))


async def _consultar_operacao(interaction_id: str):
    """Único ponto que toca a API de vídeo de verdade. A interação só precisa
    do `id` — funciona mesmo que o processo tenha reiniciado entre o disparo e
    a consulta (não depende de estado do client que a criou)."""
    client = genai.Client(api_key=settings.gemini_api_key)
    return await client.aio.interactions.get(interaction_id)


async def _processar(p: dict) -> None:
    """Re-tenta uma única pendência (já sob tratamento de erro do ciclo)."""
    try:
        interacao = await _consultar_operacao(p["interaction_id"])
    except Exception:  # noqa: BLE001 - falha de REDE/API consultando: tenta de novo no próximo ciclo
        logger.warning("Falha ao consultar interação %s", p["interaction_id"], exc_info=True)
        return None

    if interacao.status in _STATUS_FALHA_TERMINAL:
        await _desistir(p, motivo=f"a geração {interacao.status}")
        return None

    if interacao.status != "completed":
        await _registrar_tentativa_ou_desistir(p)
        return None

    video = interacao.output_video
    if not video:
        await _desistir(p, motivo="filtro de segurança bloqueou o vídeo")
        return None

    base64_video = await _bytes_do_video(video)
    try:
        await chamar_mcp(
            "enviar_video",
            {
                "jid": p["jid"],
                "mediaBase64": base64_video,
                "mimetype": video.mime_type or "video/mp4",
            },
        )
    except Exception:  # noqa: BLE001 - falha no ENVIO não conta tentativa: tenta de novo no próximo ciclo
        logger.warning(
            "Vídeo pronto mas falha ao entregar via MCP para %s — tenta de novo no próximo ciclo",
            p["jid"],
            exc_info=True,
        )
        return None

    await videos_pendentes_repo.resolver(p["id"])


async def _bytes_do_video(video) -> str:
    """`output_video.data` já vem em base64 (mesmo padrão de `output_audio.data`,
    já usado em `gerar_musica`); se só vier `uri`, baixa autenticado com a
    mesma API key."""
    if video.data:
        dados = video.data
        return dados if isinstance(dados, str) else base64.b64encode(dados).decode("utf-8")
    async with httpx.AsyncClient(
        timeout=60, headers={"x-goog-api-key": settings.gemini_api_key}
    ) as client:
        resp = await client.get(video.uri)
        resp.raise_for_status()
        return base64.b64encode(resp.content).decode("utf-8")


async def _registrar_tentativa_ou_desistir(p: dict) -> None:
    tentativas = await videos_pendentes_repo.incrementar_tentativa(p["id"])
    if tentativas < settings.video_poll_max_tentativas:
        return None
    await _desistir(p, motivo="demorou demais pra ficar pronto")


async def _desistir(p: dict, motivo: str) -> None:
    """Desiste: devolve a cota (a geração não saiu do forno, não é justo
    cobrar), apaga a pendência e avisa quem pediu — best-effort."""
    await permissoes_repo.devolver_uso("gerar-video", p["numero"])
    await videos_pendentes_repo.resolver(p["id"])
    try:
        await chamar_mcp(
            "enviar_texto",
            {
                "jid": p["jid"],
                "texto": f"😕 não consegui gerar seu vídeo dessa vez ({motivo}). Tenta de novo?",
            },
        )
    except Exception:  # noqa: BLE001 - aviso é best-effort, nunca derruba o ciclo
        logger.warning("Falha ao avisar %s sobre desistência do vídeo", p["jid"], exc_info=True)
