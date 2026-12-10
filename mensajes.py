"""iMessage desde el iMac (app Mensajes + Contactos). Nunca envia sin que digas "si"."""
import subprocess
import time

PENDIENTE = {"nombre": "", "numero": "", "texto": "", "hora": 0.0, "tipo": "mensaje"}


def _osa(script, *args, espera=40):
    r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=espera)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "error").strip()[:160])
    return r.stdout.strip()


_BUSCAR = '''on run argv
set q to item 1 of argv
tell application "Contacts"
 set hits to (every person whose name contains q)
 if (count of hits) is 0 then return ""
 set p to item 1 of hits
 set nums to value of phones of p
 if (count of nums) is 0 then return (name of p) & "||"
 return (name of p) & "||" & (item 1 of nums)
end tell
end run'''

_ENVIAR = '''on run argv
set num to item 1 of argv
set txt to item 2 of argv
tell application "Messages"
 set svc to 1st account whose service type = iMessage
 set b to participant num of svc
 send txt to b
end tell
end run'''


def preparar(nombre, texto):
    """Busca al contacto y deja el mensaje en espera de confirmacion."""
    nombre, texto = nombre.strip(), texto.strip()
    if not nombre or not texto:
        return "No entendi a quien o que mensaje enviar."
    try:
        res = _osa(_BUSCAR, nombre)
    except Exception as e:
        return "No pude abrir tus Contactos: " + str(e)
    if not res:
        return "No encontre a " + nombre + " en tus Contactos."
    real, _, numero = res.partition("||")
    if not numero:
        return real + " no tiene numero de telefono guardado."
    PENDIENTE.update(nombre=real, numero=numero, texto=texto, hora=time.time(), tipo="mensaje")
    return "Voy a enviarle a " + real + " este iMessage: " + texto + ". Digo si lo envio? Responde si o no."


def preparar_llamada(nombre, video=True):
    """Busca al contacto y deja la llamada de FaceTime en espera de confirmacion."""
    nombre = nombre.strip()
    if not nombre:
        return "No entendi a quien llamar."
    try:
        res = _osa(_BUSCAR, nombre)
    except Exception as e:
        return "No pude abrir tus Contactos: " + str(e)
    if not res:
        return "No encontre a " + nombre + " en tus Contactos."
    real, _, numero = res.partition("||")
    if not numero:
        return real + " no tiene numero de telefono guardado."
    PENDIENTE.update(nombre=real, numero=numero, texto="video" if video else "audio",
                     hora=time.time(), tipo="llamada")
    return ("Voy a llamar a " + real + " por FaceTime " + ("con video" if video else "solo audio")
            + " desde el iMac. Digo si la hago? Responde si o no.")


def enviar_pendiente():
    if not PENDIENTE["texto"] or time.time() - PENDIENTE["hora"] > 180:
        PENDIENTE.update(nombre="", numero="", texto="", hora=0.0)
        return "No tengo ningun mensaje esperando confirmacion."
    nombre, numero, texto, tipo = PENDIENTE["nombre"], PENDIENTE["numero"], PENDIENTE["texto"], PENDIENTE["tipo"]
    PENDIENTE.update(nombre="", numero="", texto="", hora=0.0, tipo="mensaje")
    if tipo == "llamada":
        import re
        num = re.sub(r"[^0-9+]", "", numero)
        esquema = "facetime" if texto == "video" else "facetime-audio"
        try:
            subprocess.run(["open", "%s://%s" % (esquema, num)], timeout=15, check=True)
        except Exception as e:
            return "No pude abrir FaceTime: " + str(e)
        return "Abri FaceTime para llamar a " + nombre + ". Si el iMac pide confirmar la llamada, acepta ahi."
    try:
        _osa(_ENVIAR, numero, texto)
    except Exception as e:
        return "No pude enviar el mensaje: " + str(e)
    return "Listo, le envie el mensaje a " + nombre + "."


def cancelar():
    PENDIENTE.update(nombre="", numero="", texto="", hora=0.0, tipo="mensaje")
    return "Cancelado, no envie nada."
