"""Testes do loop de polling das operações de vídeo (Veo) pendentes.

Mesmo estilo de mock usado nos outros testes de tool: o ÚNICO ponto que toca a
API de verdade (`_consultar_operacao`) é substituído; `videos_pendentes_repo`,
`permissoes_repo` e `chamar_mcp` também são mockados — testamos o CONTRATO do
ciclo (quando entrega, quando devolve cota, quando desiste), não a chamada real.
"""

import client.loop_poll_videos as loop_poll_videos
import repo.permissoes_repo as permissoes_repo
import repo.videos_pendentes_repo as videos_pendentes_repo
from config import settings


class _FakeOperation:
    def __init__(self, done, video_bytes=None, error=None):
        self.done = done
        self.error = error
        if video_bytes is not None:
            self.response = type(
                "R",
                (),
                {
                    "generated_videos": [
                        type(
                            "G",
                            (),
                            {
                                "video": type(
                                    "V",
                                    (),
                                    {
                                        "video_bytes": video_bytes,
                                        "mime_type": "video/mp4",
                                        "uri": None,
                                    },
                                )()
                            },
                        )()
                    ]
                },
            )()
        else:
            self.response = None


def _pendencia(**over):
    base = {
        "id": 1,
        "jid": "JID-destino",
        "numero": "5541999999999",
        "operation_name": "operations/abc",
        "prompt": "um gato surfando",
        "nomes_pessoas": None,
        "tentativas": 0,
    }
    base.update(over)
    return base


def _mock_pendentes(monkeypatch, pendentes):
    async def fake_listar(limite):
        return pendentes

    monkeypatch.setattr(videos_pendentes_repo, "listar_pendentes", fake_listar)


def _mock_consultar(monkeypatch, operacao_ou_fn):
    async def fake(_operation_name):
        if callable(operacao_ou_fn):
            return operacao_ou_fn()
        return operacao_ou_fn

    monkeypatch.setattr(loop_poll_videos, "_consultar_operacao", fake)


def _mock_mcp(monkeypatch, excecao=None):
    chamadas = []

    async def fake(tool, args):
        chamadas.append((tool, args))
        if excecao:
            raise excecao

    monkeypatch.setattr(loop_poll_videos, "chamar_mcp", fake)
    return chamadas


def _mock_resolver(monkeypatch):
    chamadas = []

    async def fake(id_):
        chamadas.append(id_)

    monkeypatch.setattr(videos_pendentes_repo, "resolver", fake)
    return chamadas


def _mock_incrementar(monkeypatch, retorno=1):
    chamadas = []

    async def fake(id_):
        chamadas.append(id_)
        return retorno

    monkeypatch.setattr(videos_pendentes_repo, "incrementar_tentativa", fake)
    return chamadas


def _mock_devolver(monkeypatch):
    chamadas = []

    async def fake(feature, numero):
        chamadas.append((feature, numero))

    monkeypatch.setattr(permissoes_repo, "devolver_uso", fake)
    return chamadas


async def test_video_pronto_entrega_via_mcp_e_resolve(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia()])
    _mock_consultar(monkeypatch, _FakeOperation(done=True, video_bytes=b"bytesdovideo"))
    mcp_chamadas = _mock_mcp(monkeypatch)
    resolvidos = _mock_resolver(monkeypatch)

    await loop_poll_videos._rodar_ciclo()

    assert len(mcp_chamadas) == 1
    tool, args = mcp_chamadas[0]
    assert tool == "enviar_video"
    assert args["jid"] == "JID-destino"
    assert args["mimetype"] == "video/mp4"
    assert resolvidos == [1]


async def test_video_ainda_nao_pronto_incrementa_tentativa_sem_resolver(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia(tentativas=0)])
    _mock_consultar(monkeypatch, _FakeOperation(done=False))
    monkeypatch.setattr(settings, "video_poll_max_tentativas", 60)
    incrementos = _mock_incrementar(monkeypatch, retorno=1)
    resolvidos = _mock_resolver(monkeypatch)
    mcp_chamadas = _mock_mcp(monkeypatch)

    await loop_poll_videos._rodar_ciclo()

    assert incrementos == [1]
    assert resolvidos == []
    assert mcp_chamadas == []


async def test_estourou_tentativas_desiste_devolve_cota_e_avisa(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia(tentativas=59)])
    _mock_consultar(monkeypatch, _FakeOperation(done=False))
    monkeypatch.setattr(settings, "video_poll_max_tentativas", 60)
    _mock_incrementar(monkeypatch, retorno=60)  # bateu o teto nesta tentativa
    resolvidos = _mock_resolver(monkeypatch)
    devolucoes = _mock_devolver(monkeypatch)
    mcp_chamadas = _mock_mcp(monkeypatch)

    await loop_poll_videos._rodar_ciclo()

    assert resolvidos == [1]
    assert devolucoes == [("gerar-video", "5541999999999")]
    assert [t for t, _ in mcp_chamadas] == ["enviar_texto"]
    assert mcp_chamadas[0][1]["jid"] == "JID-destino"


async def test_operacao_com_erro_desiste_na_hora_sem_esperar_tentativas(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia(tentativas=0)])
    _mock_consultar(monkeypatch, _FakeOperation(done=True, error="filtro de segurança"))
    resolvidos = _mock_resolver(monkeypatch)
    devolucoes = _mock_devolver(monkeypatch)
    mcp_chamadas = _mock_mcp(monkeypatch)

    await loop_poll_videos._rodar_ciclo()

    assert resolvidos == [1]
    assert devolucoes == [("gerar-video", "5541999999999")]
    assert [t for t, _ in mcp_chamadas] == ["enviar_texto"]


async def test_falha_ao_entregar_nao_resolve_tenta_de_novo_proximo_ciclo(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia()])
    _mock_consultar(monkeypatch, _FakeOperation(done=True, video_bytes=b"x"))
    resolvidos = _mock_resolver(monkeypatch)
    _mock_mcp(monkeypatch, excecao=RuntimeError("bot fora do ar"))

    await loop_poll_videos._rodar_ciclo()

    assert resolvidos == []  # NÃO resolve — próximo ciclo tenta de novo


async def test_erro_consultando_operacao_nao_derruba_ciclo_nem_conta_tentativa(monkeypatch):
    _mock_pendentes(monkeypatch, [_pendencia()])

    async def fake_consultar(_operation_name):
        raise RuntimeError("rede caiu")

    monkeypatch.setattr(loop_poll_videos, "_consultar_operacao", fake_consultar)
    incrementos = _mock_incrementar(monkeypatch)
    resolvidos = _mock_resolver(monkeypatch)

    await loop_poll_videos._rodar_ciclo()  # não deve levantar

    assert incrementos == []
    assert resolvidos == []


async def test_um_item_com_erro_nao_impede_os_outros(monkeypatch):
    _mock_pendentes(
        monkeypatch,
        [
            _pendencia(id=1, operation_name="operations/abc"),
            _pendencia(id=2, operation_name="operations/xyz"),
        ],
    )

    async def fake_consultar(operation_name):
        if operation_name == "operations/abc":
            raise RuntimeError("item 1 com problema")
        return _FakeOperation(done=True, video_bytes=b"x")

    monkeypatch.setattr(loop_poll_videos, "_consultar_operacao", fake_consultar)
    _mock_mcp(monkeypatch)
    resolvidos = _mock_resolver(monkeypatch)

    await loop_poll_videos._rodar_ciclo()

    assert resolvidos == [2]  # o item 1 falhou, mas o item 2 foi processado
