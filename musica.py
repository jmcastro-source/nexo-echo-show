"""Musica desde el Mac: Apple Music (app Musica) y Spotify (app de escritorio). Suena en las bocinas del Mac."""
import os
import subprocess

APPS = {"apple": "Music", "spotify": "Spotify"}


def _instalada(app):
    return any(os.path.isdir(os.path.join(r, app + ".app")) for r in ("/Applications", "/System/Applications", os.path.expanduser("~/Applications")))


def _osa(script, *args):
    r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=40)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "error").strip()[:120])
    return r.stdout.strip()


_cache = {"t": 0.0, "nombres": []}


def _norm(t):
    import re, unicodedata
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", t).split())


def _nombres_playlists():
    import time
    if time.time() - _cache["t"] > 300 or not _cache["nombres"]:
        out = _osa('tell application "Music" to get name of every user playlist')
        _cache["nombres"] = [n.strip() for n in out.split(", ") if n.strip()]
        _cache["t"] = time.time()
    return _cache["nombres"]


ALIAS = {"favorita": ["mis preferidas", "canciones favoritas"], "favoritas": ["mis preferidas", "canciones favoritas"],
         "preferida": ["mis preferidas"], "preferidas": ["mis preferidas"], "musica favorita": ["mis preferidas", "canciones favoritas"]}


def _buscar_playlist(q):
    """Nombre real de una lista de Apple Music que se parezca a lo que pidio, o None."""
    nq = _norm(q)
    nombres = _nombres_playlists()
    cands = []
    for palabra, opciones in ALIAS.items():
        if palabra in nq.split() or nq == palabra:
            for o in opciones:
                cands += [n for n in nombres if _norm(n) == o]
    cands += [n for n in nombres if _norm(n) == nq]
    cands += sorted([n for n in nombres if nq and (nq in _norm(n) or (len(_norm(n)) > 2 and _norm(n) in nq.split()))], key=len)
    vistos = []
    for n in cands:
        if n in vistos:
            continue
        vistos.append(n)
        try:
            if int(_osa('on run argv\ntell application "Music" to return count of tracks of (first user playlist whose name is item 1 of argv)\nend run', n)) > 0:
                return n
        except Exception:
            continue
    return None


def accion(servicio, que, consulta=""):
    servicio = (servicio or "apple").strip().lower()
    app = APPS.get("spotify" if "spot" in servicio else "apple")
    if not _instalada(app):
        return "No encuentro la app %s en este Mac." % app
    que = (que or "").strip().lower()
    q = (consulta or "").strip()
    try:
        if que.startswith(("paus", "paro", "deten")):
            _osa('tell application "%s" to pause' % app)
            return "Listo, pause la musica."
        if que.startswith(("sigu", "next", "adel")):
            _osa('tell application "%s" to next track' % app)
            return "Listo, siguiente cancion."
        if que.startswith(("ante", "prev", "atras")):
            _osa('tell application "%s" to previous track' % app)
            return "Listo, cancion anterior."
        if que.startswith(("volum", "sube", "baja")):
            try:
                n = max(0, min(100, int("".join(c for c in q if c.isdigit()) or "50")))
            except ValueError:
                n = 50
            _osa('tell application "%s" to set sound volume to %d' % (app, n))
            return "Listo, volumen al %d por ciento." % n
        # reproducir
        if app == "Music" and q:
            nombre = _buscar_playlist(q)
            if nombre:
                _osa('on run argv\ntell application "Music"\nset shuffle enabled to false\nplay (first user playlist whose name is item 1 of argv)\nend tell\nend run', nombre)
                return "Listo, pongo tu lista %s." % nombre
        if app == "Music" and q:
            sc = ('on run argv\nset q to item 1 of argv\ntell application "Music"\n'
                  'try\nplay (first playlist whose name contains q)\nreturn "lista"\nend try\n'
                  'set r to (search (first library playlist) for q)\nif (count of r) > 0 then\nplay (item 1 of r)\nreturn "cancion"\nend if\n'
                  'return "nada"\nend tell\nend run')
            res = _osa(sc, q)
            if res == "nada":
                return "No encontre %s en tu biblioteca de Apple Music." % q
            return "Listo, reproduzco %s en Apple Music." % q
        if app == "Spotify" and q:
            subprocess.run(["open", "spotify:search:" + q.replace(" ", "%20")], timeout=15)
            return "Abri la busqueda de %s en Spotify. Spotify no deja reproducir por nombre sin su cuenta de desarrollador; elige tu la cancion." % q
        _osa('tell application "%s" to play' % app)
        return "Listo, reproduzco musica en %s." % ("Apple Music" if app == "Music" else "Spotify")
    except Exception as e:
        return "No pude controlar la musica: %s" % e
