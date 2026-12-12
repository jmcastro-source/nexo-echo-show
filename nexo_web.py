#!/usr/bin/env python3
# ===== NEXO WEB - el cerebro con cara y voz =====
# Lo arranca el iMac. El Echo (u otro aparato) abre la pagina en el navegador.
# La llave de Claude se queda SOLO aqui, en el iMac. El Echo nunca la ve.

import os
import time
import re
import json
import shutil
import subprocess
import tempfile
import urllib.request
import pantalla
import mensajes
import musica
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import casa  # control de los aparatos Kasa de la casa
except Exception:
    casa = None

AQUI = os.path.dirname(os.path.abspath(__file__))
PUERTO = 5151
PUERTO_HTTPS = 5152
MODELO = "claude-sonnet-5-5"   # cerebro: rapido y economico. Se puede cambiar.

# El 'claude' ya instalado en el iMac: Nexo piensa con la suscripcion del usuario,
# sin llave ni costo extra. Si se pone una CLAUDE_KEY en llaves.txt, se usa la API.
CLAUDE_BIN = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")

_PERSONALIDAD_BASE = (
    "Eres Nexo, el asistente personal de @@NOMBRE@@. "
    "Hablas en espanol sencillo, claro y con calma, como una mano derecha de confianza. "
    "Respuestas breves y utiles (1 a 4 frases), sin tecnicismos salvo que te los pidan. "
    "Si no sabes algo, lo dices con honestidad.\n\n"
    "CONTROLAS ESTOS APARATOS DE LA CASA (luces, abanicos, enchufes):\n"
    "@@LISTA@@\n\n"
    "Cuando @@NOMBRE@@ quiera ENCENDER, APAGAR o REGULAR EL BRILLO de un aparato, "
    "responde UNICAMENTE con una linea asi, sin ninguna otra palabra:\n"
    "#ACCION|encender|<nombre exacto de la lista>\n"
    "#ACCION|apagar|<nombre exacto de la lista>\n"
    "#ACCION|brillo|<nombre exacto de la lista>|<numero 1-100>\n"
    "Usa el nombre EXACTO de la lista. Si pide varias cosas, pon una linea #ACCION por cada una. "
    "Si menciona un aparato que no esta en la lista, dilo con palabras normales. "
    "Para cualquier otra cosa (conversar, preguntas), responde normal, SIN #ACCION.\n\n"
    "RECORDATORIOS Y PANTALLA DEL ECHO: si @@NOMBRE@@ pide que le recuerdes algo, responde SOLO "
    "#RECORDAR|<texto corto>. Si pide quitar un recordatorio: #QUITAR|<palabra clave>. "
    "Si pide modo noche o apagar la pantalla: #PANTALLA|noche; modo dia o encender pantalla: #PANTALLA|dia; "
    "que la pantalla decida sola segun la luz: #PANTALLA|auto; modo home view (caras): #PANTALLA|homeview. Una linea por cada pedido, sin mas palabras.\n\n"
    "IMESSAGE: si @@NOMBRE@@ pide mandar un mensaje a alguien, responde SOLO "
    "#MENSAJE|<nombre del contacto>|<texto del mensaje en primera persona de @@NOMBRE@@>. "
    "FACETIME: si pide llamar a alguien por FaceTime responde SOLO #LLAMAR|<nombre del contacto>|video "
    "(o |audio si pide solo voz). Tambien se confirma con #ENVIAR_SI igual que los mensajes. "
    "La llamada se hace en el iMac, no en el Echo; dilo si te lo preguntan. "
    "El sistema le preguntara si lo envia. Cuando el conteste que si (despues de esa pregunta) responde SOLO "
    "#ENVIAR_SI. Si contesta que no o cambia de idea, responde SOLO #ENVIAR_NO. "
    "NUNCA escribas #ENVIAR_SI por tu cuenta ni sin que el haya dicho que si.\n\n"
    "PALABRA DE ACTIVACION: si pide cambiar la palabra con la que lo activa, responde SOLO #PALABRA|<palabra nueva>. "
    "Si pide abrir los ajustes (idioma, pais, voz): #AJUSTES. Si dice si tiene o no TDAH: #TDAH|si o #TDAH|no.\n"
    "MUSICA: #MUSICA|apple|reproducir|<cancion, artista o lista> (o |spotify|). Acciones: reproducir, pausar, siguiente, anterior, volumen|<0-100>. "
    "Si no dice el servicio, usa apple.\n"
    "CONTROL DEL IMAC: si pide abrir una app del iMac, responde SOLO #ABRIR|<nombre de la app>. "
    "Si pide que le leas lo que envio desde el iPhone (receta o nota): #LEER. "
    "Nunca apagues, reinicies ni borres nada del iMac."
)

# Oido de Nexo: whisper.cpp local (para aparatos sin reconocimiento de voz, como el Echo).
# Se busca en la carpeta whisper/ junto a este archivo. Si no esta, /oir avisa con un error.
def _buscar_whisper():
    base = os.path.join(AQUI, "whisper")
    binario = ""
    for nombre in ("whisper-cli", "main"):
        for sub in ("", "build/bin"):
            ruta = os.path.join(base, sub, nombre)
            if os.path.isfile(ruta) and os.access(ruta, os.X_OK):
                binario = ruta
                break
        if binario:
            break
    modelo = ""
    mdir = os.path.join(base, "models")
    if os.path.isdir(mdir):
        # el mas preciso que haya: small > base > el resto
        for n in sorted(os.listdir(mdir), key=lambda x: (0 if 'small' in x else 1 if 'base' in x else 2, x)):
            if n.startswith("ggml-") and n.endswith(".bin"):
                modelo = os.path.join(mdir, n)
                break
    return binario, modelo

WHISPER_BIN, WHISPER_MODELO = _buscar_whisper()

# Memoria corta de la conversacion (se borra al apagar el iMac).
historial = []


def leer_valor(nombre):
    """Lee un valor de llaves.txt sin que nadie mas lo vea."""
    ruta = os.path.join(AQUI, "llaves.txt")
    try:
        with open(ruta, "r") as f:
            for linea in f:
                linea = linea.strip()
                if linea.startswith("#") or "=" not in linea:
                    continue
                n, v = linea.split("=", 1)
                if n.strip() == nombre:
                    return v.strip().strip('"')
    except FileNotFoundError:
        pass
    return ""


NOMBRE = leer_valor("NOMBRE") or "tu dueno"
_aparatos = "\n".join("- " + n for n in (casa.DISPOSITIVOS if casa else {}))
PERSONALIDAD = (_PERSONALIDAD_BASE.replace("@@NOMBRE@@", NOMBRE)
                .replace("@@LISTA@@", _aparatos or "- (ninguno configurado todavia)"))


def _nota_idioma():
    a = pantalla.ajustes()
    nombre = pantalla.NOMBRES_IDIOMA.get(a["idioma"], "espanol")
    extra = " (pais: %s)" % a["pais"] if a["pais"] else ""
    nota = "\nIDIOMA: responde siempre en %s%s. Tu palabra de activacion es \"%s\".\n" % (nombre, extra, a["palabra"])
    if a.get("tdah") == "si":
        nota += ("TU DUENO TIENE TDAH: respuestas MUY cortas (1 a 3 frases), espanol muy sencillo, un solo paso a la vez, "
                 "una sola pregunta al final, sin listas largas ni rodeos.\n")
    elif a.get("tdah") == "":
        nota += "Aun no sabes si tu dueno tiene TDAH. Si es natural, preguntale una vez; si dice que si o no, responde #TDAH|si o #TDAH|no.\n"
    return nota


def via_api(texto, key):
    """Camino con llave de API (de pago). Solo si hay CLAUDE_KEY en llaves.txt."""
    historial.append({"role": "user", "content": texto})
    mensajes = historial[-20:]
    datos = json.dumps({
        "model": MODELO,
        "max_tokens": 1024,
        "system": PERSONALIDAD + _nota_idioma(),
        "messages": mensajes,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=datos,
        headers={
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        respuesta = json.loads(r.read())
    texto_resp = respuesta["content"][0]["text"]
    historial.append({"role": "assistant", "content": texto_resp})
    return texto_resp


def _es_limite(t):
    return bool(re.search(r"limit|l[i\u00ed]mite|usage|quota|rate.?limit|too many|credit|reset", (t or "")[:400], re.I)) and len((t or "")) < 400


CODEX_BIN = next((x for x in (leer_valor("CODEX_RUTA"), shutil.which("codex"),
                               "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex") if x and os.path.isfile(x)), None)
_bloqueo = {"claude_hasta": 0.0}


def via_chatgpt(texto):
    """Plan B: ChatGPT (con la sesion de la app ChatGPT/Codex del usuario). Solo lectura, sin tocar archivos."""
    if not CODEX_BIN:
        raise RuntimeError("no hay ChatGPT/Codex instalado en el Mac")
    historial.append({"role": "user", "content": texto})
    partes = [PERSONALIDAD + _nota_idioma(), "", "Conversacion hasta ahora:"]
    for m in historial[-12:]:
        partes.append(("Tu: " if m["role"] == "user" else "Nexo: ") + m["content"])
    partes.append("Nexo:")
    salida_f = os.path.join(tempfile.gettempdir(), "nexo-codex-%d.txt" % os.getpid())
    try:
        res = subprocess.run([CODEX_BIN, "exec", "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
                              "--color", "never", "-o", salida_f, "\n".join(partes)],
                             capture_output=True, text=True, timeout=120, cwd=tempfile.gettempdir())
        salida = open(salida_f, encoding="utf-8").read().strip() if os.path.exists(salida_f) else ""
    finally:
        try:
            os.remove(salida_f)
        except OSError:
            pass
    if not salida:
        historial.pop()
        raise RuntimeError((res.stderr or "ChatGPT no respondio").strip()[-300:])
    historial.append({"role": "assistant", "content": salida})
    return salida


def via_cli(texto):
    """Camino gratis: usa el 'claude' instalado (la suscripcion del usuario)."""
    historial.append({"role": "user", "content": texto})
    partes = [PERSONALIDAD + _nota_idioma(), "", "Conversacion hasta ahora:"]
    for m in historial[-16:]:
        quien = "Tu" if m["role"] == "user" else "Nexo"
        partes.append(quien + ": " + m["content"])
    partes.append("Nexo:")
    prompt = "\n".join(partes)
    # El token gratis (de 'claude setup-token') va por variable de entorno,
    # solo para este proceso. Nunca sale del iMac.
    entorno = os.environ.copy()
    token = leer_valor("CLAUDE_TOKEN")
    if token and token != "PEGA_AQUI":
        entorno["CLAUDE_CODE_OAUTH_TOKEN"] = token
    res = subprocess.run(
        [CLAUDE_BIN, "-p", prompt, "--model", "haiku"],
        capture_output=True, text=True, timeout=120, env=entorno,
    )
    salida = (res.stdout or "").strip()
    if not salida or res.returncode != 0 or _es_limite(salida):
        historial.pop()
        raise RuntimeError(("limite: " if _es_limite(salida + (res.stderr or "")) else "") + (res.stderr or salida or "el claude no respondio").strip()[:300])
    historial.append({"role": "assistant", "content": salida})
    return salida


def _aplicar_accion(cuerpo):
    """Ejecuta una accion de casa. cuerpo: 'encender|Sala' o 'brillo|Sala|30'."""
    if casa is None:
        return "El control de la casa no esta disponible ahora mismo."
    partes = [p.strip() for p in cuerpo.split("|")]
    accion = partes[0].lower() if partes else ""
    nombre = partes[1] if len(partes) > 1 else ""
    if accion.startswith("encend"):
        ok, info = casa.encender(nombre)
        return ("Listo, encendi %s." % info) if ok else info
    if accion.startswith("apag"):
        ok, info = casa.apagar(nombre)
        return ("Listo, apague %s." % info) if ok else info
    if accion.startswith("brillo"):
        val = partes[2] if len(partes) > 2 else "50"
        ok, info = casa.brillo(nombre, val)
        return ("Listo, deje %s." % info) if ok else info
    return "No entendi esa accion de la casa."


def _abrir_app(nombre):
    """Abre una app del Mac por voz. Solo apps instaladas en /Applications o /System/Applications."""
    nombre = " ".join((nombre or "").replace("/", " ").replace(".app", "").split())[:40]
    if not nombre:
        return "No entendi que app abrir."
    for base in ("/Applications", "/System/Applications", "/System/Applications/Utilities", "/Applications/Utilities"):
        if os.path.isdir(os.path.join(base, nombre + ".app")):
            subprocess.run(["open", "-a", nombre], timeout=15)
            return "Listo, abri " + nombre + " en el iMac."
    return "No encuentro la app " + nombre + " en el iMac."


PROTEGIDAS = {"finder", "claude", "chatgpt", "system settings", "loginwindow"}


def _apps_abiertas():
    out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of (every process whose background only is false)'],
                         capture_output=True, text=True, timeout=15).stdout
    return [x.strip() for x in out.split(",") if x.strip()]


def _osa1(codigo):
    return subprocess.run(["osascript", "-e", codigo], capture_output=True, text=True, timeout=15).stdout.strip()


def _control_mac(n):
    """Control basico y seguro del iMac por voz. Nunca apaga, reinicia ni borra nada. Devuelve texto o None."""
    if re.search(r"\b(sube|subir|aumenta|mas)\b.*\bvolumen\b|\bvolumen\b.*\b(mas fuerte|arriba)\b", n):
        v = min(100, int(_osa1("output volume of (get volume settings)") or 50) + 15)
        _osa1("set volume output volume %d" % v)
        return "Volumen al %d por ciento." % v
    if re.search(r"\b(baja|bajar|disminuye|menos)\b.*\bvolumen\b|\bvolumen\b.*\b(mas bajo|abajo)\b", n):
        v = max(0, int(_osa1("output volume of (get volume settings)") or 50) - 15)
        _osa1("set volume output volume %d" % v)
        return "Volumen al %d por ciento." % v
    m = re.search(r"\bvolumen\b.*?\b(\d{1,3})\b", n)
    if m:
        v = max(0, min(100, int(m.group(1))))
        _osa1("set volume output volume %d" % v)
        return "Volumen al %d por ciento." % v
    if re.search(r"\b(silencia|silenciar|mute|calla el (mac|imac))\b", n):
        _osa1("set volume output muted true")
        return "Listo, en silencio."
    if re.search(r"\bquita el silencio\b|\bactiva el sonido\b", n):
        _osa1("set volume output muted false")
        return "Listo, con sonido."
    if re.search(r"\b(bloquea|bloquear)\b.*\b(pantalla|imac|mac)\b|\bduerme (la )?pantalla\b|\bapaga (la )?pantalla\b", n):
        subprocess.Popen(["pmset", "displaysleepnow"])
        return "Listo, pantalla apagada."
    m = re.match(r"^(?:cierra|cerrar|sal de|quita)\s+(?:la\s+|el\s+)?(?:app\s+|aplicacion\s+)?(.+)$", n)
    if m:
        objetivo = m.group(1)
        for nombre in _apps_abiertas():
            if _norm(nombre) == objetivo or _norm(nombre).startswith(objetivo):
                if _norm(nombre) in PROTEGIDAS:
                    return "Esa app la dejo abierta por seguridad."
                subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % nombre.replace('"', "")], timeout=15)
                return "Listo, cerre " + nombre + "."
        return "No veo abierta la app " + objetivo + "."
    m = re.match(r"^(?:busca|buscar|googlea|investiga)\s+(?:en (?:internet|google)\s+)?(.+)$", n)
    if m:
        import urllib.parse
        subprocess.run(["open", "https://www.google.com/search?q=" + urllib.parse.quote(m.group(1))], timeout=15)
        return "Listo, busque " + m.group(1) + " en el iMac."
    if re.search(r"\b(toma|haz|saca)\b.*\bcaptura\b|\bcaptura de pantalla\b", n):
        ruta = os.path.expanduser("~/Desktop/Captura Nexo %s.png" % time.strftime("%H-%M-%S"))
        subprocess.run(["screencapture", "-x", ruta], timeout=15)
        return "Listo, guarde la captura en el escritorio."
    if re.search(r"\bque apps? (tengo|hay|estan) abiertas?\b|\bque (tengo )?abierto\b", n):
        return "Tienes abiertas: " + ", ".join(_apps_abiertas()[:8]) + "."
    return None


def _aplauso(presencia):
    """Doble aplauso: si la camara ve a alguien, enciende (o apaga si ya estan prendidas) los aparatos de ESTA habitacion."""
    _tlog("aplauso recibido, presencia=%s" % presencia)
    cuarto = [x for x in pantalla.ajustes().get("cuarto", []) if casa is not None and x in casa.DISPOSITIVOS]
    if not cuarto:
        return {"ok": False, "info": "Elige en Ajustes cuales luces son de esta habitacion."}
    if not presencia:
        return {"ok": False, "info": "Oi el aplauso pero la camara no te ve, no cambio nada."}
    estados = _estados_casa()
    encender = not any(estados.get(n) for n in cuarto)
    hechos = []
    for n in cuarto:
        ok, _ = (casa.encender(n) if encender else casa.apagar(n))
        if ok:
            CASA_CACHE["estados"][n] = encender
            hechos.append(n)
    _tlog("aplauso -> %s %s" % ("enciende" if encender else "apaga", hechos))
    return {"ok": bool(hechos), "info": ("Luces encendidas: " if encender else "Luces apagadas: ") + ", ".join(hechos)}


def _enviar_a_mac(url):
    """Un enlace de musica (Apple Music / Spotify) se abre en el Mac; suena en sus bocinas."""
    if re.match(r"^https?://(music\.apple\.com|open\.spotify\.com)/", url or ""):
        subprocess.run(["open", url], timeout=15)
        return True
    return False


def _procesar(respuesta):
    """Si el cerebro pidio una accion de casa (#ACCION), la ejecuta y devuelve el aviso."""
    lineas = [l for l in respuesta.splitlines()
              if l.strip().startswith(("#ACCION", "#RECORDAR", "#QUITAR", "#PANTALLA",
                                       "#MENSAJE", "#LLAMAR", "#ENVIAR_SI", "#ENVIAR_NO", "#PALABRA", "#AJUSTES", "#MUSICA", "#ABRIR", "#LEER", "#TDAH"))]
    if not lineas:
        return respuesta
    resultados = []
    for l in lineas:
        l = l.strip()
        if l.startswith("#RECORDAR"):
            resultados.append(pantalla.agregar_recordatorio(l[len("#RECORDAR"):].lstrip("|: ")))
        elif l.startswith("#QUITAR"):
            resultados.append(pantalla.quitar_recordatorio(l[len("#QUITAR"):].lstrip("|: ")))
        elif l.startswith("#MENSAJE"):
            partes = l[len("#MENSAJE"):].lstrip("|: ").split("|", 1)
            resultados.append(mensajes.preparar(partes[0], partes[1] if len(partes) > 1 else ""))
        elif l.startswith("#PALABRA"):
            resultados.append(pantalla.cambiar_palabra(l[len("#PALABRA"):].lstrip("|: ")))
        elif l.startswith("#AJUSTES"):
            pantalla.AVISOS.append("abrir_ajustes")
            resultados.append("Abro los ajustes.")
        elif l.startswith("#TDAH"):
            resultados.append(pantalla.cambiar_tdah(l[len("#TDAH"):].lstrip("|: ")))
        elif l.startswith("#ABRIR"):
            resultados.append(_abrir_app(l[len("#ABRIR"):].lstrip("|: ")))
        elif l.startswith("#LEER"):
            pantalla.AVISOS.append("leer")
            resultados.append("Te leo lo ultimo que enviaste.")
        elif l.startswith("#MUSICA"):
            pm = (l[len("#MUSICA"):].lstrip("|: ").split("|") + ["", "", ""])[:3]
            resultados.append(musica.accion(pm[0], pm[1], pm[2]))
        elif l.startswith("#LLAMAR"):
            partes = l[len("#LLAMAR"):].lstrip("|: ").split("|", 1)
            resultados.append(mensajes.preparar_llamada(
                partes[0], not (len(partes) > 1 and "audio" in partes[1].lower())))
        elif l.startswith("#ENVIAR_SI"):
            # Seguro extra: solo se envia si lo ULTIMO que dijo @@NOMBRE@@ fue un "si".
            resultados.append(mensajes.enviar_pendiente() if _dijo_si(ULTIMO_TEXTO)
                              else "No envie nada: falta que me digas que si.")
        elif l.startswith("#ENVIAR_NO"):
            resultados.append(mensajes.cancelar())
        elif l.startswith("#PANTALLA"):
            resultados.append(pantalla.cambiar_modo(l[len("#PANTALLA"):].lstrip("|: ")))
        else:
            cuerpo = l[len("#ACCION"):].lstrip("|: ").strip()
            resultados.append(_aplicar_accion(cuerpo))
    return "\n".join(resultados)


ULTIMO_TEXTO = ""


def _dijo_si(t):
    import re
    if re.search(r"\bno\b", t.lower()):
        return False
    return bool(re.match(r"^\W*(si|sí|claro|dale|ok|okay|enviar?lo|manda(lo)?|envia(lo)?|adelante|por favor)\b", t.strip().lower()))


def _norm(t):
    import unicodedata
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", t).split())


_HORAS = ["doce", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once"]


TAREAS = []          # [{id, texto, estado, resultado, hora}]
CARPETA_TAREAS = os.path.expanduser("~/Nexo-Tareas")


def _llamar_aviso(texto_aviso=""):
    """Si TU lo activaste (nombre en Ajustes de Nexo Control), llama SOLO a esa persona por FaceTime audio."""
    try:
        nombre = (pantalla.ajustes().get("llamarme") or "").strip()
        if not nombre:
            return "sin nombre"
        r = mensajes.preparar_llamada(nombre, video=False)
        if not r.startswith("Voy a llamar"):
            return r
        return mensajes.enviar_pendiente()
    except Exception as e:
        return "error: " + str(e)[:100]


def _tarea_correr(t):
    """Claude trabaja solo, con permisos CHICOS: lee, busca en internet y escribe SOLO en ~/Nexo-Tareas.
    No ejecuta comandos ni toca otras carpetas."""
    os.makedirs(CARPETA_TAREAS, exist_ok=True)
    entorno = os.environ.copy()
    token = leer_valor("CLAUDE_TOKEN")
    if token and token != "PEGA_AQUI":
        entorno["CLAUDE_CODE_OAUTH_TOKEN"] = token
    orden = ("Eres el ayudante de una persona (puede tener TDAH): haz esta tarea y responde en espanol sencillo, "
             "en 3 frases como maximo. Si creas archivos, guardalos en esta carpeta. Tarea: " + t["texto"])
    try:
        r = subprocess.run(
            [CLAUDE_BIN, "-p", orden, "--model", "sonnet", "--permission-mode", "dontAsk",
             "--allowedTools", "Read", "Glob", "Grep", "WebSearch", "WebFetch", "Write", "Edit"],
            capture_output=True, text=True, timeout=600, env=entorno, cwd=CARPETA_TAREAS)
        t["resultado"] = (r.stdout or r.stderr or "Sin respuesta").strip()[:1500]
        t["estado"] = "lista" if r.returncode == 0 else "fallo"
    except Exception as e:
        t["resultado"] = str(e)[:300]
        t["estado"] = "fallo"
    _tlog("tarea %s -> %s | llamada: %s" % (t["id"], t["estado"], _llamar_aviso()))


def _tarea_nueva(texto):
    import threading
    t = {"id": len(TAREAS) + 1, "texto": texto[:500], "estado": "trabajando", "resultado": "", "hora": time.strftime("%H:%M")}
    TAREAS.append(t)
    del TAREAS[:-20]
    threading.Thread(target=_tarea_correr, args=(t,), daemon=True).start()
    return t


def _rapido(texto):
    """Respuestas al instante (como Alexa), sin pasar por el cerebro lento. Devuelve texto o None."""
    import time as _t
    n = _norm(texto)
    if re.search(r"\b(bluetooth|blutu|blututh|blue tooth)\b", n):
        if re.search(r"\b(mac|imac|computadora)\b", n):
            subprocess.run(["open", "x-apple.systempreferences:com.apple.BluetoothSettings"], timeout=15)
            return "Abri Bluetooth en tu Mac."
        try:
            return _control_echo("bluetooth")
        except Exception as e:
            return str(e)
    m_t = re.match(r"^(?:nexo[ ,]*)?(?:dile a claude|pidele a claude|pidele a la computadora|dile a la computadora|haz en la computadora|encargate de)\s+(?:que\s+)?(.{4,})$", n)
    if m_t:
        _tarea_nueva(m_t.group(1))
        return "Listo, lo estoy haciendo en la computadora. Cuando termine lo veras en Nexo Control."
    if re.search(r"\bque (?:hora|ora|ola|la|hola)? ?es\b|\bla hora\b", n):
        h, m = int(_t.strftime("%H")), int(_t.strftime("%M"))
        h12 = h % 12
        parte = "de la madrugada" if h < 6 else "de la manana" if h < 12 else "de la tarde" if h < 19 else "de la noche"
        base = ("Es la " if h12 == 1 else "Son las ") + _HORAS[h12]
        return base + ("" if m == 0 else " y " + str(m)) + " " + parte + "."
    if re.search(r"\bque (dia|fecha) es\b|\ba cuanto estamos\b", n):
        dias = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
        meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
        t = _t.localtime()
        return "Hoy es %s %d de %s." % (dias[t.tm_wday], t.tm_mday, meses[t.tm_mon - 1])
    if re.search(r"\b(pausa|pausar|para|parar|deten)\b.*\b(musica|cancion)\b|^(pausa|pausar)$", n):
        return musica.accion("apple", "pausar")
    if re.search(r"\b(siguiente|proxima|next)\b.*\b(cancion|musica)\b|^siguiente$", n):
        return musica.accion("apple", "siguiente")
    if re.search(r"\b(cancion|musica) anterior\b", n):
        return musica.accion("apple", "anterior")
    if re.search(r"\b(lee|leeme|leer)\b.*\b(receta|nota)\b", n):
        pantalla.AVISOS.append("leer")
        return "Te la leo."
    ctl = _control_mac(n)
    if ctl:
        return ctl
    m = re.match(r"^(?:pon|poner|ponme|reproduce|reproducir|toca)\s+(?:mi\s+|la\s+|mis\s+)?(?:(?:playlist|lista|musica)(?:\s+de)?\s+)?(.+)$", n)
    if m and not re.search(r"\b(luz|luces|abanico|alarma|temporizador)\b", n):
        return musica.accion("spotify" if "spotify" in n else "apple", "reproducir", m.group(1).replace("en spotify", "").strip())
    m = re.match(r"^(?:abre|abrir|abreme)\s+(.+)$", n)
    if m:
        return _abrir_app(m.group(1).title())
    m = re.match(r"^(?:por favor )?(enciende|prende|apaga|apagar|encender|prender)\s+(?:la |el |las |los )?(.+)$", n)
    if m and casa is not None:
        accion = "encender" if m.group(1) in ("enciende", "prende", "encender", "prender") else "apagar"
        resto = m.group(2)
        mejor = None
        for nombre in casa.DISPOSITIVOS:
            nn = _norm(nombre)
            toks = [x for x in nn.split() if x not in ("luz", "de", "la", "el")]
            if toks and all(x in resto.split() for x in toks) and (mejor is None or len(nn) > len(mejor[1])):
                mejor = (nombre, nn)
        if mejor:
            return _aplicar_accion(accion + "|" + mejor[0])
    return None


def _tlog(m):
    try:
        with open(os.path.join(AQUI, "tiempos.log"), "a") as f:
            f.write(time.strftime("%H:%M:%S ") + m + "\n")
    except OSError:
        pass


def preguntar_a_nexo(texto):
    """Elige el cerebro: si hay llave de API la usa; si no, el 'claude' gratis."""
    global ULTIMO_TEXTO
    ULTIMO_TEXTO = texto
    _t1 = time.time()
    rapida = _rapido(texto)
    if rapida:
        _tlog("rapido %.2fs %r" % (time.time() - _t1, texto))
    if rapida:
        historial.append({"role": "user", "content": texto})
        historial.append({"role": "assistant", "content": rapida})
        return rapida
    key = leer_valor("CLAUDE_KEY")
    respuesta = None
    if time.time() >= _bloqueo["claude_hasta"]:
        try:
            respuesta = via_api(texto, key) if (key and key != "PEGA_AQUI") else via_cli(texto)
            _tlog("cerebro claude %.1fs" % (time.time() - _t1))
        except Exception as e:
            if "limite" in str(e).lower() or _es_limite(str(e)):
                _bloqueo["claude_hasta"] = time.time() + 900   # 15 min usando ChatGPT, luego reintenta Claude
            _tlog("claude fallo (%s) -> ChatGPT" % str(e)[:80])
    if respuesta is None:
        respuesta = via_chatgpt(texto)
        _tlog("cerebro chatgpt %.1fs" % (time.time() - _t1))
    return _procesar(respuesta)


PAGINA = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Nexo</title>
<meta name="description" content="Nexo, tu asistente personal.">
<meta name="theme-color" content="#05060a">
<!-- App instalable (PWA): funciona en iPhone, iPad, Mac, iMac, Quest y Android -->
<link rel="manifest" href="/manifest.webmanifest">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Nexo">
<link rel="apple-touch-icon" href="/icono-180.png">
<link rel="apple-touch-icon" sizes="167x167" href="/icono-167.png">
<link rel="apple-touch-icon" sizes="152x152" href="/icono-152.png">
<link rel="apple-touch-icon" sizes="120x120" href="/icono-120.png">
<link rel="icon" type="image/png" sizes="192x192" href="/icono-192.png">
<link rel="icon" type="image/png" sizes="512x512" href="/icono-512.png">
<style>
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body { margin: 0; height: 100%; background: #05060a; color: #e8ecf4;
    font-family: -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; overflow: hidden; }
  body { display: flex; flex-direction: column; }
  header { display: flex; align-items: center; gap: 10px;
    padding: calc(10px + env(safe-area-inset-top)) 16px 10px;
    border-bottom: 1px solid #141a2a; }
  .punto { width: 12px; height: 12px; border-radius: 50%; background: #35e0c0;
    box-shadow: 0 0 10px #35e0c0, 0 0 22px #35e0c0; animation: lat 2.6s ease-in-out infinite; }
  @keyframes lat { 0%,100% { opacity: .5; } 50% { opacity: 1; } }
  h1 { font-size: 18px; margin: 0; letter-spacing: 3px; font-weight: 600; }
  h1 small { display:block; font-size:10px; letter-spacing:1px; color:#5f6b85; font-weight:400; }
  #chat { flex: 1; overflow-y: auto; padding: 14px 16px; display: flex;
    flex-direction: column; gap: 10px; }
  .msg { max-width: 82%; padding: 10px 14px; border-radius: 16px; font-size: 16px;
    line-height: 1.35; white-space: pre-wrap; word-wrap: break-word; }
  .yo { align-self: flex-end; background: #1b2740; border-bottom-right-radius: 4px; }
  .nexo { align-self: flex-start; background: #0e2a26; border: 1px solid #1d4d45;
    border-bottom-left-radius: 4px; }
  .pensando { align-self: flex-start; color: #6b7794; font-style: italic; font-size: 15px; }
  footer { display: flex; gap: 8px;
    padding: 10px 12px calc(10px + env(safe-area-inset-bottom));
    border-top: 1px solid #141a2a; background: #080a12; }
  #texto { flex: 1; border: none; border-radius: 22px; padding: 12px 16px; font-size: 16px;
    background: #141a2a; color: #e8ecf4; outline: none; }
  button { border: none; border-radius: 22px; padding: 0 18px; font-size: 18px; cursor: pointer;
    background: #1f6; color: #042; font-weight: 700; }
  #mic { background: #22304e; color: #cfe; min-width: 54px; }
  #mic.oyendo { background: #e0356b; color: #fff; animation: lat 1s infinite; }
  #instalar { margin-left: auto; background: #14251f; color: #bfffea; border: 1px solid #28614f;
    min-height: 38px; padding: 0 12px; font-size: 13px; }
  #instalar[hidden] { display: none; }
#caras{position:fixed;inset:0;background:#05080c;display:none;z-index:40;color:#cfeee8;font-family:-apple-system,Roboto,sans-serif;overflow:hidden}
#caras.on{display:block}
#carril{display:flex;height:100%;width:600%;transition:transform .35s ease}
.cara{width:16.6667%;height:100%;box-sizing:border-box;padding:3vh 4vw;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.cara h2{margin:0 0 1.5vh;font-weight:300;font-size:3.6vh;color:#35e0c0;letter-spacing:.1em;text-transform:uppercase}
#cr{font-size:26vh;line-height:1;font-weight:200}
.lista div{font-size:5vh;margin:.8vh 0;color:#bfe9e1}
.fichas{display:grid;grid-template-columns:repeat(4,1fr);gap:1.6vh;width:100%}
.ficha{border:1px solid #1d4a43;border-radius:2vh;padding:2.4vh 1vw;font-size:3.4vh;background:#0b1a18;color:#7fb3aa}
.ficha.si{background:#35e0c0;color:#03120f;border-color:#35e0c0}
#camimg{max-width:100%;max-height:78vh;border-radius:2vh}
#inicio{position:fixed;inset:0;background:rgba(3,8,10,.96);display:none;z-index:45;color:#cfeee8;font-family:-apple-system,Roboto,sans-serif;align-items:center;justify-content:center}
#inicio.on{display:flex}
#apps{display:grid;grid-template-columns:repeat(4,1fr);gap:3vh 3vw;width:84vw}
.app{text-align:center;font-size:3.2vh;color:#9fd6cc}
.app i{display:block;font-style:normal;font-size:9vh;background:#0b1a18;border:1px solid #1d4a43;border-radius:3vh;padding:1.6vh 0;margin-bottom:.8vh}
#caras{background-size:cover;background-position:center}
#caras.confondo::before{content:"";position:absolute;inset:0;background:rgba(0,0,0,.45);pointer-events:none}
#fondobtn{position:absolute;left:2vw;bottom:1vh;font-size:3.2vh;background:#0b1a18;color:#35e0c0;border:1px solid #1d4a43;border-radius:3vh;padding:1vh 2vw;z-index:3}
.cara{position:relative;z-index:1}
#fotocara{padding:0 !important;position:relative;background:#000}
#fondo{position:absolute;inset:-5%;width:110%;height:110%;object-fit:cover;filter:blur(28px) brightness(.55)}
#foto{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;transition:opacity .5s}
#puntos{position:absolute;bottom:1.6vh;left:0;right:0;text-align:center;font-size:3vh;color:#1d4a43}
#puntos b{color:#35e0c0}
#hablar{position:absolute;right:2vw;bottom:1vh;font-size:3.4vh;background:#0b1a18;color:#35e0c0;border:1px solid #1d4a43;border-radius:3vh;padding:1vh 2vw}
#asist{position:fixed;left:0;right:0;bottom:0;z-index:55;display:none;padding:1.2vh 4vw 1.6vh;box-sizing:border-box;color:#03120f;font-family:-apple-system,Roboto,sans-serif;font-size:3.2vh;text-align:center;font-weight:500}
#asist.on{display:block}
#asist.escuchando{background:linear-gradient(90deg,#35e0c0,#2fa8ff);animation:pulso 1.2s infinite}
#asist.pensando{background:linear-gradient(90deg,#ffd166,#ff9f43);animation:pulso .8s infinite}
#asist.hablando{background:linear-gradient(90deg,#9b7bff,#2fa8ff)}
@keyframes pulso{50%{opacity:.6}}
#ajustes{position:fixed;inset:0;background:#05080c;display:none;z-index:60;color:#cfeee8;font-family:-apple-system,Roboto,sans-serif;overflow:auto;padding:2vh 3vw;box-sizing:border-box}
#ajustes.on{display:block}
#ajustes h2{margin:0 0 1vh;font-weight:300;color:#35e0c0;letter-spacing:.08em;font-size:4vh}
.ajg{display:grid;grid-template-columns:1fr 1fr;gap:1.4vh 3vw}
#ajustes label{display:block;font-size:2.8vh;color:#9fd6cc}
#ajustes select,#ajustes input{width:100%;font-size:3.2vh;padding:1.1vh 1vw;margin-top:.4vh;background:#0b1a18;color:#cfeee8;border:1px solid #1d4a43;border-radius:1.4vh;box-sizing:border-box}
.ajb{margin-top:2vh;display:flex;gap:2vw;flex-wrap:wrap}
.ajb button{font-size:3.2vh;padding:1.2vh 2.4vw;border-radius:2vh;border:1px solid #1d4a43;background:#0b1a18;color:#35e0c0}
.ajb button.pri{background:#35e0c0;color:#03120f;border:0}
#ajnota{font-size:2.4vh;opacity:.7;margin-top:1vh}
#noche{position:fixed;inset:0;background:#000;display:none;flex-direction:column;align-items:center;justify-content:center;z-index:50;color:#2f6f65;font-family:-apple-system,Roboto,sans-serif;text-align:center}
#noche.on{display:flex}
#nh{font-size:30vh;line-height:1;font-weight:200;letter-spacing:.02em}
#nf{font-size:6vh;margin-top:1vh;opacity:.8}
#nw{margin-top:3vh;font-size:4.6vh;line-height:1.35;color:#2a5f57;max-width:90vw}
#nw div{margin:.3vh 0}
</style>
</head>
<body>
  <div id="asist"></div>
  <div id="ajustes"><h2>Ajustes de Nexo</h2><div class="ajg">
    <div><label>Idioma<select id="aj_idioma"></select></label></div>
    <div><label>Pa\u00eds<select id="aj_pais"></select></label></div>
    <div><label>Voz / acento<select id="aj_voz"></select></label></div>
    <div><label>Palabra para activarme<input id="aj_palabra" maxlength="20" autocomplete="off"></label></div>
    <div><label>\u00bfTienes TDAH? (as\u00ed te hablo mejor)<select id="aj_tdah" autocomplete="off"><option value="">Elige...</option><option value="si">S\u00ed</option><option value="no">No</option><option value="nd">Prefiero no decir</option></select></label></div>
    <div style="grid-column:1/3"><label>Luces de esta habitaci\u00f3n (aplauso doble las prende o apaga)</label><div id="aj_cuarto" style="display:flex;flex-wrap:wrap;gap:1vh 2vw;font-size:2.8vh;margin-top:.6vh"></div></div>
  </div><div id="ajnota"></div>
  <div class="ajb"><button id="aj_probar" type="button">&#128266; Probar voz</button><button id="aj_guardar" class="pri" type="button">Guardar</button><button id="aj_cerrar" type="button">M\u00e1s tarde</button></div></div>
  <div id="inicio"><div id="apps">
    <div class="app" data-a="cal"><i>&#128197;</i>Calendario</div>
    <div class="app" data-a="rec"><i>&#9989;</i>Recordatorios</div>
    <div class="app" data-a="msg"><i>&#128172;</i>Mensajes</div>
    <div class="app" data-a="ft"><i>&#128249;</i>FaceTime</div>
    <div class="app" data-a="casa"><i>&#127968;</i>Casa</div>
    <div class="app" data-a="cam"><i>&#128247;</i>Camara</div>
    <div class="app" data-a="fot"><i>&#128444;</i>Fotos</div>
    <div class="app" data-a="hab"><i>&#127908;</i>Hablar</div>
    <div class="app" data-a="aj"><i>&#9881;</i>Ajustes</div>
  </div></div>
  <div id="caras"><div id="carril">
    <div class="cara"><div id="cr"></div><div id="cf" style="font-size:5vh;opacity:.8"></div><div id="cp" class="lista" style="margin-top:2vh"></div></div>
    <div class="cara" id="fotocara"><button id="fondobtn" type="button">&#128444; Poner de fondo</button><img id="fondo" alt=""><img id="foto" alt=""><div id="fotovacia" style="display:none;font-size:4vh;opacity:.7">Pon fotos (.jpg o .png) en la carpeta <b>Nexo/fotos</b> del iMac y se ven aqui.</div></div>
    <div class="cara"><h2>Calendario</h2><div id="cc" class="lista"></div><h2 style="margin-top:3vh">Recordatorios</h2><div id="ck" class="lista"></div></div>
    <div class="cara"><h2>Casa</h2><div id="cz" class="fichas"></div></div>
    <div class="cara"><h2>Camara</h2><img id="camimg" alt=""></div>
    <div class="cara" id="cbuzon"><h2>Enviado desde tu iPhone</h2><div id="cbz" class="lista" style="max-height:60vh;overflow:auto;text-align:left;font-size:3vh"></div></div>
  </div><div id="puntos"></div><button id="hablar" type="button">&#128172; Hablar con Nexo</button></div>
  <div id="noche"><div id="nh"></div><div id="nf"></div><div id="nw"></div></div>
  <header>
    <div class="punto"></div>
    <h1>NEXO <small>tu asistente personal</small></h1>
    <a id="vercam" href="/camara/ver" title="Ver la camara del Echo" style="color:inherit;text-decoration:none;font-size:20px;margin-right:10px">&#128249;</a>
    <button id="ajbtn" type="button" title="Ajustes" style="background:none;border:0;color:inherit;font-size:22px;margin-right:6px">&#9881;</button>
    <button id="instalar" type="button" title="Instalar Nexo en este dispositivo">Instalar</button>
  </header>
  <div id="chat"></div>
  <footer>
    <button id="mic" title="Hablar">&#127908;</button>
    <input id="texto" placeholder="Di Nexo o escribe&hellip;" autocomplete="off">
    <button id="enviar">&#10148;</button>
  </footer>

<script>
const chat = document.getElementById('chat');
const caja = document.getElementById('texto');
const btnEnviar = document.getElementById('enviar');
const btnMic = document.getElementById('mic');

let asistTimer = null;
function asistente(estado, texto) {
  const a = document.getElementById('asist'); if (!a) return;
  clearTimeout(asistTimer);
  if (!estado) { a.className = ''; return; }
  a.className = 'on ' + estado;
  a.textContent = texto || ({ escuchando: 'Te escucho\u2026', pensando: 'Pensando\u2026', hablando: '' })[estado];
  if (estado === 'hablando') asistTimer = setTimeout(() => asistente(''), 25000);
}
function burbuja(texto, clase) {
  const d = document.createElement('div');
  d.className = 'msg ' + clase;
  d.textContent = texto;
  chat.appendChild(d);
  chat.scrollTop = chat.scrollHeight;
  return d;
}

// Voz: que Nexo hable
let reiniciarEscucha = null;
let vocesMac = [];
fetch('/voces').then(r => r.json()).then(l => { vocesMac = l; }).catch(() => {});
function elegirVozMac(aj) {
  const i = aj.idioma || 'es', pais = aj.pais || '';
  const mismoIdioma = vocesMac.filter(v => v.lang.split('-')[0] === i);
  const v = mismoIdioma.find(x => x.lang.split('-')[1] === pais) || mismoIdioma[0];
  return v ? v.name : '';
}
function hablar(texto, mantenerBarra) {
  const aj = (typeof panel !== 'undefined' && panel.ajustes) || {};
  const fin = () => {
    hablando = false;
    if (!mantenerBarra && !esperandoOrden) asistente('');
    if (esperandoOrden) procesando = false;
    if (escuchaActiva && !procesando && reiniciarEscucha) setTimeout(reiniciarEscucha, 350);
  };
  try {
    if (escuchaActiva) { hablando = true; try { reconocimiento.stop(); } catch (e) {} }
    const usarMac = !window.speechSynthesis || (aj.voz || '').indexOf('srv:') === 0;
    if (usarMac) {
      // El aparato (como el Echo) no trae voz en el navegador: habla la voz del Mac, con el pais/acento elegido.
      hablando = true;
      const nombre = (aj.voz || '').replace(/^srv:/, '') || elegirVozMac(aj);
      if (window.audioNexo) { try { window.audioNexo.pause(); } catch (e) {} }
      const a = new Audio('/voz?t=' + encodeURIComponent(texto) + '&v=' + encodeURIComponent(nombre));
      window.audioNexo = a;
      a.onended = a.onerror = fin;
      a.play().catch(fin);
      return;
    }
    const u = new SpeechSynthesisUtterance(texto);
    u.lang = aj.configurado ? (aj.idioma + (aj.pais ? '-' + aj.pais : '')) : 'es-ES';
    if (aj.voz) { const v = vocesDisponibles().find(x => x.name === aj.voz); if (v) { u.voice = v; u.lang = v.lang; } }
    u.rate = 1.0;
    u.onend = u.onerror = fin;
    speechSynthesis.cancel();
    speechSynthesis.speak(u);
  } catch (e) { fin(); }
}

let escuchaActiva = false;
let esperandoOrden = false;
let procesando = false;
let hablando = false;
let reconocimiento = null;

async function enviar(textoForzado) {
  const texto = String(textoForzado === undefined ? caja.value : textoForzado).trim();
  if (!texto) return;
  if (escuchaActiva) { procesando = true; try { reconocimiento.stop(); } catch (e) {} }
  caja.value = '';
  burbuja(texto, 'yo');
  const esperando = burbuja('Nexo esta pensando\u2026', 'pensando');
  asistente('pensando', 'Pensando\u2026');
  const aviso = setTimeout(() => { if (!hablando) hablar('Un momento.', true); }, 2500);
  try {
    const r = await fetch('/preguntar', {
      method: 'POST',
      headers: {'content-type': 'application/json'},
      body: JSON.stringify({texto})
    });
    clearTimeout(aviso);
    const data = await r.json();
    esperando.remove();
    if (data.respuesta) {
      burbuja(data.respuesta, 'nexo');
      asistente('hablando', data.respuesta.length > 140 ? data.respuesta.slice(0, 137) + '\u2026' : data.respuesta);
      hablar(data.respuesta);
      setTimeout(() => { if (typeof traerPanel === 'function') traerPanel(); }, 400);
    } else {
      burbuja('(Ups: ' + (data.error || 'algo fallo') + ')', 'nexo');
    }
  } catch (e) {
    esperando.remove();
    burbuja('(No pude conectar con el cerebro: ' + e + ')', 'nexo');
  } finally {
    procesando = false;
    if (escuchaActiva && !hablando) setTimeout(iniciarEscucha, 400);
  }
}

btnEnviar.addEventListener('click', enviar);
caja.addEventListener('keydown', e => { if (e.key === 'Enter') enviar(); });

// Activación por voz: toca el micrófono y di "Nexo" para despertarlo.
const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Rec && !/Android/i.test(navigator.userAgent)) {
  reconocimiento = new Rec();
  reconocimiento.lang = 'es-ES';
  reconocimiento.continuous = true;
  reconocimiento.interimResults = false;
  reconocimiento.maxAlternatives = 1;
  function iniciarEscucha() {
    if (!escuchaActiva || procesando || hablando) return;
    try { reconocimiento.start(); } catch (e) {}
  }
  reiniciarEscucha = iniciarEscucha;
  function desactivarEscucha() {
    escuchaActiva = false;
    esperandoOrden = false;
    btnMic.classList.remove('oyendo');
    btnMic.title = 'Activar escucha con “Nexo”';
    btnMic.setAttribute('aria-label', 'Activar escucha con Nexo');
    try { reconocimiento.stop(); } catch (e) {}
  }
  btnMic.addEventListener('click', () => {
    if (escuchaActiva) { desactivarEscucha(); return; }
    escuchaActiva = true;
    btnMic.classList.add('oyendo');
    btnMic.title = 'Escuchando: di “Nexo” · toca para apagar';
    btnMic.setAttribute('aria-label', 'Escuchando. Toca para apagar el micrófono');
    iniciarEscucha();
  });
  reconocimiento.onresult = e => {
    const dicho = (e.results[e.resultIndex][0].transcript || '').trim();
    if (esperandoOrden) { esperandoOrden = false; enviar(dicho); return; }
    const partes = dicho.match(/\\bnexo\\b[,.!?;:]?\\s*(.*)$/i);
    if (!partes) return;
    const orden = (partes[1] || '').trim();
    if (orden) { enviar(orden); return; }
    esperandoOrden = true;
    procesando = true;
    try { reconocimiento.stop(); } catch (e) {}
    burbuja('Nexo activado. Di tu orden.', 'nexo');
    hablar('Te escucho.');
  };
  reconocimiento.onend = () => {
    if (escuchaActiva && !procesando && !hablando) setTimeout(iniciarEscucha, 350);
  };
  reconocimiento.onerror = e => {
    if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
      desactivarEscucha();
      burbuja('El navegador no permitió usar el micrófono. Revisa el permiso de Nexo.', 'nexo');
    }
  };
} else if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
  // Aparatos sin reconocimiento de voz (como el Echo): el aparato solo graba frases cortas
  // y las manda al iMac (/oir), que las convierte en texto con whisper. Nada sale de tu WiFi.
  let flujo = null, ctxAudio = null, nodo = null;
  let trozos = [], hayVoz = false, silencioMs = 0, vozMs = 0, ruido = 0.008;
  let transcribiendo = false, fallos = 0;
  const MAX_MS = 7000, SILENCIO_FIN = 600, MIN_VOZ = 400;
  let previo = [];

  function envolverWav(muestras, tasa) {
    const n = muestras.length, b = new ArrayBuffer(44 + n * 2), v = new DataView(b);
    const t = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    t(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); t(8, 'WAVE'); t(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, tasa, true); v.setUint32(28, tasa * 2, true); v.setUint16(32, 2, true);
    v.setUint16(34, 16, true); t(36, 'data'); v.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) {
      const s = Math.max(-1, Math.min(1, muestras[i]));
      v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return b;
  }

  function a16k(datos, tasa) {
    if (tasa === 16000) return datos;
    const razon = tasa / 16000, n = Math.floor(datos.length / razon), s = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = Math.floor(i * razon), z = Math.min(datos.length, Math.floor((i + 1) * razon));
      let suma = 0; for (let k = a; k < z; k++) suma += datos[k];
      s[i] = suma / Math.max(1, z - a);
    }
    return s;
  }

  function reActivacion() {
  const p = ((panel.ajustes && panel.ajustes.palabra) || 'nexo').toLowerCase().trim();
  const lista = p === 'nexo' ? ['nexo', 'nexus', 'necso', 'neso', 'nekso', 'nxo', 'nesso', 'mexo', 'nexos', 'lexo'] : [p];
  const alt = lista.map(x => x.replace(/[^a-z0-9 \u00e0-\u00ff]/gi, '').replace(/ +/g, '\\\\s+')).join('|');
  return new RegExp('\\\\b(?:' + alt + ')\\\\b[,.!?;:]?\\\\s*(.*)$', 'i');
}
function dichoDeOido(dicho) {
    if (esperandoOrden) { esperandoOrden = false; procesando = false; enviar(dicho); return; }
    const partes = dicho.match(reActivacion());
    if (!partes) return;
    const orden = (partes[1] || '').trim();
    if (orden.length > 1) { window.despertarPantalla(20); asistente('escuchando', '\u201c' + orden + '\u201d'); enviar(orden); return; }
    esperandoOrden = true; window.despertarPantalla(60);
    setTimeout(() => { if (esperandoOrden) { esperandoOrden = false; asistente(''); } }, 8000);
    burbuja('Nexo activado. Di tu orden.', 'nexo');
    asistente('escuchando', 'Te escucho\u2026 di tu orden');
    hablar('Te escucho.', true);
  }

  async function mandarAlOido(muestras, tasa) {
    transcribiendo = true;
    try {
      const wav = envolverWav(a16k(muestras, tasa), 16000);
      const r = await fetch('/oir', { method: 'POST', headers: {'content-type': 'audio/wav'}, body: wav });
      const data = await r.json();
      if (data.error) {
        if (++fallos === 1) burbuja('(No pude oir: ' + data.error + ')', 'nexo');
        if (/no esta instalado/.test(data.error)) desactivarEscucha();
      } else {
        fallos = 0;
        const dicho = (data.texto || '').trim();
        if (dicho) dichoDeOido(dicho);
      }
    } catch (e) {
      if (++fallos === 1) burbuja('(No pude conectar con el oido de Nexo)', 'nexo');
    } finally { transcribiendo = false; }
  }

  function cerrarFrase(tasa) {
    const largo = trozos.reduce((a, c) => a + c.length, 0), todo = new Float32Array(largo);
    let p = 0; for (const c of trozos) { todo.set(c, p); p += c.length; }
    let pico = 0; for (let i = 0; i < todo.length; i++) { const a = Math.abs(todo[i]); if (a > pico) pico = a; }
    if (pico > 0.001) { const g = Math.min(20, 0.9 / pico); for (let i = 0; i < todo.length; i++) todo[i] *= g; }
    const quedaVoz = vozMs >= MIN_VOZ;
    trozos = []; hayVoz = false; silencioMs = 0; vozMs = 0;
    if (quedaVoz) mandarAlOido(todo, tasa);
  }

  let ultAplauso = 0, candAplauso = null, rmsAnterior = 0.01, picoAnterior = 0, aplausoBloqueo = 0;
  function detectarAplauso(datos, ms) {
    let pico = 0, e = 0;
    for (let i = 0; i < datos.length; i++) { const a = Math.abs(datos[i]); if (a > pico) pico = a; e += datos[i] * datos[i]; }
    const rms = Math.sqrt(e / datos.length), previo = rmsAnterior;
    rmsAnterior = rms;
    const picoPrevio = picoAnterior; picoAnterior = pico;
    if (!escuchaActiva || hablando || Date.now() < aplausoBloqueo) { candAplauso = null; return; }
    if (candAplauso) {                       // un aplauso empieza fuerte y se apaga rapido; la voz se sostiene
      const ok = rms < candAplauso.rms * 0.5, t = candAplauso.t; candAplauso = null;
      if (ok) {
        const dt = t - ultAplauso;
        if (dt > 150 && dt < 1400) { ultAplauso = 0; aplausoBloqueo = Date.now() + 4000; hacerAplauso(); }
        else ultAplauso = t;
      }
      return;
    }
    if (pico > 0.3 && picoPrevio < pico * 0.5) candAplauso = { rms, t: Date.now() };
  }
  async function hacerAplauso() {
    const presencia = Date.now() - (window.ultimoMovimiento || 0) < 60000;
    asistente('escuchando', 'Aplauso doble\u2026');
    try {
      const r = await (await fetch('/aplauso', { method: 'POST', body: JSON.stringify({ presencia }) })).json();
      asistente('hablando', r.info || '');
      if (typeof traerCasa === 'function') { await traerCasa(); if (typeof pintarCaras === 'function') pintarCaras(); }
    } catch (e) { asistente('hablando', 'No pude con las luces.'); }
    setTimeout(() => asistente(''), 3500);
  }
  async function iniciarOido() {
    try {
      if (!flujo) {
        flujo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true, channelCount: 1 } });
        ctxAudio = new (window.AudioContext || window.webkitAudioContext)();
        const fuente = ctxAudio.createMediaStreamSource(flujo);
        nodo = ctxAudio.createScriptProcessor(4096, 1, 1);
        nodo.onaudioprocess = ev => {
          const datos = ev.inputBuffer.getChannelData(0), ms = datos.length / ctxAudio.sampleRate * 1000;
          // detectarAplauso(datos, ms); (desactivado a pedido del dueño)
          if (!escuchaActiva || procesando || hablando || transcribiendo) {
            trozos = []; hayVoz = false; silencioMs = 0; vozMs = 0; return;
          }
          let e = 0; for (let i = 0; i < datos.length; i++) e += datos[i] * datos[i];
          const rms = Math.sqrt(e / datos.length), umbral = Math.max(0.015, ruido * 3);
          if (rms > umbral) { if (!hayVoz) trozos = previo.slice(); hayVoz = true; silencioMs = 0; vozMs += ms; }
          else { silencioMs += ms; if (!hayVoz) ruido = ruido * 0.95 + rms * 0.05; }
          if (hayVoz) trozos.push(new Float32Array(datos));
          const dur = trozos.length * ms;
          if (hayVoz && (silencioMs > SILENCIO_FIN || dur > MAX_MS)) cerrarFrase(ctxAudio.sampleRate);
          else if (!hayVoz) { previo.push(new Float32Array(datos)); if (previo.length > 3) previo.shift(); }
        };
        fuente.connect(nodo); nodo.connect(ctxAudio.destination);
      }
      if (ctxAudio.state === 'suspended') await ctxAudio.resume();
      return true;
    } catch (e) {
      burbuja('El aparato no dejó usar el micrófono. Revisa el permiso de Nexo.', 'nexo');
      return false;
    }
  }

  function desactivarEscucha() {
    escuchaActiva = false; esperandoOrden = false;
    btnMic.classList.remove('oyendo');
    btnMic.title = 'Activar escucha con “Nexo”';
    btnMic.setAttribute('aria-label', 'Activar escucha con Nexo');
  }
  async function activarEscucha() {
    if (!(await iniciarOido())) return;
    escuchaActiva = true;
    btnMic.classList.add('oyendo');
    btnMic.title = 'Escuchando: di “Nexo” · toca para apagar';
    btnMic.setAttribute('aria-label', 'Escuchando. Toca para apagar el micrófono');
  }
  window.iniciarEscucha = function () {};
  reiniciarEscucha = function () {};
  btnMic.addEventListener('click', () => { escuchaActiva ? desactivarEscucha() : activarEscucha(); });
  // En el Echo (kiosko) intenta quedar escuchando solo; si el aparato pide un toque, basta tocar el micrófono.
  if (/Android/i.test(navigator.userAgent)) activarEscucha();
} else {
  btnMic.title = 'Este navegador no ofrece micrófono';
  btnMic.disabled = true;
  btnMic.style.opacity = '.45';
}



// ---- Pantalla: modo noche (por poca luz o por orden), hora, calendario, recordatorios ----
const noche = document.getElementById('noche'), nh = document.getElementById('nh'),
      nf = document.getElementById('nf'), nw = document.getElementById('nw');
let panel = { config: { automatico: true, umbral_noche: 30, umbral_dia: 50, segundos_para_noche: 20 }, widgets: [], forzado: '', eventos: [], recordatorios: [] };
let luzActual = null, oscuroDesde = 0, claroDesde = 0, despiertoHasta = 0, nocheAuto = false;
const esc = t => String(t).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function pintarNoche() {
  const f = new Date();
  nh.textContent = f.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit', hour12: false });
  const quiere = id => panel.widgets.some(w => w.tipo === id);
  nf.textContent = quiere('fecha') ? f.toLocaleDateString('es', { weekday: 'long', day: 'numeric', month: 'long' }) : '';
  nh.style.display = quiere('hora') ? '' : 'none';
  let h = '';
  for (const w of panel.widgets) {
    if (w.tipo === 'calendario') h += panel.eventos.slice(0, 3).map(e => '<div>' + esc(e.hora) + ' · ' + esc(e.titulo) + '</div>').join('');
    else if (w.tipo === 'recordatorios') h += panel.recordatorios.slice(0, 3).map(r => '<div>• ' + esc(r) + '</div>').join('');
    else if (w.tipo === 'texto') h += '<div>' + esc(w.texto || '') + '</div>';
  }
  nw.innerHTML = h;
}
function decidirNoche() {
  const ahora = Date.now();
  let on;
  if (panel.forzado === 'noche') on = true;
  else if (panel.forzado === 'dia') on = false;
  else on = nocheAuto;
  if (ahora < despiertoHasta) on = false;
  // Siempre activo: con el asistente configurado, nunca se apaga ni se pone en modo noche
  if (panel.ajustes && panel.ajustes.configurado) {
    on = false;
    const c = document.getElementById('caras');
    if (c && !c.classList.contains('on') && window.entrarHomeView && ahora - (window.ultimoVolver || 0) > 5000) { window.ultimoVolver = ahora; window.entrarHomeView(); }
  }
  if (on) pintarNoche();
  noche.classList.toggle('on', on);
}
window.reportarLuz = function (luz) {
  luzActual = luz;
  const c = panel.config, ahora = Date.now();
  if (!c.automatico) { nocheAuto = false; return; }
  if (luz < c.umbral_noche) { claroDesde = 0; if (!oscuroDesde) oscuroDesde = ahora; if (ahora - oscuroDesde > c.segundos_para_noche * 1000) nocheAuto = true; }
  else if (luz > c.umbral_dia) { oscuroDesde = 0; if (!claroDesde) claroDesde = ahora; if (ahora - claroDesde > 5000) nocheAuto = false; }
  else { oscuroDesde = 0; claroDesde = 0; }
};
window.despertarPantalla = function (seg) { despiertoHasta = Date.now() + (seg || 60) * 1000; ultimaActividad = Date.now(); const c = document.getElementById('caras'); const enHome = c && c.classList.contains('on') && panel.ajustes && panel.ajustes.configurado; if (!enHome) { if (c) c.classList.remove('on'); const ini = document.getElementById('inicio'); if (ini) ini.classList.remove('on'); } decidirNoche(); };
noche.addEventListener('click', () => window.despertarPantalla(120));
async function traerPanel() {
  try { panel = await (await fetch('/pantalla/datos', { cache: 'no-store' })).json(); } catch (e) {}
  if ((panel.avisos || []).includes('abrir_ajustes') && window.abrirAjustes) window.abrirAjustes();
  if ((panel.avisos || []).includes('homeview')) window.entrarHomeView();
  if ((panel.avisos || []).includes('buzon') && window.entrarHomeView) { window.entrarHomeView(); irACara(5); pintarCaras(); const b = (panel.buzon || [])[0]; if (b) hablar('Recibi ' + b.titulo + ' desde tu iPhone.'); }
  if ((panel.avisos || []).includes('leer')) { const b = (panel.buzon || [])[0]; if (b) hablar(b.titulo + '. ' + (b.texto || 'Sin texto.')); }
  if (!window.yaArranque && panel.ajustes && panel.ajustes.configurado) { window.yaArranque = true; if (window.entrarHomeView) window.entrarHomeView(); }
  if (panel.ajustes && (!panel.ajustes.configurado || !panel.ajustes.tdah) && !localStorage.getItem('nexoAjustesDespues') && window.abrirAjustes) window.abrirAjustes();
  decidirNoche();
}
traerPanel(); setInterval(traerPanel, 20000); setInterval(decidirNoche, 1000);


// ---- Caras (como un "home view"): desliza izquierda/derecha entre Reloj, Calendario, Casa y Camara ----
const caras = document.getElementById('caras'), carril = document.getElementById('carril');
let caraActual = 0, ultimaActividad = Date.now(), estadosCasa = {};
const NOMBRES_CARAS = 6;
function irACara(n) {
  caraActual = Math.max(0, Math.min(NOMBRES_CARAS - 1, n));
  carril.style.transform = 'translateX(' + (-16.6667 * caraActual) + '%)';
  document.getElementById('puntos').innerHTML = Array.from({length: NOMBRES_CARAS}, (_, i) => i === caraActual ? '<b>&#9679;</b> ' : '&#9679; ').join('');
  const img = document.getElementById('camimg');
  if (caraActual === 4) { if (!img.getAttribute('src')) img.src = '/camara/stream'; } else img.removeAttribute('src');
  if (caraActual === 1) pasarFoto();
  document.getElementById('puntos').style.opacity = caraActual === 1 ? '.25' : '1';
}
function pintarCaras() {
  const f = new Date();
  document.getElementById('cr').textContent = f.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit', hour12: false });
  document.getElementById('cf').textContent = f.toLocaleDateString('es', { weekday: 'long', day: 'numeric', month: 'long' });
  const ev = panel.eventos || [], rc = panel.recordatorios || [];
  const cerca = Date.now() - (window.ultimoMovimiento || 0) < 20000;   // alguien se movio hace poco = cerca
  document.getElementById('cr').style.fontSize = cerca ? '22vh' : '34vh';
  document.getElementById('cp').style.display = cerca ? '' : 'none';
  document.getElementById('cp').innerHTML = ev.slice(0, 1).map(e => '<div>' + esc(e.hora) + ' · ' + esc(e.titulo) + '</div>').join('');
  document.getElementById('cc').innerHTML = ev.length ? ev.slice(0, 5).map(e => '<div>' + esc(e.hora) + ' · ' + esc(e.titulo) + '</div>').join('') : '<div style="opacity:.6">Nada pronto</div>';
  document.getElementById('ck').innerHTML = rc.length ? rc.slice(0, 4).map(r => '<div>• ' + esc(r) + '</div>').join('') : '<div style="opacity:.6">Sin recordatorios</div>';
  const bz = panel.buzon || [];
  document.getElementById('cbz').innerHTML = bz.length ? bz.slice(0, 3).map(b => '<div style="margin-bottom:2vh"><b style="color:#35e0c0">' + esc(b.titulo) + '</b> <small>(' + esc(b.tipo) + ' ' + esc(b.hora) + ')</small><div style="white-space:pre-wrap;font-size:2.6vh">' + esc((b.texto || b.url || '').slice(0, 500)) + '</div></div>').join('') : '<div style="opacity:.6">Nada enviado. En el iPhone abre /enviar</div>';
  document.getElementById('cz').innerHTML = Object.keys(estadosCasa).map(n => '<div class="ficha' + (estadosCasa[n] ? ' si' : '') + '" data-n="' + esc(n) + '">' + esc(n) + '</div>').join('');
}
async function traerCasa() { try { estadosCasa = await (await fetch('/casa/estado', { cache: 'no-store' })).json(); } catch (e) {} }
document.getElementById('cz').addEventListener('click', async ev => {
  const n = ev.target.dataset && ev.target.dataset.n; if (!n) return;
  ev.target.style.opacity = '.5';
  try { const r = await (await fetch('/casa/toggle', { method: 'POST', body: JSON.stringify({ nombre: n }) })).json(); if (r.ok) estadosCasa[n] = r.prendido; } catch (e) {}
  pintarCaras();
});
// Fotos (carpeta Nexo/fotos)
let listaFotos = [], idxFoto = 0, fotoActual = '';
function aplicarFondo() {
  fetch('/fondo/actual', { cache: 'no-store' }).then(r => {
    if (r.ok) { caras.style.backgroundImage = 'url(/fondo/actual?t=' + Date.now() + ')'; caras.classList.add('confondo'); }
    else { caras.style.backgroundImage = ''; caras.classList.remove('confondo'); }
  }).catch(() => {});
}
aplicarFondo(); setInterval(aplicarFondo, 120000);
document.getElementById('fondobtn').addEventListener('click', async () => {
  if (!fotoActual) return;
  const b = document.getElementById('fondobtn'); b.textContent = 'Listo ✓';
  try { await fetch('/fondo', { method: 'POST', body: JSON.stringify({ foto: fotoActual }) }); aplicarFondo(); } catch (e) {}
  setTimeout(() => { b.innerHTML = '&#128444; Poner de fondo'; }, 2000);
});
setInterval(() => { listaFotos = []; }, 600000);   // cada 5 min vuelve a mirar tu galeria
async function pasarFoto() {
  try { if (!listaFotos.length) listaFotos = await (await fetch('/fotos/lista', { cache: 'no-store' })).json(); } catch (e) {}
  const im = document.getElementById('foto'), v = document.getElementById('fotovacia');
  if (!listaFotos.length) { im.style.display = 'none'; v.style.display = ''; return; }
  im.style.display = ''; v.style.display = 'none';
  if (!idxFoto) idxFoto = parseInt(localStorage.getItem('nexoFoto') || '0', 10) || 0;
  const u = '/fotos/ver/' + encodeURIComponent(listaFotos[idxFoto % listaFotos.length]);
  idxFoto = (idxFoto + 1) % listaFotos.length; localStorage.setItem('nexoFoto', String(idxFoto));
  im.src = u; document.getElementById('fondo').src = u; fotoActual = listaFotos[(idxFoto + listaFotos.length - 1) % listaFotos.length];
}
setInterval(() => { if (caras.classList.contains('on') && caraActual === 1) pasarFoto(); }, 6000);
// Deslizar: izquierda/derecha cambia de cara; hacia arriba abre el inicio (apps)
const inicio = document.getElementById('inicio');
let toqueX = null, toqueY = null;
caras.addEventListener('touchstart', e => { toqueX = e.touches[0].clientX; toqueY = e.touches[0].clientY; ultimaActividad = Date.now(); }, { passive: true });
caras.addEventListener('touchend', e => {
  ultimaActividad = Date.now();
  if (toqueX === null) return;
  const dx = e.changedTouches[0].clientX - toqueX, dy = e.changedTouches[0].clientY - toqueY; toqueX = null;
  if (dy < -80 && Math.abs(dy) > Math.abs(dx)) { inicio.classList.add('on'); return; }
  if (Math.abs(dx) > 60) irACara(caraActual + (dx < 0 ? 1 : -1));
});
let inicioY = null;
inicio.addEventListener('touchstart', e => { inicioY = e.touches[0].clientY; ultimaActividad = Date.now(); }, { passive: true });
inicio.addEventListener('touchend', e => { if (inicioY !== null && e.changedTouches[0].clientY - inicioY > 80) inicio.classList.remove('on'); inicioY = null; });
document.getElementById('apps').addEventListener('click', e => {
  const a = e.target.closest('.app'); if (!a) return;
  const k = a.dataset.a; inicio.classList.remove('on');
  if (k === 'fot') irACara(1); else if (k === 'cal' || k === 'rec') irACara(2); else if (k === 'casa') irACara(3); else if (k === 'cam') irACara(4);
  else if (k === 'aj') { caras.classList.remove('on'); window.abrirAjustes(); }
  else {
    caras.classList.remove('on');
    const frases = { msg: 'Di: “Nexo, mándale un mensaje a Mamá que ya voy”.', ft: 'Di: “Nexo, llama a Mamá por FaceTime”.', hab: 'Te escucho. Di “Nexo” y tu orden.' };
    burbuja(frases[k] || '', 'nexo');
  }
});
window.entrarHomeView = function () {
  if (typeof ES_ECHO === 'undefined' || !ES_ECHO) return;
  const ini = document.getElementById('inicio'); if (ini) ini.classList.remove('on');
  irACara(0); caras.classList.add('on'); ultimaActividad = Date.now();
};
document.getElementById('hablar').addEventListener('click', () => { caras.classList.remove('on'); inicio.classList.remove('on'); ultimaActividad = Date.now(); });
['touchstart', 'click', 'keydown'].forEach(t => document.addEventListener(t, () => { ultimaActividad = Date.now(); }, true));
const ES_ECHO = /Android/i.test(navigator.userAgent) || /[?&]caras=1/.test(location.search);
if (ES_ECHO) {
  irACara(0); traerCasa(); setInterval(traerCasa, 10000);
  setInterval(() => {
    const quieta = Date.now() - ultimaActividad > 45000 && !hablando && !procesando && !noche.classList.contains('on');
    if (quieta && !caras.classList.contains('on')) { irACara(0); caras.classList.add('on'); }
    if (caras.classList.contains('on')) pintarCaras();
  }, 1000);
}


// ---- Ajustes: idioma, pais, acento/voz y palabra de activacion ----
const PAISES = { es: ['ES','MX','AR','CO','CL','PE','VE','EC','US','DO','PA','CR','GT','UY','BO','PY','HN','SV','NI','CU','PR'],
  en: ['US','GB','AU','CA','IN','IE','NZ','ZA'], pt: ['BR','PT'], fr: ['FR','CA','BE','CH'], it: ['IT','CH'], de: ['DE','AT','CH'] };
const NOMBRE_IDIOMA = { es: 'Español', en: 'English', pt: 'Português', fr: 'Français', it: 'Italiano', de: 'Deutsch' };
const A2 = { spa: 'es', eng: 'en', por: 'pt', fra: 'fr', fre: 'fr', ita: 'it', deu: 'de', ger: 'de' };
const R2 = { ESP: 'ES', MEX: 'MX', ARG: 'AR', COL: 'CO', CHL: 'CL', PER: 'PE', VEN: 'VE', ECU: 'EC', USA: 'US', GBR: 'GB', AUS: 'AU', CAN: 'CA', BRA: 'BR', PRT: 'PT', FRA: 'FR', ITA: 'IT', DEU: 'DE' };
function partesVoz(v) {
  const [i, r] = String(v.lang || '').replace('_', '-').split('-');
  return { idioma: (A2[i] || i || '').toLowerCase(), pais: (R2[r] || r || '').toUpperCase() };
}
const ajEl = id => document.getElementById(id);
function todasLasVoces() {
  const del = vocesDisponibles().map(v => ({ value: v.name, label: v.name + ' · ' + v.lang, lang: v.lang }));
  return vocesMac.map(v => ({ value: 'srv:' + v.name, label: v.name + ' · ' + v.lang, lang: v.lang })).concat(del);
}
function vocesDisponibles() { try { return window.speechSynthesis ? speechSynthesis.getVoices() : []; } catch (e) { return []; } }
function nombrePais(c) { try { return new Intl.DisplayNames(['es'], { type: 'region' }).of(c) || c; } catch (e) { return c; } }
function llenarPaises() {
  const i = ajEl('aj_idioma').value, sel = ajEl('aj_pais'), previo = sel.value || (panel.ajustes && panel.ajustes.pais) || '';
  const vozP = todasLasVoces().map(v => partesVoz(v)).filter(x => x.idioma === i && x.pais).map(x => x.pais);
  const lista = Array.from(new Set((PAISES[i] || []).concat(vozP)));
  sel.innerHTML = lista.map(c => '<option value="' + c + '">' + esc(nombrePais(c)) + ' (' + c + ')</option>').join('');
  if (lista.includes(previo)) sel.value = previo;
  llenarVoces();
}
function llenarVoces() {
  const i = ajEl('aj_idioma').value, pais = ajEl('aj_pais').value, sel = ajEl('aj_voz');
  const todas = todasLasVoces().filter(v => partesVoz(v).idioma === i);
  const delPais = todas.filter(v => partesVoz(v).pais === pais);
  const lista = delPais.length ? delPais : todas;
  sel.innerHTML = '<option value="">Voz automática</option>' + lista.map(v => '<option value="' + esc(v.value) + '">' + esc(v.label) + '</option>').join('');
  const guardada = panel.ajustes && panel.ajustes.voz; if (guardada && lista.some(v => v.value === guardada)) sel.value = guardada;
  ajEl('ajnota').textContent = !todas.length ? 'Este aparato no tiene voces instaladas en ese idioma; Nexo usará la voz por defecto. Con RHVoice u otro motor puedes agregar más.'
    : (delPais.length ? 'Acentos disponibles para ese país: ' + delPais.length + '.' : 'No hay voz de ese país en este aparato; se muestran las del idioma (' + todas.length + ').');
}
window.abrirAjustes = function () {
  const a = panel.ajustes || { idioma: 'es', pais: '', voz: '', palabra: 'nexo' };
  ajEl('aj_idioma').innerHTML = Object.keys(NOMBRE_IDIOMA).map(k => '<option value="' + k + '">' + NOMBRE_IDIOMA[k] + '</option>').join('');
  ajEl('aj_idioma').value = a.idioma || 'es'; ajEl('aj_palabra').value = a.palabra || 'nexo'; fetch('/casa/estado').then(r => r.json()).then(es => {
    const mias = a.cuarto || [];
    ajEl('aj_cuarto').innerHTML = Object.keys(es).map(n => '<label style="display:flex;align-items:center;gap:.8vw;margin:0"><input type="checkbox" style="width:auto;margin:0" value="' + esc(n) + '"' + (mias.includes(n) ? ' checked' : '') + '> ' + esc(n) + '</label>').join('') || '<span style="opacity:.6">No hay aparatos conectados.</span>';
  }).catch(() => {});
  ajEl('aj_tdah').selectedIndex = Math.max(0, ['', 'si', 'no', 'nd'].indexOf(a.tdah || ''));
  ajEl('aj_pais').innerHTML = ''; llenarPaises();
  ajEl('ajustes').classList.add('on');
};
ajEl('aj_idioma').addEventListener('change', () => { ajEl('aj_pais').value = ''; llenarPaises(); });
ajEl('aj_pais').addEventListener('change', llenarVoces);
if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => { if (ajEl('ajustes').classList.contains('on')) llenarPaises(); };
ajEl('aj_probar').addEventListener('click', () => {
  const prueba = Object.assign({}, panel.ajustes || {}, { idioma: ajEl('aj_idioma').value, pais: ajEl('aj_pais').value, voz: ajEl('aj_voz').value, configurado: true });
  const sv = panel.ajustes; panel.ajustes = prueba;
  hablar('Hola, soy ' + (ajEl('aj_palabra').value || 'Nexo') + '. Así suena mi voz.');
  panel.ajustes = sv;
});
ajEl('aj_guardar').addEventListener('click', async () => {
  const cuerpo = { idioma: ajEl('aj_idioma').value, pais: ajEl('aj_pais').value, voz: ajEl('aj_voz').value, palabra: ajEl('aj_palabra').value, tdah: ajEl('aj_tdah').value, cuarto: Array.from(document.querySelectorAll('#aj_cuarto input:checked')).map(x => x.value) };
  try { await fetch('/ajustes', { method: 'POST', body: JSON.stringify(cuerpo) }); } catch (e) {}
  ajEl('ajustes').classList.remove('on'); await traerPanel();
  burbuja('Listo. Me activas diciendo “' + (panel.ajustes.palabra || 'nexo') + '”.', 'nexo');
  window.entrarHomeView();
});
ajEl('aj_cerrar').addEventListener('click', () => { localStorage.setItem('nexoAjustesDespues', '1'); ajEl('ajustes').classList.remove('on'); });
ajEl('ajbtn').addEventListener('click', () => window.abrirAjustes());

// Camara de seguridad: el Echo manda una foto por segundo al iMac (solo dentro de tu WiFi).
if (/Android/i.test(navigator.userAgent) && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
  (async function camaraDeSeguridad() {
    try {
      const flujoV = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
      const vid = document.createElement('video');
      vid.muted = true; vid.playsInline = true; vid.srcObject = flujoV;
      await vid.play();
      const lienzo = document.createElement('canvas');
      const mini = document.createElement('canvas'); mini.width = 64; mini.height = 48;
      const mctx = mini.getContext('2d', { willReadFrequently: true });
      let anterior = null, calentando = 5;
      function hayMovimiento() {
        mctx.drawImage(vid, 0, 0, 64, 48);
        const d = mctx.getImageData(0, 0, 64, 48).data, g = new Uint8Array(64 * 48);
        for (let i = 0; i < g.length; i++) g[i] = (d[i*4] + d[i*4+1] + d[i*4+2]) / 3;
        let sumaLuz = 0; for (let i = 0; i < g.length; i++) sumaLuz += g[i];
        window.reportarLuz(sumaLuz / g.length); window.luzMedida = Math.round(sumaLuz / g.length);
        let mov = false;
        if (anterior) {
          let cambiados = 0, suma = 0;
          for (let i = 0; i < g.length; i++) { const x = Math.abs(g[i] - anterior[i]); suma += x; if (x > 25) cambiados++; }
          const media = suma / g.length;
          // si toda la imagen cambia igual (luz que se prende o apaga) no cuenta como persona
          mov = cambiados / g.length > 0.04 && media < 60;
        }
        if (mov) window.ultimoMovimiento = Date.now();
        anterior = g;
        if (calentando > 0) { calentando--; return false; }
        return mov;
      }
      // Video casi en vivo: ~10 fotos por segundo, una detras de otra (sin acumular retraso).
      let ultimoMov = 0, movPendiente = false;
      while (true) {
        const t0 = performance.now();
        if (vid.videoWidth) {
          if (t0 - ultimoMov >= 1000) { ultimoMov = t0; if (hayMovimiento()) movPendiente = true; }
          lienzo.width = 480; lienzo.height = 360;
          lienzo.getContext('2d').drawImage(vid, 0, 0, 480, 360);
          const b = await new Promise(ok => lienzo.toBlob(ok, 'image/jpeg', 0.45));
          if (b) {
            try { await fetch('/camara/frame', { method: 'POST', headers: {'content-type': 'image/jpeg', 'x-movimiento': movPendiente ? '1' : '0', 'x-luz': String(window.luzMedida || 0)}, body: b }); movPendiente = false; } catch (e) {}
          }
        }
        const falta = 30 - (performance.now() - t0);
        await new Promise(ok => setTimeout(ok, Math.max(5, falta)));
      }
    } catch (e) { burbuja('La camara del Echo no se pudo abrir: ' + (e.name || e), 'nexo'); }
  })();
}

burbuja('Hola. Soy Nexo. Toca el micrófono y di “Nexo” para activarme, o escríbeme.', 'nexo');

// Instalar Nexo: menú automático donde existe y pasos de Safari en iPhone/iPad.
const btnInstalar = document.getElementById('instalar');
let instalacionPendiente = null;
const yaInstalada = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
if (yaInstalada) btnInstalar.hidden = true;
window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault();
  instalacionPendiente = e;
  btnInstalar.hidden = false;
});
window.addEventListener('appinstalled', () => { btnInstalar.hidden = true; instalacionPendiente = null; });
btnInstalar.addEventListener('click', async () => {
  if (instalacionPendiente) {
    instalacionPendiente.prompt();
    await instalacionPendiente.userChoice;
    instalacionPendiente = null;
    return;
  }
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  alert(ios
    ? 'En Safari, toca Compartir y elige “Añadir a pantalla de inicio”.'
    : 'Abre el menú del navegador y elige “Instalar Nexo” o “Añadir a pantalla de inicio”.');
});

// Registrar el "service worker" para que Nexo sea instalable como app
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(function(){});
}
</script>
</body>
</html>"""


# ---- App instalable (PWA) ----
MANIFEST = json.dumps({
    "name": "Nexo",
    "short_name": "Nexo",
    "description": "Tu asistente Nexo.",
    "lang": "es",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "any",
    "background_color": "#05060a",
    "theme_color": "#05060a",
    "icons": [
        {"src": "/icono-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}, ensure_ascii=False)

# El service worker guarda la "cascara" (para que la app abra aunque el iMac
# tarde un segundo), pero el cerebro (/preguntar) SIEMPRE va en vivo.
SW_JS = """
const CACHE = 'nexo-v36';
const SHELL = ['/', '/icono-192.png', '/icono-512.png'];
self.addEventListener('install', function(e){
  e.waitUntil(caches.open(CACHE).then(function(c){return c.addAll(SHELL);}).then(function(){return self.skipWaiting();}));
});
self.addEventListener('activate', function(e){
  e.waitUntil(caches.keys().then(function(keys){return Promise.all(keys.filter(function(k){return k.indexOf('nexo-')===0 && k!==CACHE;}).map(function(k){return caches.delete(k);}));}).then(function(){return self.clients.claim();}));
});
self.addEventListener('fetch', function(e){
  var url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.pathname === '/preguntar') return;
  e.respondWith(
    fetch(e.request).then(function(r){
      var copy = r.clone();
      caches.open(CACHE).then(function(c){ c.put(e.request, copy); }).catch(function(){});
      return r;
    }).catch(function(){ return caches.match(e.request).then(function(m){ return m || caches.match('/'); }); })
  );
});
"""


import threading
ULTIMO_FRAME = {"datos": None, "hora": 0.0, "n": 0}
COND_FRAME = threading.Condition()
OTRAS_CAMARAS = {}   # otras camaras de la casa (un iPhone viejo, otra tablet...): nombre -> mismo formato que ULTIMO_FRAME


def _cam(nombre):
    """La camara 'echo' es ULTIMO_FRAME; las demas se crean al llegar su primera foto."""
    if not nombre or nombre == "echo":
        return ULTIMO_FRAME
    return OTRAS_CAMARAS.get(nombre)


def _nombre_cam(ruta_completa):
    import re, urllib.parse
    q = urllib.parse.parse_qs(urllib.parse.urlparse(ruta_completa).query)
    n = (q.get("cam", ["echo"])[0] or "echo").lower()
    return n if re.fullmatch(r"[a-z0-9-]{1,20}", n) else "echo"
CAPTURAS = os.path.join(AQUI, "capturas")
ULTIMA_ALERTA = {"hora": 0.0}


def guardar_alerta(datos):
    """Movimiento: guarda la foto (maximo 200), avisa en el iMac y deja constancia."""
    import time
    ahora = time.time()
    if ahora - ULTIMA_ALERTA["hora"] < 60:
        return
    ULTIMA_ALERTA["hora"] = ahora
    os.makedirs(CAPTURAS, exist_ok=True)
    nombre = time.strftime("%Y%m%d-%H%M%S") + ".jpg"
    with open(os.path.join(CAPTURAS, nombre), "wb") as f:
        f.write(datos)
    viejas = sorted(os.listdir(CAPTURAS))
    for v in viejas[:-200]:
        try:
            os.remove(os.path.join(CAPTURAS, v))
        except OSError:
            pass
    try:
        subprocess.Popen(["osascript", "-e",
                          'display notification "Nexo vio movimiento en la camara del Echo" '
                          'with title "Nexo" sound name "Glass"'])
    except Exception:
        pass


VISOR = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Camaras de Nexo</title>
<style>body{margin:0;background:#05080c;color:#cfe;font-family:-apple-system,sans-serif;text-align:center}
.c{display:inline-block;margin:8px;vertical-align:top}.c img{max-width:92vw;max-height:70vh;border-radius:12px;display:block}
.c b{display:block;padding:4px;color:#5ef}#e{padding:10px;opacity:.8}a{color:#5ef}</style></head>
<body><div id="e">Cargando...</div><div id="g"></div><div><a href="/">&larr; Volver a Nexo</a> &middot; <a href="/camara/emisor">Usar este aparato como camara</a></div>
<h3 style="margin:14px 0 4px">Movimientos detectados</h3><div id="m" style="padding:6px"></div>
<script>
const g=document.getElementById('g'),e=document.getElementById('e');let activas={};
async function ver(){try{const l=await (await fetch('/camara/lista',{cache:'no-store'})).json();
const vivas=l.filter(c=>c.edad<8);e.textContent=vivas.length?'En vivo ('+vivas.length+(vivas.length>1?' camaras)':' camara)'):'Sin senal de ninguna camara';
for(const c of vivas){if(!activas[c.id]){const d=document.createElement('div');d.className='c';d.innerHTML='<b>'+c.nombre+'</b><img src="/camara/stream?cam='+c.id+'">';g.appendChild(d);activas[c.id]=d;}}
for(const id in activas){if(!vivas.find(c=>c.id===id)){activas[id].remove();delete activas[id];}}}catch(x){e.textContent='Sin conexion con Nexo';}}
ver();setInterval(ver,2000);
async function movs(){try{const l=await (await fetch('/camara/capturas',{cache:'no-store'})).json();
document.getElementById('m').innerHTML=l.length?l.map(n=>'<a href="/camara/captura/'+n+'" target="_blank" style="display:inline-block;margin:4px"><img src="/camara/captura/'+n+'" style="width:150px;margin:0;border-radius:8px"><br>'+n.slice(9,11)+':'+n.slice(11,13)+' '+n.slice(6,8)+'/'+n.slice(4,6)+'</a>').join(''):'Nada todavia.';}catch(x){}}
movs();setInterval(movs,10000);
</script></body></html>"""

EMISOR = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Camara para Nexo</title>
<style>body{margin:0;background:#05080c;color:#cfe;font-family:-apple-system,sans-serif;text-align:center;padding:16px}
button,input{font-size:20px;padding:12px 18px;border-radius:12px;border:0;margin:8px}button{background:#35e0c0;color:#03120f}
video{max-width:90vw;max-height:50vh;border-radius:12px;margin-top:10px}a{color:#5ef}small{opacity:.7}</style></head>
<body><h2>Usar este aparato como camara</h2>
<div>Nombre: <input id="n" value="iphone-viejo" maxlength="20"></div>
<button id="b">Empezar</button><div id="m"><small>Este aparato debe estar en tu WiFi. Si dice que no hay camara, instala el certificado de Nexo:
<a href="/nexo-ca.crt">descargar</a> y luego confiar en el (Ajustes &gt; General &gt; Informacion &gt; Confianza de certificados).</small></div>
<video id="v" muted playsinline></video>
<script>
const m=document.getElementById('m');
document.getElementById('b').onclick=async()=>{
 const n=(document.getElementById('n').value||'camara').toLowerCase().replace(/[^a-z0-9-]/g,'-').slice(0,20);
 if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia)){m.textContent='Este aparato necesita abrir esta pagina con https:// (puerto 5152) y el certificado de Nexo instalado.';return;}
 try{const f=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment',width:640,height:480}});
 const v=document.getElementById('v');v.srcObject=f;await v.play();m.textContent='Transmitiendo como "'+n+'". Deja esta pantalla abierta.';
 const c=document.createElement('canvas');
 while(true){const t0=performance.now();c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0);
 const b=await new Promise(o=>c.toBlob(o,'image/jpeg',0.5));try{await fetch('/camara/frame?cam='+n,{method:'POST',headers:{'content-type':'image/jpeg'},body:b});}catch(e){}
 await new Promise(o=>setTimeout(o,Math.max(5,100-(performance.now()-t0))));}
 }catch(e){m.textContent='No pude abrir la camara: '+(e.name||e);}};
</script></body></html>"""


ALUCINACIONES = {"gracias", "adios", "chao", "hasta luego", "hasta la proxima", "subtitulos", "suscribete",
                 "amen", "ok", "mmm", "eh", "ah", "oh", "hola", "dicho", "op", "bien", "si", "no"}


def limpiar_texto_oido(crudo):
    """Whisper inventa frases con ruido o musica ([Musica], Gracias, Adios...). Se descartan."""
    import re, unicodedata
    t = re.sub(r"[\[\(][^\]\)]*[\]\)]", " ", crudo)          # [Musica], (Cantando)
    t = " ".join(t.split())
    base = unicodedata.normalize("NFD", t.lower())
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = re.sub(r"[^a-z0-9 ]", " ", base)
    palabras = base.split()
    if not palabras or all(w in ALUCINACIONES for w in palabras):
        return ""
    if len(set(palabras)) == 1 and len(palabras) >= 3:           # "op op op op"
        return ""
    return t


GALERIA = os.path.expanduser("~/Pictures/Photos Library.photoslibrary/resources/derivatives")
_gal_cache = {"hora": 0.0, "lista": []}


def _original_a_jpeg(rel):
    """Foto original (HEIC, etc.) -> JPEG de 1280 px con 'sips' de macOS; se guarda en cache local."""
    import hashlib
    cache = os.path.join(AQUI, ".cache-fotos")
    os.makedirs(cache, exist_ok=True)
    salida = os.path.join(cache, hashlib.sha1(rel.encode()).hexdigest() + ".jpg")
    if not os.path.exists(salida):
        origen = os.path.expanduser("~/Pictures/Photos Library.photoslibrary/originals/" + rel)
        subprocess.run(["sips", "-Z", "1280", "-s", "format", "jpeg", origen, "--out", salida],
                       capture_output=True, timeout=60)
    return salida


def _ruta_foto(nom):
    if nom.startswith("o/"):
        return _original_a_jpeg(nom[2:])
    if nom.startswith("g/"):
        return os.path.join(GALERIA, nom[2:])
    return os.path.join(AQUI, "fotos", nom)


RUTA_FONDO = os.path.join(AQUI, "fondo.txt")


def _fondo_actual():
    try:
        with open(RUTA_FONDO, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _fotos_galeria():
    """TODA tu galeria de Fotos (de la mas vieja a la mas nueva, sin borradas ni ocultas).
    Usa las copias medianas que Fotos ya tiene; no se copian ni salen del iMac."""
    import time, sqlite3, shutil as _sh
    if time.time() - _gal_cache["hora"] < 300 and _gal_cache["lista"] is not None:
        return _gal_cache["lista"]
    lista = []
    if pantalla.leer_config().get("fotos_galeria", True) is not False:
        tmp = tempfile.mkdtemp(prefix="nexo-db-")
        try:
            base = os.path.expanduser("~/Pictures/Photos Library.photoslibrary/database/Photos.sqlite")
            for suf in ("", "-wal", "-shm"):
                if os.path.exists(base + suf):
                    _sh.copy(base + suf, os.path.join(tmp, "Photos.sqlite" + suf))
            con = sqlite3.connect(os.path.join(tmp, "Photos.sqlite"))
            raiz = os.path.expanduser("~/Pictures/Photos Library.photoslibrary")
            for u, dr, fn in con.execute("select ZUUID, ZDIRECTORY, ZFILENAME from ZASSET where ZKIND=0 and ZTRASHEDSTATE=0 "
                                         "and ZHIDDEN=0 and ZUUID is not null order by ZDATECREATED asc"):
                rel = "%s/%s_1_105_c.jpeg" % (u[0].upper(), u)
                if os.path.exists(os.path.join(GALERIA, rel)):
                    lista.append("g/" + rel)
                elif dr and fn and os.path.exists(os.path.join(raiz, "originals", dr, fn)):
                    lista.append("o/%s/%s" % (dr, fn))
            con.close()
        except Exception:
            lista = []
        finally:
            _sh.rmtree(tmp, ignore_errors=True)
    _gal_cache.update(hora=time.time(), lista=lista)
    return lista


def _lista_fotos():
    d = os.path.join(AQUI, "fotos")
    try:
        propias = sorted(n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png")) and not n.startswith("."))
    except OSError:
        propias = []
    return propias + _fotos_galeria()


ADB = leer_valor("ADB_RUTA") or shutil.which("adb") or ""


def _brillo_automatico():
    """Como el brillo adaptable de HomeView: el iMac ajusta el brillo del Echo (por cable USB) segun la luz del cuarto."""
    import time
    if not ADB or not os.path.isfile(ADB):
        return
    ultimo = -1
    while True:
        time.sleep(6)
        try:
            luz = ULTIMO_FRAME.get("luz")
            if luz is None or time.time() - ULTIMO_FRAME["hora"] > 20:
                continue
            nivel = 3 if luz < 15 else 20 if luz < 35 else 70 if luz < 60 else 140 if luz < 100 else 230
            if nivel != ultimo:
                subprocess.run([ADB, "shell", "settings", "put", "system", "screen_brightness_mode", "0"], timeout=10, capture_output=True)
                subprocess.run([ADB, "shell", "settings", "put", "system", "screen_brightness", str(nivel)], timeout=10, capture_output=True)
                ultimo = nivel
        except Exception:
            pass


CASA_CACHE = {"hora": 0.0, "estados": {}, "trabajando": False}


def _estados_casa():
    """Lee (en segundo plano, cada 8 s como mucho) si cada aparato esta prendido."""
    import time, threading
    if casa is None:
        return {}
    if time.time() - CASA_CACHE["hora"] > 8 and not CASA_CACHE["trabajando"]:
        CASA_CACHE["trabajando"] = True

        def trabajo():
            from concurrent.futures import ThreadPoolExecutor

            def uno(n):
                try:
                    i = casa.estado(n)
                    return n, (bool(i.get("relay_state", i.get("light_state", {}).get("on_off", 0))) if i else None)
                except Exception:
                    return n, None
            try:
                with ThreadPoolExecutor(8) as ex:
                    CASA_CACHE["estados"] = dict(ex.map(uno, list(casa.DISPOSITIVOS)))
            finally:
                CASA_CACHE["hora"] = time.time()
                CASA_CACHE["trabajando"] = False
        threading.Thread(target=trabajo, daemon=True).start()
    return CASA_CACHE["estados"]


_voces_cache = {"lista": None}


def _voces_mac():
    """Voces reales del Mac (con su pais/acento): sirven para hablarle al Echo, que no trae voz propia en el navegador."""
    if _voces_cache["lista"] is None:
        import re
        lista = []
        try:
            out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=20).stdout
            for ln in out.splitlines():
                m = re.match(r"^(.+?)\s{2,}([a-z]{2,3}_[A-Za-z0-9]{2,4})\s+#", ln)
                if m:
                    lista.append({"name": m.group(1).strip(), "lang": m.group(2).replace("_", "-")})
        except Exception:
            pass
        _voces_cache["lista"] = lista
    return _voces_cache["lista"]


def _voz_a_wav(texto, voz):
    """Texto -> audio WAV con 'say' de macOS. Devuelve bytes o None."""
    nombres = {v["name"] for v in _voces_mac()}
    tmpd = tempfile.mkdtemp(prefix="nexo-voz-")
    try:
        aiff, wav = os.path.join(tmpd, "v.aiff"), os.path.join(tmpd, "v.wav")
        cmd = ["say", "-o", aiff]
        if voz in nombres:
            cmd += ["-v", voz]
        subprocess.run(cmd + ["--", texto[:500]], timeout=40, check=True, capture_output=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@22050", "-c", "1", aiff, wav], timeout=40, check=True, capture_output=True)
        with open(wav, "rb") as f:
            return f.read()
    except Exception:
        return None
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def _adb_out(*args, t=10):
    if not ADB or not os.path.isfile(ADB):
        return None
    try:
        r = subprocess.run([ADB] + list(args), timeout=t, capture_output=True, text=True)
        return r.stdout
    except Exception:
        return None


def _estado_echo():
    o = _adb_out("shell", "dumpsys", "window")
    if not o:
        return {"conectado": False, "app": ""}
    m = re.search(r"mCurrentFocus=Window\{[^ ]+ u0 ([^/ }]+)", o)
    app = m.group(1) if m else ""
    return {"conectado": True, "app": app, "nexo": app == "uk.nktnet.webviewkiosk"}


def _boton_kiosco(nombre):
    """Abre el panel de Webview Kiosk (dejar apretado Atras) y toca el boton "Lock" o "Unlock"."""
    _adb_out("shell", "input", "keyevent", "--longpress", "KEYCODE_BACK")
    time.sleep(2)
    _adb_out("shell", "input", "swipe", "480", "380", "480", "100", "300")
    time.sleep(1)
    _adb_out("shell", "uiautomator", "dump", "/sdcard/u.xml", t=20)
    x = _adb_out("shell", "cat", "/sdcard/u.xml") or ""
    m = re.search(r'text="%s"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % nombre, x)
    if m:
        a, b, c, d = map(int, m.groups())
        _adb_out("shell", "input", "tap", str((a + c) // 2), str((b + d) // 2))
        time.sleep(2)


def _kiosco_bloqueado():
    return "LockTaskModeState=LOCKED" in (_adb_out("shell", "dumpsys", "activity", "activities") or "")


def _desbloquear_kiosco():
    if _kiosco_bloqueado():
        _boton_kiosco("Unlock")


def _control_echo(accion):
    """Botones de la app del celular: solo cosas seguras del Echo."""
    if accion == "recargar" or accion == "abrir_nexo":
        _adb_out("shell", "monkey", "-p", "uk.nktnet.webviewkiosk", "-c", "android.intent.category.LAUNCHER", "1")
        time.sleep(3)
        if not _kiosco_bloqueado():
            _boton_kiosco("Lock")
        return "Abrí Nexo en el Echo."
    if accion == "bluetooth":
        if not _estado_echo()["conectado"]:
            raise ValueError("No veo el Echo: conecta su cable al Mac.")
        _adb_out("shell", "svc", "bluetooth", "enable")
        _desbloquear_kiosco()
        _adb_out("shell", "am", "start", "-a", "android.settings.BLUETOOTH_SETTINGS")
        time.sleep(3)
        if not _estado_echo().get("app", "").startswith("com.android.settings"):
            return "No pude abrir Bluetooth en el Echo."
        return "Abrí Bluetooth en el Echo. Toca el aparato que quieres conectar. Al terminar, usa Abrir Nexo."
    if accion == "homeview":
        pantalla.AVISOS.append("homeview"); return "Home view en el Echo."
    if accion == "ajustes":
        pantalla.AVISOS.append("abrir_ajustes"); return "Ajustes abiertos en el Echo."
    if accion in ("brillo_mas", "brillo_menos"):
        o = _adb_out("shell", "settings", "get", "system", "screen_brightness") or "128"
        try: n = int(o.strip())
        except Exception: n = 128
        n = max(10, min(255, n + (40 if accion == "brillo_mas" else -40)))
        _adb_out("shell", "settings", "put", "system", "screen_brightness_mode", "0")
        _adb_out("shell", "settings", "put", "system", "screen_brightness", str(n))
        return "Brillo %d%%." % round(n * 100 / 255)
    if accion in ("vol_mas", "vol_menos"):
        _adb_out("shell", "input", "keyevent", "KEYCODE_VOLUME_UP" if accion == "vol_mas" else "KEYCODE_VOLUME_DOWN")
        return "Volumen del Echo cambiado."
    raise ValueError("acción desconocida")


PAGINA_CONTROL = '''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Control de Nexo</title><style>body{font-family:-apple-system,sans-serif;background:#05080c;color:#cfeee8;margin:0;padding:18px}
h1{color:#35e0c0;font-weight:300;font-size:26px;margin:0 0 6px}#est{font-size:16px;margin-bottom:14px;color:#8fb}
input{width:100%;box-sizing:border-box;font-size:19px;padding:13px;background:#0b1a18;color:#cfeee8;border:1px solid #1d4a43;border-radius:12px}
button{font-size:18px;padding:14px 8px;border:0;border-radius:14px;background:#35e0c0;color:#03120f}
.g{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:14px}.g button.o{background:#12332e;color:#cfeee8}
#r{margin-top:14px;font-size:18px;line-height:1.4;white-space:pre-wrap;color:#cfeee8}</style></head><body>
<h1>Control de Nexo</h1><div id="est">Mirando el Echo…</div>
<input id="t" placeholder="Dile algo a Nexo…" enterkeyhint="send">
<div class="g"><button onclick="decir()" style="grid-column:1/3">Mandar</button>
<button class="o" onclick="ec('homeview')">Home view</button><button class="o" onclick="ec('ajustes')">Ajustes</button>
<button class="o" onclick="ec('brillo_menos')">Brillo −</button><button class="o" onclick="ec('brillo_mas')">Brillo +</button>
<button class="o" onclick="ec('vol_menos')">Volumen −</button><button class="o" onclick="ec('vol_mas')">Volumen +</button>
<button class="o" onclick="ec('bluetooth')" style="grid-column:1/3">Bluetooth del Echo</button>
<button class="o" onclick="ec('recargar')" style="grid-column:1/3">Abrir Nexo en el Echo</button>
<button class="o" onclick="rap('pausa la música')">Pausa música</button><button class="o" onclick="rap('qué hora es')">Qué hora es</button></div>
<div id="r"></div><script>
const r=document.getElementById('r');
async function post(u,o){const x=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(o)});return x.json();}
async function decir(){const t=document.getElementById('t').value.trim();if(!t)return;r.textContent='Pensando…';
 try{const j=await post('/preguntar',{texto:t});r.textContent=j.respuesta||j.error||'';document.getElementById('t').value='';}catch(e){r.textContent='No pude hablar con Nexo.';}}
function rap(t){document.getElementById('t').value=t;decir();}
async function ec(a){r.textContent='…';try{const j=await post('/control/echo',{accion:a});r.textContent=j.info||'';est();}catch(e){r.textContent='No pude.';}}
async function est(){try{const j=await (await fetch('/control/estado')).json();
 document.getElementById('est').textContent=!j.conectado?'Echo: sin conexión (adb)':(j.nexo?'Echo: Nexo activo ✅':'Echo: en Android, toca “Abrir Nexo”');}catch(e){}}
document.getElementById('t').addEventListener('keydown',e=>{if(e.key==='Enter')decir();});
est();setInterval(est,15000);
</script></body></html>'''

PAGINA_ENVIAR = '''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Enviar al Echo</title><style>body{font-family:-apple-system,sans-serif;background:#05080c;color:#cfeee8;margin:0;padding:18px}
h1{color:#35e0c0;font-weight:300;font-size:26px}label{display:block;margin-top:14px;font-size:17px}
input,textarea,select{width:100%;box-sizing:border-box;font-size:18px;padding:12px;margin-top:6px;background:#0b1a18;color:#cfeee8;border:1px solid #1d4a43;border-radius:12px}
textarea{height:200px}button{margin-top:18px;width:100%;font-size:20px;padding:14px;border:0;border-radius:14px;background:#35e0c0;color:#03120f}
#ok{margin-top:14px;font-size:18px;color:#35e0c0}</style></head><body>
<h1>Enviar al Echo</h1>
<label>Qu\u00e9 env\u00edas<select id="t"><option value="receta">Receta</option><option value="musica">M\u00fasica (enlace)</option><option value="nota">Nota</option></select></label>
<label>T\u00edtulo<input id="ti" placeholder="Arroz con pollo"></label>
<label>Enlace (opcional)<input id="u" type="url" placeholder="https://..."></label>
<label>Texto (pega la receta aqu\u00ed)<textarea id="x"></textarea></label>
<button id="b">Enviar al Echo</button><div id="ok"></div>
<script>
const q=new URLSearchParams(location.search);
if(q.get('url'))u.value=q.get('url');if(q.get('titulo'))ti.value=q.get('titulo');if(q.get('texto'))x.value=q.get('texto');
if(/music\\.apple|spotify/.test(u.value))t.value='musica';
b.onclick=async()=>{ok.textContent='Enviando...';
 try{const r=await fetch('/enviar',{method:'POST',body:JSON.stringify({tipo:t.value,titulo:ti.value,url:u.value,texto:x.value})});
 const j=await r.json();ok.textContent=j.ok?'Listo, ya est\u00e1 en el Echo.'+(j.mac?' La m\u00fasica suena en el Mac.':''):'No se pudo enviar.';
 if(j.ok){ti.value=u.value=x.value='';}}catch(e){ok.textContent='No pude conectar con Nexo.';}};
</script></body></html>'''


import threading as _th
_whisper_sem = _th.Semaphore(1)
_cola_lock = _th.Lock()
_cola = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo, tipo="application/json"):
        self.send_response(codigo)
        texto = tipo.startswith("text/") or tipo in (
            "application/json", "application/manifest+json", "application/javascript")
        ct = tipo + "; charset=utf-8" if texto else tipo
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _enviar_icono(self):
        """Sirve un PNG icono-<numero>.png de esta carpeta (nombre validado)."""
        nombre = os.path.basename(self.path.lstrip("/"))
        ok = (nombre.startswith("icono-") and nombre.endswith(".png")
              and nombre[6:-4].isdigit())
        ruta = os.path.join(AQUI, nombre)
        if ok and os.path.isfile(ruta):
            with open(ruta, "rb") as f:
                datos = f.read()
            self._enviar(200, datos, "image/png")
        else:
            self._enviar(404, b"no encontrado", "text/plain")

    def do_GET(self):
        ruta = self.path.split("?", 1)[0]
        # Android (el Echo) necesita HTTPS para usar micro y camara: lo mandamos al puerto seguro.
        if (ruta in ("/", "/index.html") and self.server.server_address[1] == PUERTO
                and "Android" in (self.headers.get("User-Agent") or "")
                and os.path.isfile(os.path.join(AQUI, "nexo-cert.pem"))):
            anfitrion = (self.headers.get("Host") or "").split(":")[0]
            self.send_response(302)
            self.send_header("Location", "https://nexo.casa:%d/" % PUERTO_HTTPS)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if ruta in ("/", "/index.html"):
            self._enviar(200, PAGINA.encode("utf-8"), "text/html")
        elif ruta == "/fotos/lista":
            self._enviar(200, json.dumps(_lista_fotos()).encode("utf-8"))
        elif ruta.startswith("/fotos/ver/"):
            import urllib.parse
            nom = urllib.parse.unquote(ruta[len("/fotos/ver/"):])
            if nom in set(_lista_fotos()):
                ruta_f = _ruta_foto(nom)
                with open(ruta_f, "rb") as fh:
                    self._enviar(200, fh.read(), "image/png" if nom.lower().endswith(".png") else "image/jpeg")
            else:
                self._enviar(404, b"no", "text/plain")
        elif ruta == "/control":
            self._enviar(200, PAGINA_CONTROL.encode("utf-8"), "text/html; charset=utf-8")
        elif ruta == "/control/estado":
            self._enviar(200, json.dumps(_estado_echo()).encode("utf-8"))
        elif ruta == "/tareas":
            self._enviar(200, json.dumps({"tareas": TAREAS[::-1]}).encode("utf-8"))
        elif ruta == "/enviar":
            self._enviar(200, PAGINA_ENVIAR.encode("utf-8"), "text/html; charset=utf-8")
        elif ruta == "/aplauso-pico":
            _tlog("pico de sonido " + self.path.split("?", 1)[-1])
            self._enviar(200, b"ok", "text/plain")
        elif ruta == "/voces":
            self._enviar(200, json.dumps(_voces_mac()).encode("utf-8"))
        elif ruta == "/voz":
            import urllib.parse
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            audio = _voz_a_wav((q.get("t", [""])[0] or "").strip(), (q.get("v", [""])[0] or "").strip())
            if audio:
                self._enviar(200, audio, "audio/wav")
            else:
                self._enviar(404, b"sin voz", "text/plain")
        elif ruta == "/fondo/actual":
            nom = _fondo_actual()
            if nom and nom in set(_lista_fotos()):
                with open(_ruta_foto(nom), "rb") as fh:
                    self._enviar(200, fh.read(), "image/png" if nom.lower().endswith(".png") else "image/jpeg")
            else:
                self._enviar(404, b"sin fondo", "text/plain")
        elif ruta == "/casa/estado":
            self._enviar(200, json.dumps(_estados_casa()).encode("utf-8"))
        elif ruta == "/pantalla/datos":
            self._enviar(200, json.dumps(pantalla.datos()).encode("utf-8"))
        elif ruta == "/camara/ver":
            self._enviar(200, VISOR.encode("utf-8"), "text/html")
        elif ruta == "/camara/capturas":
            nombres = sorted(os.listdir(CAPTURAS), reverse=True)[:30] if os.path.isdir(CAPTURAS) else []
            self._enviar(200, json.dumps(nombres).encode("utf-8"))
        elif ruta.startswith("/camara/captura/"):
            nom = ruta.rsplit("/", 1)[1]
            ok = len(nom) == 19 and nom.endswith(".jpg") and nom[:8].isdigit() and nom[9:15].isdigit() and nom[8] == "-"
            f = os.path.join(CAPTURAS, nom)
            if ok and os.path.isfile(f):
                with open(f, "rb") as fh:
                    self._enviar(200, fh.read(), "image/jpeg")
            else:
                self._enviar(404, b"no", "text/plain")
        elif ruta == "/camara/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=nexoframe")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            visto = -1
            cam = _cam(_nombre_cam(self.path)) or ULTIMO_FRAME
            try:
                while True:
                    with COND_FRAME:
                        COND_FRAME.wait_for(lambda: cam["n"] != visto, timeout=20)
                        datos, visto = cam["datos"], cam["n"]
                    if not datos:
                        continue
                    self.wfile.write(b"--nexoframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(datos))
                    self.wfile.write(datos)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
            except Exception:
                pass
        elif ruta == "/camara/foto":
            cam = _cam(_nombre_cam(self.path)) or ULTIMO_FRAME
            if cam["datos"]:
                self._enviar(200, cam["datos"], "image/jpeg")
            else:
                self._enviar(404, b"sin imagen", "text/plain")
        elif ruta == "/camara/lista":
            import time
            ahora = time.time()
            vivas = [{"id": "echo", "nombre": "Echo", "edad": ahora - ULTIMO_FRAME["hora"]}]
            vivas += [{"id": k, "nombre": k, "edad": ahora - v["hora"]} for k, v in OTRAS_CAMARAS.items()]
            self._enviar(200, json.dumps(vivas).encode("utf-8"))
        elif ruta == "/camara/emisor":
            self._enviar(200, EMISOR.encode("utf-8"), "text/html")
        elif ruta == "/nexo-ca.crt":
            with open(os.path.join(AQUI, "nexo-ca.pem"), "rb") as fh:
                self._enviar(200, fh.read(), "application/x-x509-ca-cert")
        elif ruta == "/camara/estado":
            import time
            self._enviar(200, json.dumps({"hay": bool(ULTIMO_FRAME["datos"]), "luz": ULTIMO_FRAME.get("luz"),
                                          "edad": time.time() - ULTIMO_FRAME["hora"]}).encode("utf-8"))
        elif ruta == "/manifest.webmanifest":
            self._enviar(200, MANIFEST.encode("utf-8"), "application/manifest+json")
        elif ruta == "/sw.js":
            self._enviar(200, SW_JS.encode("utf-8"), "application/javascript")
        elif ruta.startswith("/icono-") and ruta.endswith(".png"):
            self._enviar_icono()
        else:
            self._enviar(404, b"no encontrado", "text/plain")

    def _oir(self):
        """Audio (WAV 16 kHz) -> texto, con whisper.cpp local. El audio se borra al terminar."""
        try:
            largo = int(self.headers.get("Content-Length", 0))
            if largo <= 0 or largo > 4 * 1024 * 1024:
                raise ValueError("audio vacio o muy grande")
            datos = self.rfile.read(largo)
        except Exception:
            self._enviar(400, b'{"error":"audio invalido"}')
            return
        if not WHISPER_BIN or not WHISPER_MODELO:
            self._enviar(200, json.dumps(
                {"error": "whisper no esta instalado en el iMac todavia"}).encode("utf-8"))
            return
        with _cola_lock:
            if _cola["n"] >= 2:
                self._enviar(200, json.dumps({"texto": ""}).encode("utf-8"))
                return
            _cola["n"] += 1
        _t0 = time.time()
        _whisper_sem.acquire()
        _tlog("oir espero %.1fs en cola" % (time.time() - _t0))
        ruta = None
        try:
            fd, ruta = tempfile.mkstemp(suffix=".wav", dir=AQUI)
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
            res = subprocess.run(
                [WHISPER_BIN, "-m", WHISPER_MODELO, "-f", ruta, "-t", "2", "-l", pantalla.IDIOMAS_WHISPER.get(pantalla.ajustes()["idioma"], "es"), "--prompt", pantalla.ajustes()["palabra"].capitalize() + ", \u00bfqu\u00e9 hora es? Enciende la luz. Apaga la luz. Pon mi m\u00fasica favorita. Pon mi playlist. Pausa la m\u00fasica.",
                 "-nt", "-np", "-bs", "1", "-ac", str(min(1500, max(256, int(max(0, largo - 44) / 32000 * 50) + 128)))],
                capture_output=True, text=True, timeout=60,
            )
            texto = limpiar_texto_oido(res.stdout or "")
            _tlog("oir %.1fs audio=%.1fs -> %r" % (time.time() - _t0, max(0, largo - 44) / 32000, texto))
            self._enviar(200, json.dumps({"texto": texto}).encode("utf-8"))
        except Exception as e:
            self._enviar(200, json.dumps({"error": str(e)}).encode("utf-8"))
        finally:
            _whisper_sem.release()
            with _cola_lock:
                _cola["n"] -= 1
            if ruta and os.path.exists(ruta):
                try:
                    os.remove(ruta)
                except OSError:
                    pass

    def do_POST(self):
        if self.path == "/enviar":
            try:
                largo = min(int(self.headers.get("Content-Length", 0)), 20000)
                c = json.loads(self.rfile.read(largo) or b"{}")
                it = pantalla.guardar_buzon(c.get("titulo"), c.get("texto"), c.get("url"), c.get("tipo"))
                mac = it["tipo"] == "musica" and _enviar_a_mac(it["url"])
                self._enviar(200, json.dumps({"ok": True, "mac": bool(mac)}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/control/echo":
            try:
                largo = min(int(self.headers.get("Content-Length", 0)), 2000)
                acc = json.loads(self.rfile.read(largo) or b"{}").get("accion", "")
                self._enviar(200, json.dumps({"ok": True, "info": _control_echo(acc)}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/tarea":
            try:
                largo = min(int(self.headers.get("Content-Length", 0)), 4000)
                tx = (json.loads(self.rfile.read(largo) or b"{}").get("texto") or "").strip()
                if len(tx) < 4:
                    raise ValueError("escribe la tarea")
                self._enviar(200, json.dumps({"ok": True, "tarea": _tarea_nueva(tx)}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/llamarme":
            try:
                largo = min(int(self.headers.get("Content-Length", 0)), 1000)
                c = json.loads(self.rfile.read(largo) or b"{}")
                pantalla.guardar_ajustes({"llamarme": c.get("nombre", "")})
                info = _llamar_aviso() if c.get("probar") else "Guardado."
                self._enviar(200, json.dumps({"ok": True, "info": info}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/ajustes":
            try:
                largo = int(self.headers.get("Content-Length", 0))
                a = pantalla.guardar_ajustes(json.loads(self.rfile.read(largo) or b"{}"))
                self._enviar(200, json.dumps({"ok": True, "ajustes": a}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/fondo":
            try:
                largo = int(self.headers.get("Content-Length", 0))
                nom = (json.loads(self.rfile.read(largo) or b"{}").get("foto") or "").strip()
                if nom and nom not in set(_lista_fotos()):
                    raise ValueError("foto desconocida")
                with open(RUTA_FONDO, "w", encoding="utf-8") as f:
                    f.write(nom)
                self._enviar(200, json.dumps({"ok": True, "quitado": not nom}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/aplauso":
            try:
                largo = int(self.headers.get("Content-Length", 0))
                c = json.loads(self.rfile.read(largo) or b"{}")
                self._enviar(200, json.dumps(_aplauso(bool(c.get("presencia")))).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path == "/casa/toggle":
            try:
                largo = int(self.headers.get("Content-Length", 0))
                nombre = (json.loads(self.rfile.read(largo) or b"{}").get("nombre") or "").strip()
                est = _estados_casa().get(nombre)
                if casa is None or nombre not in casa.DISPOSITIVOS:
                    raise ValueError("aparato desconocido")
                ok, info = (casa.apagar(nombre) if est else casa.encender(nombre))
                if ok:
                    CASA_CACHE["estados"][nombre] = not est
                self._enviar(200, json.dumps({"ok": ok, "info": info, "prendido": (not est) if ok else est}).encode("utf-8"))
            except Exception as e:
                self._enviar(200, json.dumps({"ok": False, "info": str(e)}).encode("utf-8"))
            return
        if self.path.split("?", 1)[0] == "/camara/frame":
            import time
            try:
                nombre = _nombre_cam(self.path)
                largo = int(self.headers.get("Content-Length", 0))
                if nombre != "echo" and len(OTRAS_CAMARAS) >= 8 and nombre not in OTRAS_CAMARAS:
                    raise ValueError("demasiadas camaras")
                if nombre != "echo":
                    OTRAS_CAMARAS.setdefault(nombre, {"datos": None, "hora": 0.0, "n": 0})
                    if largo > 0 and largo <= 2 * 1024 * 1024:
                        datos = self.rfile.read(largo)
                        with COND_FRAME:
                            c = OTRAS_CAMARAS[nombre]
                            c["datos"], c["hora"] = datos, time.time()
                            c["n"] += 1
                            COND_FRAME.notify_all()
                    self._enviar(200, b"{}")
                    return
                if 0 < largo <= 2 * 1024 * 1024:
                    datos = self.rfile.read(largo)
                    with COND_FRAME:
                        ULTIMO_FRAME["datos"] = datos
                        ULTIMO_FRAME["hora"] = time.time()
                        ULTIMO_FRAME["n"] += 1
                        COND_FRAME.notify_all()
                    try:
                        ULTIMO_FRAME["luz"] = float(self.headers.get("x-luz", "0"))
                    except ValueError:
                        pass
                    if self.headers.get("x-movimiento") == "1":
                        guardar_alerta(ULTIMO_FRAME["datos"])
            except Exception:
                pass
            self._enviar(200, b"{}")
            return
        if self.path == "/oir":
            self._oir()
            return
        if self.path != "/preguntar":
            self._enviar(404, b'{"error":"ruta desconocida"}')
            return
        try:
            largo = int(self.headers.get("Content-Length", 0))
            pedido = json.loads(self.rfile.read(largo) or b"{}")
            texto = (pedido.get("texto") or "").strip()
        except Exception:
            self._enviar(400, b'{"error":"pedido invalido"}')
            return

        if not texto:
            self._enviar(200, b'{"error":"no escribiste nada"}')
            return
        if not os.path.exists(CLAUDE_BIN) and not shutil.which("claude"):
            key = leer_valor("CLAUDE_KEY")
            if not key or key == "PEGA_AQUI":
                self._enviar(200, json.dumps(
                    {"error": "No encuentro 'claude' en el iMac ni una llave en llaves.txt"}
                ).encode("utf-8"))
                return
        try:
            resp = preguntar_a_nexo(texto)
            self._enviar(200, json.dumps({"respuesta": resp}).encode("utf-8"))
        except Exception as e:
            self._enviar(200, json.dumps({"error": str(e)}).encode("utf-8"))

    def log_message(self, *a):
        pass  # sin ruido en la terminal


def _servidor_https():
    """HTTPS con certificado propio (puerto 5152): el micro y la camara del Echo lo exigen."""
    import ssl, threading
    cert = os.path.join(AQUI, "nexo-cert.pem")
    llave = os.path.join(AQUI, "nexo-key.pem")
    if not (os.path.isfile(cert) and os.path.isfile(llave)):
        return
    try:
        s = ThreadingHTTPServer(("0.0.0.0", PUERTO_HTTPS), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, llave)
        s.socket = ctx.wrap_socket(s.socket, server_side=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
    except Exception as e:
        print("  (HTTPS no arranco: %s)" % e)


def main():
    import threading
    threading.Thread(target=_brillo_automatico, daemon=True).start()
    _servidor_https()
    srv = ThreadingHTTPServer(("0.0.0.0", PUERTO), Handler)
    print("\n  NEXO despierto. El cerebro esta corriendo en el iMac.")
    print("  En este iMac abrelo en:  http://localhost:%d" % PUERTO)
    print("  En el Echo (misma red):  http://LA-IP-DEL-IMAC:%d" % PUERTO)
    print("  Para apagarlo: cierra esta ventana o pulsa Control-C.\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  Nexo se fue a dormir. Hasta luego, patron.\n")


if __name__ == "__main__":
    main()
