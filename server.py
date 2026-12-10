"""
Alexa Tubo - skill pessoal da Alexa para tocar músicas do YouTube Music.

Roda num celular Android (Termux) ou em qualquer Linux da sua rede de casa.
A Alexa manda os pedidos para este servidor (via túnel HTTPS do ngrok), ele
busca a música no YouTube Music e devolve o link do áudio para o Echo tocar.
"""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests
from flask import Flask, Response, abort, jsonify, redirect, request
from ytmusicapi import YTMusic
import yt_dlp

# --------------------------------------------------------------------------
# Configuração (vem do arquivo config.env, carregado pelo iniciar.sh)
# --------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ID = os.environ.get("SKILL_ID", "").strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
PORT = int(os.environ.get("PORT", "5000"))
# "direto": o Echo baixa o áudio direto do YouTube (padrão, não gasta o ngrok)
# "proxy":  o áudio passa pelo celular (use se o modo direto der erro)
MODO = os.environ.get("MODO", "direto").strip().lower()
COOKIES = os.path.join(BASE_DIR, "cookies.txt")
ESTADO_ARQ = os.path.join(BASE_DIR, "estado.json")
TAMANHO_FILA = int(os.environ.get("TAMANHO_FILA", "25"))
TEMPO_MAX_RESOLVER = 5.0  # segundos; a Alexa desiste depois de ~8s

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, "servidor.log")),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("tubo")

app = Flask(__name__)
ytm = YTMusic(language="pt", location="BR")
pool = ThreadPoolExecutor(max_workers=2)

# --------------------------------------------------------------------------
# Estado da fila (um por dispositivo Echo), salvo em disco
# --------------------------------------------------------------------------
_trava = threading.Lock()


def _carregar_estado():
    try:
        with open(ESTADO_ARQ, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


_estado = _carregar_estado()


def _salvar_estado():
    tmp = ESTADO_ARQ + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_estado, f, ensure_ascii=False)
    os.replace(tmp, ESTADO_ARQ)


def obter_fila(dispositivo):
    with _trava:
        return _estado.get(dispositivo)


def definir_fila(dispositivo, faixas):
    with _trava:
        geracao = (_estado.get(dispositivo) or {}).get("geracao", 0) + 1
        _estado[dispositivo] = {"geracao": geracao, "faixas": faixas, "indice": 0}
        _salvar_estado()
        return _estado[dispositivo]


def definir_indice(dispositivo, indice):
    with _trava:
        fila = _estado.get(dispositivo)
        if fila:
            fila["indice"] = indice
            _salvar_estado()


# Token = "geracao:indice:videoId" -> permite ignorar eventos de filas antigas
def montar_token(fila, indice):
    return f"{fila['geracao']}:{indice}:{fila['faixas'][indice]['id']}"


def ler_token(token):
    try:
        g, i, vid = (token or "").split(":", 2)
        return int(g), int(i), vid
    except ValueError:
        return None, None, None


# --------------------------------------------------------------------------
# Busca no YouTube Music
# --------------------------------------------------------------------------
def _faixa(item):
    artistas = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
    return {"id": item["videoId"], "titulo": item.get("title") or "música", "artista": artistas}


def buscar_musica(consulta):
    """Acha a música e monta uma fila no estilo 'rádio' do YouTube Music."""
    resultados = ytm.search(consulta, filter="songs", limit=5)
    resultados = [r for r in resultados if r.get("videoId")]
    if not resultados:
        resultados = [r for r in ytm.search(consulta, filter="videos", limit=5) if r.get("videoId")]
    if not resultados:
        return []
    primeira = resultados[0]
    try:
        radio = ytm.get_watch_playlist(videoId=primeira["videoId"], limit=TAMANHO_FILA)
        faixas = [_faixa(t) for t in radio.get("tracks", []) if t.get("videoId")]
    except Exception as e:
        log.warning("Falha ao montar rádio: %s", e)
        faixas = []
    if not faixas or faixas[0]["id"] != primeira["videoId"]:
        faixas.insert(0, _faixa(primeira))
    return faixas[:TAMANHO_FILA]


def buscar_playlist(consulta):
    for filtro in ("playlists", "community_playlists"):
        try:
            resultados = ytm.search(consulta, filter=filtro, limit=5)
        except Exception:
            continue
        for r in resultados:
            pid = r.get("browseId") or r.get("playlistId")
            if not pid:
                continue
            if pid.startswith("VL"):
                pid = pid[2:]
            try:
                pl = ytm.get_playlist(pid, limit=100)
            except Exception as e:
                log.warning("Falha ao abrir playlist %s: %s", pid, e)
                continue
            faixas = [_faixa(t) for t in pl.get("tracks", []) if t.get("videoId")]
            if faixas:
                return pl.get("title") or consulta, faixas
    return None, []


# --------------------------------------------------------------------------
# Resolver o link de áudio com yt-dlp (com cache)
# --------------------------------------------------------------------------
_cache = {}  # videoId -> (url, cabecalhos, expira_em)
_cache_trava = threading.Lock()
_em_andamento = {}


def _opcoes_ytdlp():
    opcoes = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        # A Alexa toca AAC/MP4 e MP3, mas não Opus/WebM
        "format": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/18",
        # IPv4: o link do YouTube fica preso ao IP de quem pediu. Com IPv4, o
        # celular e o Echo saem pelo mesmo IP público da sua casa.
        "source_address": "0.0.0.0",
        "js_runtimes": {"node": {}},
    }
    if os.path.exists(COOKIES):
        opcoes["cookiefile"] = COOKIES
    return opcoes


def _resolver_agora(video_id):
    with yt_dlp.YoutubeDL(_opcoes_ytdlp()) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    url = info.get("url")
    cabecalhos = info.get("http_headers") or {}
    if not url and info.get("requested_formats"):
        url = info["requested_formats"][0]["url"]
    if not url:
        raise RuntimeError("yt-dlp não retornou URL")
    # Links do YouTube valem ~6h; renovamos com folga
    with _cache_trava:
        _cache[video_id] = (url, cabecalhos, time.time() + 4 * 3600)
    return url


def link_em_cache(video_id):
    with _cache_trava:
        item = _cache.get(video_id)
    if item and item[2] > time.time():
        return item[0]
    return None


def resolver(video_id, espera=None):
    """Devolve o link de áudio. Com `espera`, desiste após N segundos (retorna None)."""
    url = link_em_cache(video_id)
    if url:
        return url
    with _cache_trava:
        fut = _em_andamento.get(video_id)
        if fut is None or fut.done():
            fut = pool.submit(_resolver_agora, video_id)
            _em_andamento[video_id] = fut
    try:
        return fut.result(timeout=espera)
    except Exception as e:
        if espera is not None and not fut.done():
            log.info("Resolução de %s ainda em andamento, usando /stream", video_id)
        else:
            log.error("Falha ao resolver %s: %s", video_id, e)
        return None


def pre_resolver(video_id):
    if not link_em_cache(video_id):
        resolver_async = lambda: resolver(video_id)  # noqa: E731
        threading.Thread(target=resolver_async, daemon=True).start()


def url_para_alexa(video_id):
    """Link que vai na resposta para o Echo."""
    if MODO == "proxy":
        pre_resolver(video_id)
        return f"{PUBLIC_URL}/stream/{video_id}"
    url = resolver(video_id, espera=TEMPO_MAX_RESOLVER)
    # Se demorou demais, o Echo busca em /stream, que espera o yt-dlp terminar
    return url or f"{PUBLIC_URL}/stream/{video_id}"


# --------------------------------------------------------------------------
# Respostas no formato da Alexa
# --------------------------------------------------------------------------
def resposta(fala=None, diretivas=None, encerrar=True, reprompt=None):
    corpo = {}
    if fala:
        corpo["outputSpeech"] = {"type": "PlainText", "text": fala}
    if reprompt:
        corpo["reprompt"] = {"outputSpeech": {"type": "PlainText", "text": reprompt}}
    if diretivas:
        corpo["directives"] = diretivas
    if encerrar is not None:
        corpo["shouldEndSession"] = encerrar
    return jsonify({"version": "1.0", "response": corpo})


def resposta_vazia():
    return jsonify({"version": "1.0", "response": {}})


def diretiva_tocar(fila, indice, comportamento="REPLACE_ALL", offset=0, token_anterior=None):
    faixa = fila["faixas"][indice]
    stream = {
        "token": montar_token(fila, indice),
        "url": url_para_alexa(faixa["id"]),
        "offsetInMilliseconds": int(offset),
    }
    if comportamento == "ENQUEUE":
        stream["expectedPreviousToken"] = token_anterior
    # Já deixa a próxima pronta no cache
    if indice + 1 < len(fila["faixas"]):
        pre_resolver(fila["faixas"][indice + 1]["id"])
    return {
        "type": "AudioPlayer.Play",
        "playBehavior": comportamento,
        "audioItem": {
            "stream": stream,
            "metadata": {"title": faixa["titulo"], "subtitle": faixa["artista"]},
        },
    }


def diretiva_parar():
    return {"type": "AudioPlayer.Stop"}


def descrever(faixa):
    return f"{faixa['titulo']}, de {faixa['artista']}" if faixa["artista"] else faixa["titulo"]


# --------------------------------------------------------------------------
# Ações
# --------------------------------------------------------------------------
def tocar_indice(dispositivo, indice, fala=None, offset=0, silencioso=False):
    fila = obter_fila(dispositivo)
    if not fila or not fila["faixas"]:
        if silencioso:
            return resposta_vazia()
        return resposta("Não tem nada na fila. Diga, por exemplo: tocar Legião Urbana.", encerrar=False,
                        reprompt="O que você quer ouvir?")
    if indice < 0 or indice >= len(fila["faixas"]):
        if silencioso:
            return resposta_vazia()
        return resposta("Essa era a última música da fila." if indice > 0 else "Essa é a primeira música da fila.")
    definir_indice(dispositivo, indice)
    d = diretiva_tocar(fila, indice, offset=offset)
    if silencioso:
        return jsonify({"version": "1.0", "response": {"directives": [d]}})
    return resposta(fala, [d], encerrar=True)


def indice_atual(dispositivo, contexto):
    """Descobre qual faixa está tocando, pelo token que o Echo informa."""
    fila = obter_fila(dispositivo)
    ap = contexto.get("AudioPlayer", {})
    g, i, _ = ler_token(ap.get("token"))
    if fila and g == fila["geracao"] and i is not None:
        return i, ap.get("offsetInMilliseconds", 0)
    return (fila or {}).get("indice", 0), 0


def tratar_tocar(dispositivo, consulta):
    if not consulta:
        return resposta("O que você quer ouvir?", encerrar=False, reprompt="Diga o nome da música ou do artista.")
    log.info("Buscando música: %s", consulta)
    try:
        faixas = buscar_musica(consulta)
    except Exception as e:
        log.exception("Erro na busca: %s", e)
        return resposta("Não consegui falar com o YouTube agora. Tente de novo daqui a pouco.")
    if not faixas:
        return resposta(f"Não encontrei nada para {consulta}.")
    definir_fila(dispositivo, faixas)
    return tocar_indice(dispositivo, 0, fala=f"Tocando {descrever(faixas[0])}.")


def tratar_playlist(dispositivo, consulta):
    if not consulta:
        return resposta("Qual playlist?", encerrar=False, reprompt="Diga o nome da playlist.")
    log.info("Buscando playlist: %s", consulta)
    try:
        nome, faixas = buscar_playlist(consulta)
    except Exception as e:
        log.exception("Erro na busca de playlist: %s", e)
        return resposta("Não consegui falar com o YouTube agora. Tente de novo daqui a pouco.")
    if not faixas:
        return resposta(f"Não encontrei a playlist {consulta}.")
    definir_fila(dispositivo, faixas)
    return tocar_indice(dispositivo, 0, fala=f"Tocando a playlist {nome}.")


AJUDA = ("Você pode dizer: tocar e o nome de uma música ou artista, ou tocar a playlist e o nome dela. "
         "Durante a música, diga: Alexa, próxima, voltar, pausar ou continuar.")


# --------------------------------------------------------------------------
# Segurança básica: só aceita pedidos da SUA skill e recentes
# --------------------------------------------------------------------------
def pedido_valido(corpo):
    try:
        app_id = corpo["context"]["System"]["application"]["applicationId"]
    except (KeyError, TypeError):
        return False
    if SKILL_ID and app_id != SKILL_ID:
        log.warning("Pedido de outra skill recusado: %s", app_id)
        return False
    try:
        ts = datetime.strptime(corpo["request"]["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if abs((datetime.now(timezone.utc) - ts).total_seconds()) > 150:
            log.warning("Pedido com horário inválido recusado")
            return False
    except (KeyError, ValueError):
        return False
    return True


# --------------------------------------------------------------------------
# Rotas HTTP
# --------------------------------------------------------------------------
@app.get("/")
def saude():
    return {"ok": True, "skill_configurada": bool(SKILL_ID), "modo": MODO}


@app.post("/alexa")
def alexa():
    corpo = request.get_json(force=True, silent=True) or {}
    if not pedido_valido(corpo):
        abort(400)
    pedido = corpo["request"]
    contexto = corpo.get("context", {})
    dispositivo = contexto.get("System", {}).get("device", {}).get("deviceId", "padrao")
    tipo = pedido.get("type", "")
    log.info("Pedido: %s %s", tipo, pedido.get("intent", {}).get("name", ""))

    # ---- Conversa ----
    if tipo == "LaunchRequest":
        return resposta("O que você quer ouvir?", encerrar=False,
                        reprompt="Diga, por exemplo: tocar Legião Urbana.")

    if tipo == "IntentRequest":
        intent = pedido["intent"]["name"]
        slots = pedido["intent"].get("slots", {}) or {}
        consulta = (slots.get("busca") or {}).get("value")

        if intent == "TocarIntent":
            return tratar_tocar(dispositivo, consulta)
        if intent == "PlaylistIntent":
            return tratar_playlist(dispositivo, consulta)
        if intent in ("AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"):
            return resposta(diretivas=[diretiva_parar()])
        if intent == "AMAZON.ResumeIntent":
            i, offset = indice_atual(dispositivo, contexto)
            return tocar_indice(dispositivo, i, offset=offset)
        if intent == "AMAZON.NextIntent":
            i, _ = indice_atual(dispositivo, contexto)
            return tocar_indice(dispositivo, i + 1)
        if intent == "AMAZON.PreviousIntent":
            i, _ = indice_atual(dispositivo, contexto)
            return tocar_indice(dispositivo, i - 1)
        if intent == "AMAZON.StartOverIntent":
            i, _ = indice_atual(dispositivo, contexto)
            return tocar_indice(dispositivo, i)
        if intent == "AMAZON.HelpIntent":
            return resposta(AJUDA, encerrar=False, reprompt="O que você quer ouvir?")
        if intent in ("AMAZON.LoopOnIntent", "AMAZON.LoopOffIntent", "AMAZON.ShuffleOnIntent",
                      "AMAZON.ShuffleOffIntent", "AMAZON.RepeatIntent"):
            return resposta("Essa função ainda não está disponível.")
        if intent == "AMAZON.FallbackIntent":
            return resposta("Não entendi. " + AJUDA, encerrar=False, reprompt="O que você quer ouvir?")
        return resposta("Até mais!")

    # ---- Eventos do player (o Echo avisa o que está acontecendo) ----
    if tipo == "AudioPlayer.PlaybackStarted":
        fila = obter_fila(dispositivo)
        g, i, _ = ler_token(pedido.get("token"))
        if fila and g == fila["geracao"]:
            definir_indice(dispositivo, i)
        return resposta_vazia()

    if tipo == "AudioPlayer.PlaybackNearlyFinished":
        fila = obter_fila(dispositivo)
        token = pedido.get("token")
        g, i, _ = ler_token(token)
        if fila and g == fila["geracao"] and i + 1 < len(fila["faixas"]):
            d = diretiva_tocar(fila, i + 1, comportamento="ENQUEUE", token_anterior=token)
            return jsonify({"version": "1.0", "response": {"directives": [d]}})
        return resposta_vazia()

    if tipo == "AudioPlayer.PlaybackFailed":
        erro = pedido.get("error", {})
        log.error("Echo não conseguiu tocar: %s", erro)
        fila = obter_fila(dispositivo)
        g, i, vid = ler_token(pedido.get("token"))
        if vid:
            with _cache_trava:
                _cache.pop(vid, None)  # link pode ter expirado
        if fila and g == fila["geracao"] and i + 1 < len(fila["faixas"]):
            return tocar_indice(dispositivo, i + 1, silencioso=True)
        return resposta_vazia()

    if tipo.startswith("AudioPlayer."):
        return resposta_vazia()

    # ---- Botões físicos / tela ----
    if tipo.startswith("PlaybackController."):
        i, offset = indice_atual(dispositivo, contexto)
        if tipo.endswith("NextCommandIssued"):
            return tocar_indice(dispositivo, i + 1, silencioso=True)
        if tipo.endswith("PreviousCommandIssued"):
            return tocar_indice(dispositivo, i - 1, silencioso=True)
        if tipo.endswith("PlayCommandIssued"):
            return tocar_indice(dispositivo, i, offset=offset, silencioso=True)
        if tipo.endswith("PauseCommandIssued"):
            return jsonify({"version": "1.0", "response": {"directives": [diretiva_parar()]}})
        return resposta_vazia()

    if tipo == "System.ExceptionEncountered":
        log.error("Erro informado pela Alexa: %s", pedido.get("error"))
        return resposta_vazia()

    return resposta_vazia()  # SessionEndedRequest e outros


@app.get("/stream/<video_id>")
def stream(video_id):
    """Usado quando o link demorou para resolver, ou no MODO=proxy."""
    if not all(c.isalnum() or c in "-_" for c in video_id) or len(video_id) > 20:
        abort(404)
    url = resolver(video_id, espera=60)
    if not url:
        abort(502)
    if MODO != "proxy":
        return redirect(url, code=302)
    with _cache_trava:
        _, cabecalhos, _ = _cache.get(video_id, (None, {}, 0))
    cab = dict(cabecalhos)
    if request.headers.get("Range"):
        cab["Range"] = request.headers["Range"]
    origem = requests.get(url, headers=cab, stream=True, timeout=30)
    repassar = {k: v for k, v in origem.headers.items()
                if k.lower() in ("content-type", "content-length", "content-range", "accept-ranges")}
    return Response(origem.iter_content(64 * 1024), status=origem.status_code, headers=repassar)


@app.get("/teste/<path:consulta>")
def teste(consulta):
    """Abra no navegador do celular: http://localhost:5000/teste/legiao urbana"""
    faixas = buscar_musica(consulta)
    if not faixas:
        return {"erro": "nada encontrado"}, 404
    inicio = time.time()
    url = resolver(faixas[0]["id"], espera=60)
    return {
        "musica": faixas[0],
        "proximas": [descrever(f) for f in faixas[1:6]],
        "link_ok": bool(url),
        "segundos_para_resolver": round(time.time() - inicio, 1),
    }


if __name__ == "__main__":
    if not SKILL_ID:
        log.warning("SKILL_ID vazio: qualquer skill poderá usar este servidor. Preencha o config.env!")
    if not PUBLIC_URL:
        log.warning("PUBLIC_URL vazio: preencha com o seu domínio do ngrok no config.env")
    log.info("Servidor iniciado na porta %s (modo %s)", PORT, MODO)
    app.run(host="127.0.0.1", port=PORT, threaded=True)
