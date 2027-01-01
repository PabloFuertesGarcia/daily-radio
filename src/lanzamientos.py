"""Lanzamientos recientes, leídos del RSS público de los canales de YouTube de sellos y artistas.

Los canales están en perfil.yaml → novedades.canales: {nombre: {id, genero, tipo: sello|artista}}.
La fecha es la de subida al canal oficial: una reedición o un vídeo de una canción vieja también sale, así que
quien elige a mano comprueba que de verdad es nueva. Lo que se coge solo (`completar`) sale únicamente de sellos.
"""
import datetime as dt
import html
import random
import re
from concurrent.futures import ThreadPoolExecutor

# Sesiones, programas, entrevistas y vídeos que no son una canción
NO_ES_CANCION = re.compile(
    r'\b(mix 20\d\d|year ?mix|mixtape|continuous mix|dj mix|house mix|minimix|best of|most rated|radio|podcast|episode|ep ?\d{2,}|edition \d+|'
    r'live (at|from|in|@)|live session|@|b2b|interview|conversation|retrospective|full album|album mix|documentary|behind the|'
    r'tour|vlog|trailer|teaser|preview|aftermovie|highlights|selections \d+|sampler|this is .* 20\d\d|24/7|moments in music|'
    r'new year|nye|party mix|closing|open air|visualiser\)? \(|lyric visuali[sz]er|remastered|anniversary)\b|♫|[Rr]ɑdio', re.I)
COLA = re.compile(r'\s*[\[\(](?:official[^\]\)]*|visuali[sz]er|lyric video|audio|house|tech house|melodic house[^\]\)]*|[^\]\)]*records[^\]\)]*|'
                  r'[A-Z]{2,}\d{2,}|affairs \d+)[\]\)]|\s*\|\s*(?:drumcode|visuali[sz]er)\s*$|\.mp4$', re.I)
SEPARA = re.compile(r'\s*(?:,|&|\bx\b|\+|\bfeat\.?|\bft\.?|\bb2b\b)\s*', re.I)


def es_cancion(titulo):
    return bool(re.search(r'\s[-–—]\s', titulo)) and not NO_ES_CANCION.search(titulo)


def partir(titulo):
    """('Artista x Otro', 'Canción') a partir del título de un vídeo «Artista x Otro - Canción [Sello]»."""
    t = COLA.sub('', html.unescape(titulo)).strip()
    artista, _, cancion = re.sub(r'\s[–—]\s', ' - ', t, count=1).partition(' - ')
    return artista.strip(), cancion.strip()


def lista_artistas(artista):
    return [a.strip() for a in SEPARA.split(artista) if a.strip()]


def buscar(perfil, pool, usados, fecha, leer):
    """Candidatas de todos los canales, de más a menos movidas. `leer(id)` da los vídeos del canal o None si falla."""
    nov = perfil.get('novedades') or {}
    canales = nov.get('canales') or {}
    limite = fecha - dt.timedelta(days=nov.get('antiguedad_max_dias', 60))
    conocidas = {c['id'] for c in pool['canciones']} | set(usados)
    suyas = {}
    for c in pool['canciones']:
        if c.get('origen') not in ('novedad', 'fija'):
            for a in c.get('artistas', []):
                suyas[a.lower()] = suyas.get(a.lower(), 0) + 1
    with ThreadPoolExecutor(6) as ex:
        leidos = dict(zip(canales, ex.map(lambda c: leer(c['id']), canales.values())))
    salida, vistos = [], set()
    for nombre, videos in leidos.items():
        for v in videos or []:
            dia = v['fecha'].date()
            if not limite <= dia <= fecha or v.get('corto') or v['id'] in conocidas or not es_cancion(v['titulo']):
                continue
            artista, titulo = partir(v['titulo'])
            clave = (artista.lower(), re.sub(r'\W*(extended|original)( mix| version)?\W*$', '', titulo.lower()))
            if not titulo or clave in vistos:
                continue
            vistos.add(clave)
            arts = lista_artistas(artista)
            salida.append({'id': v['id'], 'titulo': titulo, 'artista': artista, 'artistas': arts,
                           'genero': canales[nombre].get('genero'), 'canal': nombre, 'tipo': canales[nombre].get('tipo', 'sello'),
                           'fecha': dia.isoformat(), 'visitas': v.get('visitas', 0),
                           'al_dia': round(v.get('visitas', 0) / max(1, (fecha - dia).days)),
                           'suyas': max([suyas.get(a.lower(), 0) for a in arts] or [0])})
    salida.sort(key=lambda c: -c['al_dia'])
    return salida, [n for n, v in leidos.items() if v is None]


def etiqueta(fecha):
    """'2026-12-18' → 'Novedad · 18 dic'"""
    d = dt.date.fromisoformat(fecha)
    return f'Novedad · {d.day} ' + 'ene feb mar abr may jun jul ago sep oct nov dic'.split()[d.month - 1]


def repartir(novedades, huecos):
    """Asigna cada novedad al primer hueco libre que admite su género. Devuelve {nº de hueco: novedad}."""
    libres = list(novedades)
    puestas = {}
    for i, h in enumerate(huecos):
        n = next((x for x in libres if not h.get('generos') or x.get('genero') in h['generos']), None)
        if n:
            puestas[i] = n
            libres.remove(n)
    return puestas


def completar(elegidas, candidatas, huecos, descansan=(), pesos=None, sellos_recientes=(), semilla=''):
    """Añade candidatas hasta llenar los huecos de novedad: solo de sellos, sin repetir sello ni artista.

    El género del hueco se sortea con los pesos del perfil; dentro de él, la más escuchada al día. Los sellos de
    los últimos días solo se usan si no queda otro."""
    rng = random.Random(f'{semilla}-lanzamientos')
    elegidas = list(elegidas)
    arts = {a.lower() for n in elegidas for a in n.get('artistas', [])} | set(descansan)
    sellos = {n.get('canal') for n in elegidas}
    for i, h in enumerate(huecos):
        if i in repartir(elegidas, huecos):
            continue
        generos = [g for g in h.get('generos') or [] if (pesos or {}).get(g)]
        orden = []
        while generos:
            orden.append(generos.pop(generos.index(rng.choices(generos, weights=[pesos[g] for g in generos])[0])))
        rango = {g: k for k, g in enumerate(orden)}
        for c in sorted(candidatas, key=lambda c: (c['canal'] in sellos_recientes, rango.get(c['genero'], 99), -c['al_dia'])):
            mios = {a.lower() for a in c['artistas']}
            if c['tipo'] != 'sello' or c['canal'] in sellos or mios & arts or c['id'] in {n['id'] for n in elegidas}:
                continue
            if h.get('generos') and c['genero'] not in h['generos']:
                continue
            elegidas.append({**c, 'nota': etiqueta(c['fecha']),
                             'motivo': f'automática: {c["canal"]}, {c["fecha"]}, {c["al_dia"]} visitas al día'})
            arts |= mios
            sellos.add(c['canal'])
            break
    return elegidas
