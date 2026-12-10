#!/usr/bin/env python3
# ===== CASA - control de los aparatos Kasa (TP-Link) =====
# Habla directo con los aparatos en la red local (puerto 9999),
# sin nube ni cuentas. Protocolo Kasa: cifrado XOR "autokey".
# Lo usa Nexo para encender/apagar luces y poner el brillo.

import json
import socket
import struct

# Aparatos de la casa: nombre -> (IP, tipo)
# tipo "dimmer" soporta brillo; "switch" y "enchufe" solo prender/apagar.
def _cargar_dispositivos():
    """Lee dispositivos.json (tu lista). Si no existe, usa dispositivos.ejemplo.json."""
    import json, os
    aqui = os.path.dirname(os.path.abspath(__file__))
    for nombre in ("dispositivos.json", "dispositivos.ejemplo.json"):
        ruta = os.path.join(aqui, nombre)
        if os.path.isfile(ruta):
            with open(ruta, encoding="utf-8") as f:
                return {k: tuple(v) for k, v in json.load(f).items()}
    return {}


DISPOSITIVOS = _cargar_dispositivos()


def _cifrar(texto):
    clave = 171
    salida = bytearray()
    for b in texto.encode("utf-8"):
        clave = clave ^ b
        salida.append(clave)
    return struct.pack(">I", len(salida)) + bytes(salida)


def _descifrar(datos):
    clave = 171
    salida = bytearray()
    for c in datos:
        salida.append(clave ^ c)
        clave = c
    return salida.decode("utf-8", "ignore")


def _enviar(ip, comando, timeout=5):
    """Manda un comando (dict) al aparato y devuelve la respuesta (dict)."""
    crudo = json.dumps(comando)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((ip, 9999))
        s.sendall(_cifrar(crudo))
        # leer: 4 bytes de largo + cuerpo
        cab = b""
        while len(cab) < 4:
            trozo = s.recv(4 - len(cab))
            if not trozo:
                break
            cab += trozo
        largo = struct.unpack(">I", cab)[0]
        cuerpo = b""
        while len(cuerpo) < largo:
            trozo = s.recv(largo - len(cuerpo))
            if not trozo:
                break
            cuerpo += trozo
        return json.loads(_descifrar(cuerpo))
    finally:
        s.close()


def _resolver(nombre):
    """Encuentra el nombre exacto del aparato a partir de algo parecido."""
    if nombre in DISPOSITIVOS:
        return nombre
    n = nombre.strip().lower()
    for real in DISPOSITIVOS:
        if real.lower() == n:
            return real
    for real in DISPOSITIVOS:
        if n in real.lower() or real.lower() in n:
            return real
    return None


def encender(nombre):
    real = _resolver(nombre)
    if not real:
        return False, "No conozco ese aparato"
    ip, _ = DISPOSITIVOS[real]
    try:
        _enviar(ip, {"system": {"set_relay_state": {"state": 1}}})
        return True, real
    except Exception as e:
        return False, "No pude alcanzar %s (%s)" % (real, e)


def apagar(nombre):
    real = _resolver(nombre)
    if not real:
        return False, "No conozco ese aparato"
    ip, _ = DISPOSITIVOS[real]
    try:
        _enviar(ip, {"system": {"set_relay_state": {"state": 0}}})
        return True, real
    except Exception as e:
        return False, "No pude alcanzar %s (%s)" % (real, e)


def brillo(nombre, porcentaje):
    real = _resolver(nombre)
    if not real:
        return False, "No conozco ese aparato"
    ip, tipo = DISPOSITIVOS[real]
    try:
        pct = max(1, min(100, int(porcentaje)))
        if tipo == "dimmer":
            _enviar(ip, {"system": {"set_relay_state": {"state": 1}}})
            _enviar(ip, {"smartlife.iot.dimmer": {"set_brightness": {"brightness": pct}}})
            return True, "%s al %d%%" % (real, pct)
        # no es dimmer: al menos encenderlo
        _enviar(ip, {"system": {"set_relay_state": {"state": 1}}})
        return True, "%s encendido (no tiene regulador de brillo)" % real
    except Exception as e:
        return False, "No pude alcanzar %s (%s)" % (real, e)


def estado(nombre):
    """Lee informacion del aparato (no cambia nada). Para pruebas."""
    real = _resolver(nombre)
    if not real:
        return None
    ip, _ = DISPOSITIVOS[real]
    info = _enviar(ip, {"system": {"get_sysinfo": {}}})
    return info.get("system", {}).get("get_sysinfo", {})


if __name__ == "__main__":
    # Prueba de lectura (no enciende nada): muestra el estado de cada aparato.
    for nombre in DISPOSITIVOS:
        try:
            s = estado(nombre)
            rele = s.get("relay_state", s.get("light_state", "?"))
            print("OK   %-20s rele=%s  (%s)" % (nombre, rele, s.get("alias", "")))
        except Exception as e:
            print("FALLA %-20s %s" % (nombre, e))
