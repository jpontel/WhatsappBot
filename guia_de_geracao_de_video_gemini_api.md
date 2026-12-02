# Guia de Estruturação: Geração de Vídeo na API do Gemini

Este documento resume a arquitetura recomendada pela documentação mais atualizada da API do Gemini para geração de vídeo, substituindo o fluxo descontinuado do **Veo** (`generate_videos` / `:predictLongRunning`).

---

## 1. Modelos Vigentes

| Modelo | ID do Modelo | Caso de Uso Principal |
| :--- | :--- | :--- |
| **Gemini Omni 1.2 Flash** | `gemini-omni-1.2-flash` | Geração rápida de clipes de vídeo (texto para vídeo, imagem para vídeo, referências de personagem e edição conversacional). |
| **Genie 4** | `genie-4` | Geração interativa / em tempo real (requer plano pago). |

> **Nota de migração:** Modelos da família `veo-3.1-*` foram descontinuados em outubro de 2026. Qualquer chamada ao método `models.generate_videos` ou ao endpoint REST `:predictLongRunning` retornará `404 NOT_FOUND`.

---

## 2. Nova Arquitetura: Interactions API

Ao contrário do Veo, o **Gemini Omni 1.2 Flash** opera sobre a **Interactions API** (`client.interactions`).

### Principais mudanças estruturais:
1. **Endpoint/Método:** Utiliza `client.interactions.create(...)` (e `client.interactions.get(...)` quando executado em segundo plano).
2. **Entrada Multimodal (`input`):** Aceita tanto uma string simples (texto para vídeo) quanto uma lista estruturada combinando imagens (`type: "image"`) e instruções (`type: "text"`).
3. **Configuração de Saída (`response_format`):** Substitui o antigo `GenerateVideosConfig`. É aqui que se definem tipo de mídia, proporção, resolução e duração.
4. **Continuidade (Multi-turn):** Como cada geração retorna um `id` de interação, você pode encadear edições subsequentes passando `previous_interaction_id`.

---

## 3. Parâmetros de `response_format`

Para solicitar a saída em vídeo, o objeto `response_format` deve conter `"type": "video"` e os parâmetros suportados:

* **`type`** *(obrigatório)*: `"video"`
* **`aspect_ratio`**: `"16:9"` (padrão) ou `"9:16"`
* **`resolution`**: `"360p"`, `"720p"` (padrão), `"1080p"` ou `"4k"`
* **`duration`**: String de `"3s"` a `"15s"` (padrão: `"10s"`)

---

## 4. Uso de Imagens de Referência

No Gemini Omni, não existe mais a classe `VideoGenerationReferenceImage` nem `reference_type=ASSET`. Em vez disso:
* Você envia as imagens diretamente na lista `input` como itens `{"type": "image", ...}`.
* **Limites:** Até **6 imagens de referência** no total, sendo no máximo **3 imagens por personagem** para até **2 personagens** distintos.
* **Papel da imagem:** Descreva explicitamente no `prompt` o papel de cada imagem enviada (ex.: *"Use o rosto da primeira imagem como o personagem principal..."*).

---

## 5. Exemplo de Implementação em Python (`google-genai`)

Abaixo está a estrutura recomendada para substituir a função `_iniciar_video_operacao` no seu projeto, incluindo suporte a execução assíncrona no `asyncio` e modo em segundo plano (`background=True`):

```python
import asyncio
import base64
from google import genai


def _montar_input_omni(prompt: str, fotos: list[dict] | None = None) -> str | list[dict]:
    """Monta o payload de entrada para o Gemini Omni 1.2 Flash."""
    if not fotos:
        return prompt

    itens: list[dict] = []
    for foto in fotos:
        itens.append(
            {
                "type": "image",
                "data": foto["base64"],
                "mime_type": foto.get("mimetype") or "image/jpeg",
            }
        )

    itens.append({"type": "text", "text": prompt})
    return itens


async def iniciar_geracao_video(
    prompt: str,
    fotos: list[dict] | None = None,
    aspect_ratio: str = "16:9",
    resolution: str = "720p",
    duration: str = "10s",
):
    """
    Inicia a geração de vídeo usando a Interactions API com gemini-omni-1.2-flash.
    Usa `background=True` para não bloquear até a conclusão, permitindo polling posterior.
    """
    client = genai.Client(api_key=settings.gemini_api_key)
    payload_input = _montar_input_omni(prompt, fotos)

    def _chamar_api():
        return client.interactions.create(
            model="gemini-omni-1.2-flash",
            input=payload_input,
            background=True,
            response_format={
                "type": "video",
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "duration": duration,
            },
        )

    # Executa em thread separada para manter o loop asyncio não-bloqueante
    return await asyncio.to_thread(_chamar_api)


async def verificar_e_baixar_video(interaction_id: str, caminho_saida: str = "saida.mp4") -> str | None:
    """Consulta o status da interação e salva o arquivo .mp4 quando concluído."""
    client = genai.Client(api_key=settings.gemini_api_key)

    interaction = await asyncio.to_thread(client.interactions.get, interaction_id)

    if interaction.status == "completed":
        for output in interaction.outputs:
            if getattr(output, "type", None) == "video":
                video_bytes = base64.b64decode(output.data) if isinstance(output.data, str) else output.data
                with open(caminho_saida, "wb") as f:
                    f.write(video_bytes)
                return caminho_saida

    return None
```

---

## 6. Checklist de Migração

- [ ] Atualizar a variável de ambiente/configuração `gemini_video_model` para `gemini-omni-1.2-flash`.
- [ ] Atualizar o pacote `google-genai` para a versão mais recente (`pip install -U google-genai`).
- [ ] Remover imports e tipagens exclusivas do Veo (`GenerateVideosConfig`, `VideoGenerationReferenceImage`, `GenerateVideosOperation`, `PersonGeneration`).
- [ ] Substituir `client.aio.models.generate_videos` por `client.interactions.create`.
- [ ] Atualizar o worker/polling que acompanhava `operations.get(operation)` para consultar `client.interactions.get(interaction.id)` e extrair `output.data` do item com `type == "video"`.