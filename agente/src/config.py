import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str
    gemini_model: str = "gemini-3-flash-preview"
    gemini_image_model: str = "gemini-3.1-flash-image-preview"
    # Síntese de fala (TTS). O modelo devolve PCM 16-bit/24kHz mono; a `voz` é
    # uma das vozes prebuilt do Gemini (ex.: Kore, Puck, Aoede, Charon).
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    gemini_tts_voz: str = "Kore"
    # Áudio espontâneo: de vez em quando (peso MAIOR p/ texto) a resposta de
    # CONVERSA vira uma NOTA DE VOZ (TTS) em vez de texto — simula o envio
    # espontâneo de áudio. A decisão é DETERMINÍSTICA no /chat (não depende de o
    # LLM "lembrar" de mandar áudio): sorteia com `prob`; o texto prevalece em
    # ~(1 - prob) dos turnos. Só vale p/ texto puro, curto e quando NENHUMA mídia
    # já foi enviada no turno. `ativo=false` é o kill switch. Tunável.
    audio_espontaneo_ativo: bool = True
    audio_espontaneo_prob: float = 0.12  # chance de virar áudio (~12%); o resto é texto
    audio_espontaneo_texto_max: int = 350  # acima disso NÃO vira áudio (TTS fica longo/lento)
    # Geração de MÚSICA (Lyria 3). O `clip` gera clipes de ~30s (versão limitada);
    # o `pro` faria músicas longas (não usado, mais caro). Devolve MP3 base64.
    gemini_music_model: str = "lyria-3-clip-preview"
    # Geração de VÍDEO (Veo). Operação assíncrona (começa rápido, termina em
    # background) — ver `gerar_video`/`loop_poll_videos`. `person_generation`
    # precisa ser explícito: o default da API pode ser DONT_ALLOW, que bloquearia
    # a variante com rosto cadastrado (ver `gerar_video_com_pessoas`).
    gemini_video_model: str = "veo-3.1-fast-generate-preview"
    # Modelos de fallback (em ordem) quando o primário falha com 429/503. Caímos
    # pro flash-lite (mais barato) só como rede de segurança. OBS: os modelos
    # gemini-2.5 foram descontinuados para contas novas (404 "no longer available
    # to new users"); usar geração 3.x. gemini-3.5-flash-lite confirmado 200.
    gemini_fallback_models: list[str] = ["gemini-3.5-flash"]

    # Amostragem da geração de texto — combate a repetição de tom/bordões.
    # Mais alta = mais variedade (e mais risco de incoerência). Tunável.
    # OBS: penalty (frequency/presence) NÃO é suportado pelos modelos gemini-3
    # preview ("Penalty is not enabled for this model"), por isso não usamos.
    gemini_temperature: float = 1.15
    gemini_top_p: float = 0.95

    # Gírias do dicionário de persona (ver INSTRUCTION em client/instruction.py).
    # Sorteamos um SUBCONJUNTO por turno (`girias_permitidas` no contexto-sistema)
    # em vez de deixar o modelo escolher livremente entre as 13 — sem isso, os
    # termos genéricos (ex.: "avisa", "old bbs", que cabem em qualquer frase)
    # dominam toda resposta. Tunável.
    girias_disponiveis: list[str] = [
        "gag",
        "old bbs",
        "avisa",
        "fecho",
        "de gag em gag a galinha enche o papo",
        "endar",
        "bufa",
        "to curada",
        "to adoecida",
        "acrilica",
        "morta",
        "bbd",
        "beloved",
    ]
    girias_por_turno: int = 4

    # "Temperos" de tom sorteados por turno (um por mensagem) — variam o registro
    # da resposta sem depender do modelo se auto-aleatorizar. Tunável.
    estilos_resposta: list[str] = [
        "deboche seco e curto",
        "ironia blasé/preguiçosa",
        "sarcasmo afiado e afrontoso",
        "empolgação debochada",
        "fingindo paciência com a pergunta",
        "deboche carinhoso",
        "frieza cortante",
        "malícia de duplo sentido",
        "provocação travessa/flerte zoeiro",
    ]

    # --- Classificador de tom/complexidade (sensor por LLM leve) ----------------
    # Um classificador barato lê a mensagem + contexto curto e devolve {tom,
    # complexidade}. O `tom` escolhe o BALDE de estilos (gate) e a `complexidade`
    # vira uma dica de tamanho. Mantém a VARIEDADE (ainda sorteia dentro do balde),
    # mas no registro certo. Ver docs/PLANO-classificador-tom-complexidade.md.
    classificador_ativo: bool = True
    # Modelo do classificador: o mais barato/rápido (tarefa trivial). Separado do
    # modelo da resposta de propósito.
    gemini_model_classificador: str = "gemini-3.5-flash-lite"
    # Teto de mensagens de contexto enviadas AO classificador (bem menor que o da
    # resposta — tom/complexidade se definem pelo turno atual + vizinhança imediata).
    classificador_contexto_max: int = 3
    # Timeout da chamada do classificador; ao estourar, cai no fallback (neutro).
    classificador_timeout_seg: float = 5.0

    # --- Observabilidade / logs (ring buffer em memória) -------------------------
    log_buffer_max: int = 500  # nº de registros mantidos em memória
    log_limite_max: int = 100  # teto de registros por recuperação (disciplina de token)
    log_msg_max: int = 300  # truncamento da mensagem de cada registro

    # --- Observabilidade externa: tracing de agente (Langfuse, via OTLP) --------
    # Trace por turno de /chat: tool calls do LlmAgent (inclusive as chamadas MCP
    # pro bot), tokens, latência, modelo usado. `langfuse_public_key` VAZIO = kill
    # switch (não paga overhead de tracing sem conta configurada, ex. dev local).
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Baldes de estilo por tom (gate). SÃO APENAS os 9 `estilos_resposta` atuais
    # reparticionados — nenhum estilo novo. O balde `serio` usa os MENOS agressivos
    # como stopgap (não há registro sério no pool; melhoria futura é só preencher
    # este balde com estilos sóbrios, sem mexer no mecanismo).
    estilos_por_tom: dict[str, list[str]] = {
        "leve": [
            "deboche seco e curto",
            "sarcasmo afiado e afrontoso",
            "empolgação debochada",
            "frieza cortante",
            "malícia de duplo sentido",
            "provocação travessa/flerte zoeiro",
        ],
        "neutro": [
            "ironia blasé/preguiçosa",
            "deboche carinhoso",
        ],
        "serio": [
            "deboche carinhoso",
            "fingindo paciência com a pergunta",
        ],
    }

    tavily_api_key: str
    tavily_search_url: str = "https://api.tavily.com/search"

    # Recuperação de artigos científicos.
    # Semantic Scholar: a key é OPCIONAL (vazia = pool público); só melhora o rate limit.
    semantic_scholar_api_key: str = ""
    semantic_scholar_api_url: str = "https://api.semanticscholar.org/graph/v1/paper/search"
    # OpenAlex: não exige key, só um e-mail no "polite pool" (parâmetro mailto).
    openalex_api_url: str = "https://api.openalex.org/works"
    openalex_mailto: str = "jose.pontel@waproject.com.br"

    mcp_url: str = "http://localhost:3001/mcp"

    # --- Apple Notes via ponte supergateway (stdio→StreamableHTTP no Mac) ---------
    # Integração OPCIONAL: só o ADMIN usa (Notes é dado pessoal do dono do Mac);
    # o gate de identidade vive no tool_filter do toolset (root_agent.py).
    # `notes_mcp_url` VAZIO = integração DESLIGADA (kill switch) — não registra o
    # toolset nem adiciona nada ao prompt. Ver docs/PLANO-apple-notes-mcp.md.
    notes_mcp_url: str = ""  # ex.: http://<ip-tailnet-do-mac>:8787/mcp
    notes_mcp_token: str = ""  # bearer p/ a ponte (NUNCA no YAML versionado)
    # Timeout do handshake/listagem de tools. CURTO de propósito: o ADK resolve
    # TODOS os toolsets a cada turno (antes do roteador podar), e com o Mac fora do
    # ar o @retry_on_errors do ADK re-tenta 1x → custo ~2×timeout por turno. ~4s
    # equilibra cold start do bridge vs. imposto de latência. Esvazie notes_mcp_url
    # quando souber que o Mac está fora.
    notes_mcp_timeout_seg: float = 4.0
    # Leitura do stream de resposta: DEVE ser < 180s (AGENT_TIMEOUT_MS do bot) para
    # uma busca lenta em NoteStore grande estourar aqui (erro claro) antes de o bot
    # marcar "❌ Agente fora do ar".
    notes_mcp_sse_timeout_seg: float = 120.0

    # --- MyStats (nutrição/peso/medidas) — servidor MCP próprio -------------------
    # `mystats_mcp_url` VAZIO = integração DESLIGADA (kill switch), mesmo padrão
    # de `notes_mcp_url`. Diferente de Notes, aqui NÃO existe toolset registrado
    # no ADK: as tools cruas DO SERVIDOR MyStats (mesmos nomes em pt-BR dos
    # wrappers abaixo — ver mcp-server/src/mystats_mcp/tools.py no repo MyStats,
    # fora deste monorepo) exigem injetar a identidade confiável do turno
    # (numero_whatsapp) ANTES da chamada. Por isso os wrappers Python EXPOSTOS
    # AO GEMINI vivem em `tools.py` com os mesmos nomes (registrar_refeicao,
    # registrar_peso, registrar_medida, consultar_resumo_nutricao,
    # consultar_metas_nutricao, definir_metas_nutricao — alinhados 1:1 com a
    # tool crua, sem camada de tradução), e chamam o servidor direto via
    # `shared/mystats_client.py`
    # (mesmo princípio de `chamar_mcp`, mas com Bearer token e apontando para
    # outro servidor). Ver docs/arquitetura-mystats.md (D13) no repo MyStats.
    mystats_mcp_url: str = ""  # ex.: http://mystats:8787/mcp
    mystats_mcp_token: str = ""  # Bearer do BOT (não o do dono) — NUNCA no YAML versionado
    mystats_mcp_timeout_seg: float = 4.0
    mystats_mcp_sse_timeout_seg: float = 30.0

    # Janela de histórico enviada ao modelo por turno. O ADK, por padrão,
    # replaya a SESSÃO INTEIRA (todos os eventos desde sempre) a cada /chat —
    # isso infla custo/latência e faz o modelo imitar chamadas de tool antigas
    # (inclusive erradas). Cortamos para as últimas N entradas via
    # before_model_callback (não apaga nada do banco; só limita o que vai pro
    # LLM). ~40 entradas ≈ 10 trocas recentes (msg + tool calls + resposta).
    historico_max_itens: int = 40

    # Teto por QUANTIDADE do buffer de contexto recente injetado por turno
    # (últimas mensagens do chat ANTES do gatilho). O bot já capa o payload, mas
    # aqui é um clamp DEFENSIVO no lado do agente — satisfaz [SEGURANÇA] regra 3:
    # tudo que entra no prompt e pode crescer precisa de limite numérico. O
    # acréscimo é FIXO por-turno e NÃO-cumulativo (é efêmero, não entra na sessão
    # do ADK). Ver client/contexto.py.
    contexto_max_itens: int = 10

    # Roteador determinístico (v0 — "porta de rota"): antes de chamar o modelo,
    # classifica a intenção da mensagem por regras (sinais já disponíveis: mídia,
    # verbos-gatilho, identidade) e RESTRINGE as ferramentas expostas ao LLM ao
    # subconjunto daquela rota — encolhendo o schema de tools por turno (menos
    # tokens) e tornando a decisão auditável. Quando nenhuma regra casa, NÃO
    # filtra (fallback: todas as tools, igual ao comportamento antigo). É um
    # kill switch: `false` desliga o roteador e volta ao LLM completo sempre.
    # Ver client/roteador.py. NUNCA bloqueia — só atalha.
    roteador_ativo: bool = True

    # Fuso usado para interpretar "agora" (lembretes/agendamentos) e injetar a
    # data/hora atual no contexto do modelo.
    timezone: str = "America/Sao_Paulo"

    # Memória de longo prazo (vetorial, sqlite-vec).
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    memoria_top_k: int = 5
    memoria_distancia_max: float = 1.0  # acima disso, irrelevante p/ injetar
    memoria_distancia_dedup: float = 0.15  # abaixo disso, considera duplicata
    memoria_max_por_pessoa: int = 200

    # Recuperação ambiental de memória de TERCEIROS mencionados por nome na
    # mensagem (só para admin). Teto duplo com memoria_top_k: pior caso de
    # blocos [sobre <nome>] injetados por turno = memoria_mencoes_max_pessoas
    # × memoria_top_k. Ver client/mencoes.py.
    memoria_mencoes_max_pessoas: int = 3
    # Cache em memória (processo) da lista de pessoas cadastradas, evitando um
    # round-trip ao MCP do bot em todo turno. Cadastro muda só via /cadastrar
    # (ação manual do admin) — TTL curto é seguro.
    mencoes_cache_ttl_seg: float = 60.0

    # Memória visual (reconhecimento facial, sqlite-vec — espaço SEPARADO do
    # texto: modelo dedicado de face-recognition, NÃO o gemini-embedding-001).
    rosto_model: str = "buffalo_l"  # pacote InsightFace (buffalo_s = + leve)
    rosto_embedding_dim: int = 512  # ArcFace
    # Limiar de distância L2 (sobre embeddings normalizados, ≈ cosseno) para
    # considerar "mesma pessoa". CALIBRAR empiricamente com fotos reais —
    # acima disso, NÃO é match (segue desconhecido).
    rosto_distancia_max: float = 0.9
    rosto_distancia_dedup: float = 0.2  # abaixo disso, foto ~idêntica (não duplica)
    rosto_max_faces_por_turno: int = 3  # teto de rostos reconhecidos por imagem
    rosto_max_por_pessoa: int = 5  # teto de vetores (ângulos) por pessoa
    rosto_gen_max_pessoas: int = 4  # teto de pessoas/refs por geração de imagem

    # Rate limit de GERAÇÃO de imagens por usuário (anti-abuso/custo), em janela
    # DESLIZANTE (mesma mecânica da música — `_checar_limite_geracao`). Conta só
    # geração/edição com IA (Gemini); busca de imagem na web e áudio (TTS) não
    # entram. Cada imagem ~512px custa ≈ US$0,045. Tunável.
    imagem_rate_max: int = 10  # máx. de imagens na janela
    imagem_rate_janela_seg: int = 300  # janela em segundos (5 min)

    # Rate limit de GERAÇÃO de música (Lyria) por usuário — contador INDEPENDENTE
    # do de imagem (gerar música não consome o teto de imagem e vice-versa). Mesma
    # mecânica de janela deslizante. Ver `_checar_limite_musica`.
    musica_rate_max: int = 5  # máx. de músicas na janela
    musica_rate_janela_seg: int = 300  # janela em segundos (5 min)

    # Auto-recuperação de turnos do /chat que falharam de forma transiente. A
    # conversa vira PENDENTE no banco e uma rotina re-tenta de tempos em tempos.
    pendencia_intervalo_seg: int = 600  # intervalo entre varreduras da rotina (10 min)
    pendencia_max_tentativas: int = 3  # após isso, desiste e avisa o admin
    pendencia_contexto_max: int = 10  # teto de mensagens de contexto reinjetadas no retry
    pendencia_lote_max: int = 50  # máx. de pendências processadas por varredura
    admin_jid: str = ""  # JID/numero do admin p/ avisos (ex.: desistência) — lido de ADMIN_JID

    # Polling das operações de geração de VÍDEO (Veo) em andamento — mesma mecânica
    # de `pendencia_*`, fila própria (`videos_pendentes_repo`). Ao bater o teto de
    # tentativas, desiste, avisa o usuário e DEVOLVE a cota debitada (a geração não
    # saiu do forno, não é justo cobrar).
    video_poll_intervalo_seg: int = 10  # intervalo entre varreduras do loop
    video_poll_max_tentativas: int = 60  # ~10 min de espera antes de desistir

    # Cota diária GENÉRICA, admin-configurável por `/permissoes` (escalável a N
    # features — hoje só "gerar-video"). Diferente do rate-limit de burst acima
    # (`imagem_rate_max`/`musica_rate_max`): é persistida, reseta por dia
    # corrido (`settings.timezone`) e tem override por pessoa.
    limite_diario_default: int = 5

    # Segredo compartilhado (bot ↔ agente) pro endpoint administrativo
    # `POST /admin/permissoes` — a rede do agente é mais larga que `/chat`
    # (compartilhada com outro projeto), então esse endpoint de ESCRITA precisa
    # de autenticação própria, ao contrário de `/chat`/`/health`/`/logs`.
    admin_api_secret: str = ""

    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = "sqlite+aiosqlite:///./agente.db"


settings = Settings()

# O cliente google-genai usado pelo LlmAgent do ADK lê a chave do ambiente do
# processo (GOOGLE_API_KEY). O pydantic-settings carrega o .env apenas para este
# objeto `settings`, sem popular o os.environ — então exportamos aqui para que a
# chamada principal do LLM enxergue a chave. Não sobrescreve se já estiver definida
# no ambiente (ex.: deploy que injeta a variável direto).
os.environ.setdefault("GOOGLE_API_KEY", settings.gemini_api_key)
