"""Consulta pública de YouTube (oEmbed): título, canal y si el vídeo se puede incrustar.

No usa cuenta ni clave. Requiere que www.youtube.com esté en los dominios permitidos del
espacio de trabajo. Códigos: 200 = disponible e incrustable; 401/403 = el sello no deja
incrustarlo; 404/400 = no existe o es privado; -1 = error de red.
"""
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

_CA = os.path.expanduser('~/.ccr/ca-bundle.crt')
_CTX = ssl.create_default_context(cafile=_CA) if os.path.exists(_CA) else ssl.create_default_context()


def consultar(video_id, reintentos=3):
    url = f'https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json'
    for intento in range(reintentos):
        try:
            with urllib.request.urlopen(url, timeout=20, context=_CTX) as r:
                j = json.load(r)
                autor = (j.get('author_name') or '').removesuffix(' - Topic')
                return {'estado': 200, 'titulo': j.get('title'), 'canal': autor}
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503):
                time.sleep(2 + 3 * intento)
                continue
            return {'estado': e.code}
        except Exception:
            time.sleep(1 + intento)
    return {'estado': -1}


def consultar_varios(ids, hilos=8):
    ids = list(dict.fromkeys(ids))
    with ThreadPoolExecutor(hilos) as ex:
        return dict(zip(ids, ex.map(consultar, ids)))


def disponible(info):
    return info.get('estado') == 200
