"""Testes da rota determinística de intenção de GERAÇÃO de VÍDEO (Veo).

Nome da rota é `geracao_video` (não `video`) de propósito: já existe uma rota
`video` para DOWNLOAD de vídeo de URL (YouTube/Twitter, `_RE_VIDEO_VERBO` =
baixa/download + URL obrigatória) — reusar a mesma chave misturaria as tools de
download com as de geração por IA num cardápio só. `_RE_VIDEO_NOUN` (já
existente, usado pelo download) é REUSADO aqui, não duplicado.
"""

import client.roteador as roteador


def _rota(msg, tem_imagem=False, eh_admin=False, registrado=True):
    return roteador.decidir_rota(msg, tem_imagem, eh_admin, registrado)


def test_gera_video_cai_na_rota_geracao_video():
    assert _rota("gera um vídeo de um gato surfando") == "geracao_video"


def test_cria_video_sem_acento_tambem_cai_na_rota():
    assert _rota("cria um video do cachorro correndo") == "geracao_video"


def test_pedido_de_imagem_nao_cai_na_rota_de_video():
    assert _rota("gera uma imagem de um gato") == "geracao_visual"


def test_pedido_de_musica_nao_cai_na_rota_de_video():
    assert _rota("compoe uma musica sobre o verao") == "musica"


def test_download_de_video_continua_caindo_na_rota_video_de_download():
    """Regressão: a rota de DOWNLOAD (verbo baixar/download + URL) não pode ser
    roubada pela nova rota de geração."""
    assert _rota("baixa esse vídeo http://youtube.com/watch?v=abc") == "video"


def test_tools_da_rota_geracao_video_tem_as_duas_tools():
    tools = roteador.tools_da_rota("geracao_video")
    assert "gerar_e_enviar_video" in tools
    assert "gerar_e_enviar_video_com_pessoas" in tools


def test_tools_da_rota_video_download_nao_ganhou_as_tools_de_geracao():
    tools = roteador.tools_da_rota("video")
    assert "gerar_e_enviar_video" not in tools
