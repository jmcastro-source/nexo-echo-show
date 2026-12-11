"""Pantalla de Nexo (Echo Show): modo noche, calendario, recordatorios y textos tuyos.

Todo se guarda en esta carpeta:
  pantalla.json       -> que se muestra y cuando se pone en modo noche (lo puedes editar)
  recordatorios.json  -> tus recordatorios (Nexo los agrega por voz)
  llaves.txt          -> CALENDARIO_ICS = enlaces de tus calendarios (cualquier cuenta)
"""
import json
import os
import re
import time
import calendar as _cal
import urllib.request
from datetime import datetime, timedelta, date

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_CONFIG = os.path.join(AQUI, "pantalla.json")
RUTA_RECORD = os.path.join(AQUI, "recordatorios.json")

CONFIG_BASE = {
    "modo_noche": {"automatico": True, "umbral_noche": 30, "umbral_dia": 50, "segundos_para_noche": 20},
    "ajustes": {"configurado": False, "idioma": "es", "pais": "", "voz": "", "palabra": "nexo", "tdah": "", "cuarto": []},
    "widgets": [
        {"tipo": "hora"},
        {"tipo": "fecha"},
        {"tipo": "calendario"},
        {"tipo": "recordatorios"},
    ],
}
# Otros widgets posibles: {"tipo": "texto", "texto": "Lo que quieras mostrar"}

MODO = {"forzado": ""}          # "", "noche" o "dia" (lo cambia Nexo por voz)
_cache_ics = {"hora": 0.0, "eventos": []}


def leer_config():
    try:
        with open(RUTA_CONFIG, "r", encoding="utf-8") as f:
            c = json.load(f)
        base = json.loads(json.dumps(CONFIG_BASE))
        base["modo_noche"].update(c.get("modo_noche", {}))
        base["ajustes"].update(c.get("ajustes", {}))
        if isinstance(c.get("widgets"), list):
            base["widgets"] = c["widgets"]
        return base
    except FileNotFoundError:
        with open(RUTA_CONFIG, "w", encoding="utf-8") as f:
            json.dump(CONFIG_BASE, f, ensure_ascii=False, indent=2)
        return json.loads(json.dumps(CONFIG_BASE))
    except Exception:
        return json.loads(json.dumps(CONFIG_BASE))


# ---------- ajustes (idioma, pais, voz, palabra de activacion) ----------
IDIOMAS_WHISPER = {"es": "es", "en": "en", "pt": "pt", "fr": "fr", "it": "it", "de": "de"}
NOMBRES_IDIOMA = {"es": "espanol", "en": "ingles", "pt": "portugues", "fr": "frances", "it": "italiano", "de": "aleman"}


def ajustes():
    return leer_config()["ajustes"]


def _guardar_config_completa(cfg):
    try:
        with open(RUTA_CONFIG, "r", encoding="utf-8") as f:
            actual = json.load(f)
    except Exception:
        actual = {}
    actual.update(cfg)
    with open(RUTA_CONFIG, "w", encoding="utf-8") as f:
        json.dump(actual, f, ensure_ascii=False, indent=2)


def guardar_ajustes(nuevos):
    import re
    a = ajustes()
    if nuevos.get("idioma") in IDIOMAS_WHISPER:
        a["idioma"] = nuevos["idioma"]
    if isinstance(nuevos.get("pais"), str) and re.fullmatch(r"[A-Za-z]{0,3}", nuevos["pais"]):
        a["pais"] = nuevos["pais"].upper()
    if isinstance(nuevos.get("cuarto"), list):
        a["cuarto"] = [str(x)[:40] for x in nuevos["cuarto"]][:12]
    if isinstance(nuevos.get("llamarme"), str):
        a["llamarme"] = nuevos["llamarme"].strip()[:40]
    if nuevos.get("tdah") in ("si", "no", "nd"):
        a["tdah"] = nuevos["tdah"]
    if isinstance(nuevos.get("voz"), str):
        a["voz"] = nuevos["voz"][:80]
    if isinstance(nuevos.get("palabra"), str):
        pal = " ".join(nuevos["palabra"].lower().split())[:20]
        if re.fullmatch(r"[a-z0-9\u00e0-\u00ff ]{2,20}", pal):
            a["palabra"] = pal
    a["configurado"] = True
    _guardar_config_completa({"ajustes": a})
    return a


def cambiar_tdah(valor):
    v = valor.strip().lower()
    v = "si" if v.startswith(("si", "s\u00ed", "yes", "true")) else ("no" if v.startswith("no") else "")
    if not v:
        return "No entendi. Dime si tienes TDAH o no."
    guardar_ajustes({"tdah": v})
    return "Listo, lo recordare. Te hablare corto y un paso a la vez." if v == "si" else "Listo, anotado."


def cambiar_palabra(texto):
    pal = " ".join(texto.lower().replace('"', " ").split())
    if len(pal) < 2:
        return "No entendi la palabra nueva."
    antes = ajustes()["palabra"]
    a = guardar_ajustes({"palabra": pal})
    if a["palabra"] != pal:
        return "Esa palabra no sirve. Usa 2 a 20 letras, sin simbolos."
    return "Listo. Ahora me activas diciendo " + pal + ". Antes era " + antes + "."


# ---------- recordatorios ----------
def leer_recordatorios():
    try:
        with open(RUTA_RECORD, "r", encoding="utf-8") as f:
            return [str(x) for x in json.load(f)]
    except Exception:
        return []


def _guardar_recordatorios(lista):
    with open(RUTA_RECORD, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)


def agregar_recordatorio(texto):
    texto = " ".join(texto.split())[:140]
    if not texto:
        return "No entendi que recordar."
    lista = leer_recordatorios()
    if texto not in lista:
        lista.append(texto)
        _guardar_recordatorios(lista)
    return "Listo, te lo recuerdo: " + texto + "."


def quitar_recordatorio(texto):
    texto = " ".join(texto.split()).lower()
    lista = leer_recordatorios()
    nueva = [r for r in lista if texto and texto not in r.lower()]
    if len(nueva) == len(lista):
        return "No encontre ese recordatorio."
    _guardar_recordatorios(nueva)
    return "Listo, quite ese recordatorio."


def cambiar_modo(modo):
    modo = modo.strip().lower()
    if modo in ("homeview", "home view", "inicio"):
        AVISOS.append("homeview")
        return "Listo, modo home view."
    if modo in ("noche", "dia"):
        MODO["forzado"] = modo
        return "Listo, pantalla en modo " + ("noche." if modo == "noche" else "dia.")
    MODO["forzado"] = ""
    return "Listo, la pantalla decide sola segun la luz."


# ---------- calendario (ICS: sirve para iCloud, Google, Outlook, etc.) ----------
def _desplegar(texto):
    return re.sub(r"\r?\n[ \t]", "", texto).splitlines()


def _fecha_ics(valor):
    """Devuelve (datetime local, todo_el_dia)."""
    v = valor.strip()
    if re.fullmatch(r"\d{8}", v):
        d = datetime.strptime(v, "%Y%m%d")
        return d, True
    m = re.fullmatch(r"(\d{8}T\d{6})(Z?)", v)
    if not m:
        return None, False
    d = datetime.strptime(m.group(1), "%Y%m%dT%H%M%S")
    if m.group(2):  # UTC -> hora local
        d = datetime.fromtimestamp(_cal.timegm(d.timetuple()))
    return d, False


def _analizar_ics(texto):
    eventos, actual = [], None
    for linea in _desplegar(texto):
        if linea == "BEGIN:VEVENT":
            actual = {}
        elif linea == "END:VEVENT":
            if actual and "inicio" in actual:
                eventos.append(actual)
            actual = None
        elif actual is not None and ":" in linea:
            nombre, valor = linea.split(":", 1)
            clave = nombre.split(";")[0].upper()
            if clave == "DTSTART":
                actual["inicio"], actual["todo"] = _fecha_ics(valor)
                if actual["inicio"] is None:
                    del actual["inicio"]
            elif clave == "SUMMARY":
                actual["titulo"] = valor.replace("\\,", ",").replace("\\n", " ").strip()
            elif clave == "RRULE":
                actual["rr"] = dict(p.split("=", 1) for p in valor.split(";") if "=" in p)
            elif clave == "EXDATE":
                actual.setdefault("ex", []).extend(v.strip()[:8] for v in valor.split(","))
    return eventos


_DIAS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _ocurre(ev, dia):
    ini = ev["inicio"].date()
    if dia < ini:
        return False
    if dia.strftime("%Y%m%d") in ev.get("ex", []):
        return False
    rr = ev.get("rr")
    if not rr:
        return dia == ini
    if "UNTIL" in rr:
        u, _ = _fecha_ics(rr["UNTIL"])
        if u and dia > u.date():
            return False
    paso = int(rr.get("INTERVAL", "1") or 1)
    f = rr.get("FREQ", "")
    if f == "DAILY":
        return (dia - ini).days % paso == 0
    if f == "WEEKLY":
        dias = [d[-2:] for d in rr.get("BYDAY", "").split(",") if d] or [_DIAS[ini.weekday()]]
        semanas = ((dia - ini).days + ini.weekday()) // 7
        return _DIAS[dia.weekday()] in dias and semanas % paso == 0
    if f == "MONTHLY":
        meses = (dia.year - ini.year) * 12 + dia.month - ini.month
        return dia.day == ini.day and meses % paso == 0
    if f == "YEARLY":
        return dia.month == ini.month and dia.day == ini.day and (dia.year - ini.year) % paso == 0
    return False


def _urls_calendario():
    ruta = os.path.join(AQUI, "llaves.txt")
    try:
        with open(ruta, "r") as f:
            for linea in f:
                linea = linea.strip()
                if linea.startswith("CALENDARIO_ICS") and "=" in linea:
                    v = linea.split("=", 1)[1].strip().strip('"')
                    return [u.strip().replace("webcal://", "https://", 1) for u in v.split(",")
                            if u.strip().startswith(("http", "webcal")) ]
    except FileNotFoundError:
        pass
    return []


# ---------- Calendario de Apple (app Calendario del iMac: iCloud, Google, Outlook... las cuentas que ya tengas) ----------
_cal_apple = {"hora": 0.0, "eventos": [], "trabajando": False, "ok": False}
_SCRIPT_CAL = '''on run argv
set horas to (item 1 of argv) as integer
set d1 to (current date) - 1 * hours
set d2 to (current date) + horas * hours
set out to {}
tell application "Calendar"
 repeat with c in calendars
  try
   repeat with e in (events of c whose start date >= d1 and start date <= d2)
    set sd to start date of e
    set t to (year of sd as string) & "-" & ((month of sd as integer) as string) & "-" & (day of sd as string) & " " & (hours of sd as string) & ":" & (minutes of sd as string)
    set end of out to t & "~" & ((allday event of e) as string) & "~" & (summary of e)
   end repeat
  end try
 end repeat
end tell
set AppleScript's text item delimiters to "||"
return out as text
end run'''


def _refrescar_cal_apple(horas):
    import subprocess
    try:
        r = subprocess.run(["osascript", "-e", _SCRIPT_CAL, str(horas)], capture_output=True, text=True, timeout=150)
        if r.returncode == 0:
            ev = []
            for item in r.stdout.strip().split("||"):
                try:
                    cuando, todo, titulo = item.split("~", 2)
                    ev.append((datetime.strptime(cuando, "%Y-%m-%d %H:%M"), todo.strip() == "true", titulo.strip()))
                except Exception:
                    pass
            _cal_apple["eventos"] = ev
            _cal_apple["ok"] = True
    except Exception:
        pass
    _cal_apple["hora"] = time.time()
    _cal_apple["trabajando"] = False


def eventos_apple(horas=36):
    import threading
    if time.time() - _cal_apple["hora"] > 600 and not _cal_apple["trabajando"]:
        _cal_apple["trabajando"] = True
        threading.Thread(target=_refrescar_cal_apple, args=(horas,), daemon=True).start()
    return list(_cal_apple["eventos"])


def eventos_proximos(horas=36):
    ahora = time.time()
    if ahora - _cache_ics["hora"] > 600:
        todos = []
        for url in _urls_calendario():
            try:
                with urllib.request.urlopen(url, timeout=15) as r:
                    todos.extend(_analizar_ics(r.read().decode("utf-8", "replace")))
            except Exception:
                pass
        _cache_ics.update(hora=ahora, eventos=todos)
    desde = datetime.now() - timedelta(hours=1)
    hasta = datetime.now() + timedelta(hours=horas)
    salida = []
    for ev in _cache_ics["eventos"]:
        dia = desde.date()
        while dia <= hasta.date():
            if _ocurre(ev, dia):
                if ev.get("todo"):
                    cuando = datetime.combine(dia, datetime.min.time())
                else:
                    cuando = datetime.combine(dia, ev["inicio"].time())
                if ev.get("todo") or desde <= cuando <= hasta:
                    salida.append((cuando, ev.get("todo", False), ev.get("titulo", "(sin titulo)")))
            dia += timedelta(days=1)
    ahora_dt = datetime.now()
    for cuando, todo, titulo in eventos_apple(horas):
        if todo or cuando >= ahora_dt - timedelta(hours=1):
            salida.append((cuando, todo, titulo))
    salida.sort(key=lambda x: (x[0].date(), not x[1], x[0]))
    vistos, unicos = set(), []
    for it in salida:
        clave = (it[0], it[2])
        if clave not in vistos:
            vistos.add(clave)
            unicos.append(it)
    salida = unicos
    hoy = date.today()
    res = []
    for cuando, todo, titulo in salida[:6]:
        dia_txt = "" if cuando.date() == hoy else ("manana " if cuando.date() == hoy + timedelta(days=1) else cuando.strftime("%d/%m "))
        res.append({"hora": dia_txt + ("todo el dia" if todo else cuando.strftime("%H:%M")), "titulo": titulo})
    return res


# ---------- Recordatorios de Apple (app Recordatorios del iMac, con tu cuenta de iCloud) ----------
_apple = {"hora": 0.0, "lista": [], "trabajando": False}
_SCRIPT_APPLE = '''tell application "Reminders"
set conF to {}
set sinF to {}
repeat with l in lists
 try
  repeat with r in (reminders of l whose completed is false)
   if due date of r is missing value then
    set end of sinF to name of r
   else
    set end of conF to name of r
   end if
  end repeat
 end try
end repeat
set AppleScript's text item delimiters to "||"
return ((conF & sinF) as text)
end tell'''


def _refrescar_apple():
    import subprocess
    try:
        r = subprocess.run(["osascript", "-e", _SCRIPT_APPLE], capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            nombres = [n.strip() for n in r.stdout.strip().split("||") if n.strip()]
            _apple["lista"] = nombres[:8]
    except Exception:
        pass
    _apple["hora"] = time.time()
    _apple["trabajando"] = False


def recordatorios_apple():
    import threading
    if time.time() - _apple["hora"] > 300 and not _apple["trabajando"]:
        _apple["trabajando"] = True
        threading.Thread(target=_refrescar_apple, daemon=True).start()
    return _apple["lista"]


AVISOS = []


def _tomar_avisos():
    salida = list(AVISOS)
    del AVISOS[:]
    return salida


RUTA_BUZON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "buzon.json")


def leer_buzon():
    try:
        with open(RUTA_BUZON, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def guardar_buzon(titulo, texto, url, tipo):
    import re as _re, time as _t
    url = (url or "").strip()
    if url and not _re.match(r"^https?://", url):
        url = ""
    if not tipo in ("receta", "musica", "nota"):
        tipo = "nota"
    item = {"tipo": tipo, "titulo": (titulo or "").strip()[:80] or "Sin titulo",
            "texto": (texto or "").strip()[:4000], "url": url[:500], "id": int(_t.time()), "hora": _t.strftime("%H:%M")}
    lista = ([item] + leer_buzon())[:20]
    with open(RUTA_BUZON, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False)
    AVISOS.append("buzon")
    return item


def datos():
    cfg = leer_config()
    return {
        "config": cfg["modo_noche"],
        "ajustes": cfg["ajustes"],
        "avisos": _tomar_avisos(),
        "buzon": leer_buzon()[:5],
        "widgets": cfg["widgets"],
        "forzado": MODO["forzado"],
        "eventos": eventos_proximos() if any(w.get("tipo") == "calendario" for w in cfg["widgets"]) else [],
        "recordatorios": leer_recordatorios() + (recordatorios_apple() if any(w.get("tipo") == "recordatorios" for w in cfg["widgets"]) else []),
        "calendario_conectado": bool(_urls_calendario()) or _cal_apple["ok"],
    }
