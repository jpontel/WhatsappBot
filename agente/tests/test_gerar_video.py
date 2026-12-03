"""Testes das tools de geração de vídeo — disparo assíncrono + cota.

Padrão de mock igual ao resto do arquivo de tools: o ÚNICO ponto que toca a API
de verdade (`_iniciar_video_interacao`) é substituído; cota (`permissoes_repo`) e
fila de entrega (`videos_pendentes_repo`) também são mockadas — aqui testamos só
o CONTRATO (debita/devolve cota na hora certa, grava a pendência certa), não a
chamada real à API.
"""

from contextlib import contextmanager

import repo.permissoes_repo as permissoes_repo
import repo.rosto_repo as rosto_repo
import repo.videos_pendentes_repo as videos_pendentes_repo
import shared.request_context as rc
import tools.tools as tools


@contextmanager
def _ident(numero, eh_admin=False, registrado=True):
    tk = rc.definir(numero, eh_admin, registrado)
    try:
        yield
    finally:
        rc.limpar(tk)


class _FakeInteracao:
    def __init__(self, id_):
        self.id = id_


def _mock_debitar(monkeypatch, retorno=None):
    chamadas = []

    async def fake(feature, numero):
        chamadas.append((feature, numero))
        return retorno

    monkeypatch.setattr(permissoes_repo, "debitar_uso", fake)
    return chamadas


def _mock_devolver(monkeypatch):
    chamadas = []

    async def fake(feature, numero):
        chamadas.append((feature, numero))

    monkeypatch.setattr(permissoes_repo, "devolver_uso", fake)
    return chamadas


def _mock_criar_pendente(monkeypatch):
    chamadas = []

    async def fake(**kwargs):
        chamadas.append(kwargs)
        return 1

    monkeypatch.setattr(videos_pendentes_repo, "criar", fake)
    return chamadas


def _mock_buscar_contato(monkeypatch, mapa):
    async def fake(nome):
        return {"contatos": mapa.get(nome, [])}

    monkeypatch.setattr(tools, "buscar_contato", fake)


# --- gerar_e_enviar_video (texto puro) ---------------------------------------


async def test_gerar_video_limite_atingido_nao_dispara(monkeypatch):
    _mock_debitar(monkeypatch, retorno="Limite diário de gerar-video atingido (5/dia).")
    chamou = []

    async def fake_iniciar(*a, **k):
        chamou.append(True)
        return _FakeInteracao("op/1")

    monkeypatch.setattr(tools, "_iniciar_video_interacao", fake_iniciar)

    with _ident("U"):
        res = await tools.gerar_e_enviar_video("um gato surfando", "JID")

    assert "erro" in res and "Limite" in res["erro"]
    assert not chamou


async def test_gerar_video_ok_debita_cota_e_grava_pendencia(monkeypatch):
    debitos = _mock_debitar(monkeypatch, retorno=None)
    pendencias = _mock_criar_pendente(monkeypatch)

    async def fake_iniciar(prompt, fotos=None, duracao_segundos=3):
        assert prompt == "um gato surfando"
        assert fotos is None
        return _FakeInteracao("operations/abc")

    monkeypatch.setattr(tools, "_iniciar_video_interacao", fake_iniciar)

    with _ident("5541999999999"):
        res = await tools.gerar_e_enviar_video("um gato surfando", "JID-destino")

    assert res == {"status": "gerando"}
    assert debitos == [("gerar-video", "5541999999999")]
    assert len(pendencias) == 1
    assert pendencias[0]["jid"] == "JID-destino"
    assert pendencias[0]["interaction_id"] == "operations/abc"
    assert pendencias[0]["prompt"] == "um gato surfando"
    assert pendencias[0].get("nomes_pessoas") is None


async def test_gerar_video_falha_ao_iniciar_devolve_cota(monkeypatch):
    _mock_debitar(monkeypatch, retorno=None)
    devolucoes = _mock_devolver(monkeypatch)
    pendencias = _mock_criar_pendente(monkeypatch)

    async def fake_iniciar(*a, **k):
        raise RuntimeError("api fora do ar")

    monkeypatch.setattr(tools, "_iniciar_video_interacao", fake_iniciar)

    with _ident("5541999999999"):
        res = await tools.gerar_e_enviar_video("x", "JID")

    assert "erro" in res
    assert devolucoes == [("gerar-video", "5541999999999")]
    assert pendencias == []


# --- gerar_e_enviar_video_com_pessoas ----------------------------------------


async def test_gerar_video_com_pessoas_nao_cadastrado(monkeypatch):
    with _ident(None, registrado=False):
        res = await tools.gerar_e_enviar_video_com_pessoas("x", ["Ana"], "JID")
    assert "erro" in res


async def test_gerar_video_com_pessoas_sem_foto_nao_debita_cota(monkeypatch):
    async def fake_fotos(_nums):
        return []  # ninguém tem foto

    monkeypatch.setattr(rosto_repo, "fotos_de", fake_fotos)
    _mock_buscar_contato(monkeypatch, {"Ana": [{"nome": "Ana", "jid": "A@s.whatsapp.net"}]})
    debitos = _mock_debitar(monkeypatch, retorno=None)

    with _ident("U", registrado=True):
        res = await tools.gerar_e_enviar_video_com_pessoas("x", ["Ana"], "JID")

    assert "erro" in res and "Ana" in res["erro"]
    assert debitos == []  # não gasta cota num pedido que ia falhar de qualquer jeito


async def test_gerar_video_com_pessoas_ok_debita_e_grava_nomes(monkeypatch):
    async def fake_fotos(nums):
        return [{"numero": n, "nome": n, "base64": "img", "mimetype": "image/jpeg"} for n in nums]

    monkeypatch.setattr(rosto_repo, "fotos_de", fake_fotos)
    _mock_buscar_contato(monkeypatch, {"Ana": [{"nome": "Ana", "jid": "A@s.whatsapp.net"}]})
    debitos = _mock_debitar(monkeypatch, retorno=None)
    pendencias = _mock_criar_pendente(monkeypatch)

    async def fake_iniciar(prompt, fotos=None, duracao_segundos=3):
        assert fotos is not None and len(fotos) == 1
        return _FakeInteracao("operations/com-pessoas")

    monkeypatch.setattr(tools, "_iniciar_video_interacao", fake_iniciar)

    with _ident("U", registrado=True):
        res = await tools.gerar_e_enviar_video_com_pessoas("praia", ["Ana"], "JID-destino")

    assert res == {"status": "gerando"}
    assert debitos == [("gerar-video", "U")]
    assert pendencias[0]["nomes_pessoas"] == ["Ana"]
    assert pendencias[0]["interaction_id"] == "operations/com-pessoas"
