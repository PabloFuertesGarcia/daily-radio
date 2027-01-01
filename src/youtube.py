"""Consulta pública de YouTube (oEmbed): título, canal y si el vídeo se puede incrustar.

No usa cuenta ni clave. Requiere que www.youtube.com esté en los dominios permitidos del
espacio de trabajo. Códigos: 200 = disponible e incrustable; 401/403 = el sello no deja
incrustarlo; 404/400 = no existe o es privado; -1 = error de red.
"""
import json
import os
import re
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


def limpiar_descripcion(texto, maximo=6000):
    """Lo que cuenta la descripción de un vídeo, entera, sin enlaces, redes ni índice de capítulos."""
    lineas = [x.strip() for x in (texto or '').splitlines()]
    utiles = [x for x in lineas if x and not re.search(r'https?://|www\.|^#|^\(?\d{1,2}:\d{2}', x)]
    return re.sub(r'\s*Cap[ií]tulos:\s*$', '', ' '.join(utiles))[:maximo]


def parsear_rss(xml_texto):
    """Lee el RSS público de un canal y devuelve [{id, titulo, fecha (con zona), descripcion, visitas, corto}]."""
    import datetime as dt
    import xml.etree.ElementTree as ET
    ns = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015',
          'm': 'http://search.yahoo.com/mrss/'}
    raiz = ET.fromstring(xml_texto)
    salida = []
    for e in raiz.findall('a:entry', ns):
        vid, titulo, pub = e.findtext('yt:videoId', '', ns), e.findtext('a:title', '', ns), e.findtext('a:published', '', ns)
        est, enlace = e.find('.//m:statistics', ns), e.find('a:link', ns)
        if vid and pub:
            salida.append({'id': vid, 'titulo': titulo.strip(), 'fecha': dt.datetime.fromisoformat(pub),
                           'descripcion': limpiar_descripcion(e.findtext('.//m:description', '', ns)),
                           'visitas': int(est.get('views') or 0) if est is not None else 0,
                           'corto': enlace is not None and '/shorts/' in (enlace.get('href') or '')})
    return salida


def ultimos_videos(channel_id, reintentos=10):
    """Últimos vídeos de un canal por su RSS público (sin cuenta ni clave). None si no se ha podido leer.

    El RSS de YouTube devuelve 503 a menudo sin motivo; insistir unas cuantas veces lo resuelve. None (y no [])
    para que quien llama distinga «no ha subido nada» de «no se ha podido mirar»."""
    url = f'https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}'
    for intento in range(reintentos):
        try:
            with urllib.request.urlopen(url, timeout=20, context=_CTX) as r:
                return parsear_rss(r.read().decode('utf-8'))
        except Exception:
            time.sleep(min(3 * (intento + 1), 20))   # cada vez espera más: en total, unos dos minutos
    return None

