#!/usr/bin/env python3
"""Onda Corta: herramienta de línea de comandos.

Uso típico (lo hace la tarea diaria siguiendo RUNBOOK.md):

    python3 src/radio.py modo --data ../daily-radio-data            # ¿gimnasio, camino o nada?
    # ... la tarea escribe noticias/FECHA/bloque-N.txt y novedades/FECHA.json en el repo de datos ...
    python3 src/radio.py construir --data ../daily-radio-data       # todo lo demás, con validación
    python3 src/radio.py registrar --data ../daily-radio-data --estado ok

Subcomandos sueltos: preparar, buzon, inventario, favoritas, lanzamientos, novedades, voces, seleccionar, reservas, noticias, montar, validar, cifrar,
registrar, mantenimiento. `construir` termina cifrando: en la carpeta web solo quedan sesion.enc y
audio/*.bin (la copia legible queda en .build/publicada/). `--fecha AAAA-MM-DD` vale para todos (por defecto, hoy en Madrid).
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comun  # noqa: E402
from comun import BUILD, CACHE, RAIZ_WEB, escribir_json, leer_json, leer_yaml  # noqa: E402

DIR_MUSICA = os.path.join(CACHE, 'musica')
PLAN = os.path.join(BUILD, 'plan.json')
NOV_OK = os.path.join(BUILD, 'novedades.json')
SESION = os.path.join(RAIZ_WEB, 'sesion.json')
DIR_AUDIO = os.path.join(RAIZ_WEB, 'audio')
REPO_DATOS = 'PabloFuertesGarcia/daily-radio-data'


class Datos:
    def __init__(self, raiz):
        self.raiz = os.path.abspath(raiz)
        self.perfil = leer_yaml(self.p('perfil.yaml'))
        self.pool = leer_json(self.p('canciones.json'))
        self.historial = leer_json(self.p('historial.json'), {'sesiones': []})
        self.favoritas = leer_json(self.p('favoritas.json'), {'ids': [], 'artistas': [], 'issues': []})
        pr = self.p('pronunciacion.yaml')
        self.pronunciacion = leer_yaml(pr) if os.path.exists(pr) else {}

    def p(self, *partes):
        return os.path.join(self.raiz, *partes)

    def guardar_pool(self):
        self.pool['actualizado'] = comun.hoy().isoformat()
        escribir_json(self.p('canciones.json'), self.pool)


def modo_del_dia(perfil, fecha):
    dia = comun.dia_semana(fecha)
    if dia in perfil.get('dias_gimnasio', []):
        return 'gimnasio'
    if dia in perfil.get('dias_camino', []):
        return 'camino'
    return 'nada'


def log(msg):
    print(f'· {msg}', flush=True)


# ---------------------------------------------------------------- subcomandos

def cmd_modo(a, d):
    print(modo_del_dia(d.perfil, a.fecha))


def cmd_preparar(a, d=None):
    import musica
    import voz
    if d and (d.perfil.get('voz') or {}).get('motor') in ('gemini', 'supertonic'):
        try:
            voz.cargar_supertonic()
            log('voz Supertonic lista')
        except Exception as e:                 # al generar se volverá a intentar y, si no, entra la reserva
            log(f'Supertonic no está disponible: {e}')
    voz.descargar_voz()
    log('voz de reserva lista')
    ver = os.path.join(DIR_MUSICA, 'version.txt')
    actual = open(ver).read().strip() if os.path.exists(ver) else ''
    fondo = ((d.perfil.get('voz') or {}).get('fondo') if d else None) or 'etereo'
    if actual != musica.version(fondo) or not all(os.path.exists(os.path.join(DIR_MUSICA, f'{k}.wav'))
                                           for k in ('intro', 'stinger', 'bed', 'outro')):
        musica.generar(DIR_MUSICA, fondo)
    log('música de fondo lista')


def cmd_favoritas(a, d):
    """Lee las issues 'Favoritas' que manda el botón ♡ de la web y las suma a favoritas.json."""
    r = subprocess.run(['gh', 'api', f'repos/{REPO_DATOS}/issues?state=open&per_page=100'], capture_output=True, text=True)
    if r.returncode != 0:
        log(f'no se pudieron leer las favoritas: {r.stderr.strip()[:200]}')
        return
    fav = d.favoritas
    nuevas = 0
    por_id = {c['id']: c for c in d.pool['canciones']}
    for issue in json.loads(r.stdout):
        if not issue.get('title', '').lower().startswith('favoritas') or issue['number'] in fav['issues']:
            continue
        for vid in re.findall(r'yt:([A-Za-z0-9_-]{11})', issue.get('body') or ''):
            if vid not in fav['ids']:
                fav['ids'].append(vid)
                nuevas += 1
                for art in por_id.get(vid, {}).get('artistas', []):
                    if art not in fav['artistas']:
                        fav['artistas'].append(art)
        fav['issues'].append(issue['number'])
        subprocess.run(['gh', 'api', '-X', 'PATCH', f'repos/{REPO_DATOS}/issues/{issue["number"]}', '-f', 'state=closed'],
                       capture_output=True)
    escribir_json(d.p('favoritas.json'), fav)
    log(f'favoritas nuevas: {nuevas} (total {len(fav["ids"])})')


MAX_BLOQUE = 330             # segundos: más es una charla, no un bloque


def revisar_inventario(fuentes, videos):
    """Avisos si algo de lo que llegó (vídeos, correos de X) no consta en el inventario de fuentes.md."""
    m = re.search(r'^## Inventario[^\n]*\n(.*?)(?=^## |\Z)', fuentes or '', re.S | re.M)
    if not m:
        return ['fuentes.md no tiene el apartado «Inventario»']
    lineas = [x.strip() for x in m[1].splitlines() if x.strip().startswith('- ')]
    avisos = [] if lineas else ['el inventario está vacío']
    for x in lineas:
        e = re.match(r'- \[(contado|en breve|fuera)(:\s*[^\]]+)?\]', x)
        if not e:
            avisos.append(f'sin estado: {x[:90]}')
        elif e[1] == 'fuera' and not e[2]:
            avisos.append(f'fuera sin motivo: {x[:90]}')
    return avisos + [f'falta el vídeo de {v["voz"]}: {v["titulo"][:70]} ({v["id"]})' for v in videos if v['id'] not in m[1]]


def cmd_inventario(a, d):
    """Se pasa antes de construir: comprueba que nada de lo recibido se ha quedado fuera sin decidirlo."""
    ruta = d.p('noticias', a.fecha.isoformat(), 'fuentes.md')
    texto = open(ruta, encoding='utf-8').read() if os.path.exists(ruta) else ''
    videos = leer_json(VOCES, {})
    videos = videos.get('videos', []) if videos.get('fecha') == a.fecha.isoformat() else []
    avisos = revisar_inventario(texto, videos)
    for x in avisos:
        log(f'AVISO: {x}')
    log('inventario completo' if not avisos else f'inventario: {len(avisos)} cosas por revisar')


BUZON = os.path.join(BUILD, 'buzon.json')


def mensajes_buzon(issues, contestados, dueno=REPO_DATOS.split('/')[0]):
    """Mensajes sin contestar que Pablo ha mandado desde la web, del más antiguo al más nuevo."""
    return [{'numero': x['number'], 'fecha': (x.get('created_at') or '')[:10], 'texto': (x.get('body') or '').strip()[:1000]}
            for x in sorted(issues, key=lambda x: x['number'])
            if re.match(r'buz[oó]n\b', x.get('title') or '', re.I) and x['number'] not in contestados
            and (x.get('user') or {}).get('login', '').lower() == dueno.lower()
            and 'pull_request' not in x and (x.get('body') or '').strip()]


def cmd_buzon(a, d):
    """Enseña los mensajes para Telmo. Se dan por contestados al registrar una sesión publicada."""
    r = subprocess.run(['gh', 'api', f'repos/{REPO_DATOS}/issues?state=open&per_page=100'], capture_output=True, text=True)
    if r.returncode != 0:
        escribir_json(BUZON, {'fecha': a.fecha.isoformat(), 'numeros': []})
        log(f'AVISO: no se pudo leer el buzón: {r.stderr.strip()[:200]}')
        return
    msgs = mensajes_buzon(json.loads(r.stdout), leer_json(d.p('buzon.json'), {'contestados': []})['contestados'])
    escribir_json(BUZON, {'fecha': a.fecha.isoformat(), 'numeros': [m['numero'] for m in msgs]})
    log(f'buzón: {len(msgs)} mensajes nuevos')
    for m in msgs:
        print(f"--- mensaje {m['numero']} ({m['fecha']})\n{m['texto']}", flush=True)


def cerrar_buzon(a, d):
    """Apunta como contestados los mensajes leídos hoy y cierra sus issues."""
    leidos = leer_json(BUZON, {})
    if leidos.get('fecha') != a.fecha.isoformat() or not leidos.get('numeros'):
        return
    hechos = leer_json(d.p('buzon.json'), {'contestados': []})
    hechos['contestados'] = sorted({*hechos['contestados'], *leidos['numeros']})
    escribir_json(d.p('buzon.json'), hechos)       # aunque no se pudiera cerrar la issue, no se contesta dos veces
    for n in leidos['numeros']:
        subprocess.run(['gh', 'api', '-X', 'PATCH', f'repos/{REPO_DATOS}/issues/{n}', '-f', 'state=closed'], capture_output=True)
    log(f'buzón: {len(leidos["numeros"])} mensajes contestados')


def leer_fijas(a, d):
    """fijas/FECHA.json: canciones que tienen que sonar tras un bloque. Solo las que se pueden reproducir."""
    import youtube
    lista = [f for f in leer_json(d.p('fijas', f'{a.fecha}.json'), []) if re.fullmatch(r'[A-Za-z0-9_-]{11}', f.get('id', ''))]
    if not lista:
        return []
    info = youtube.consultar_varios([f['id'] for f in lista])
    ok, conocidas = [], {c['id'] for c in d.pool['canciones']}
    for f in lista:
        if not youtube.disponible(info.get(f['id'], {})):
            log(f'AVISO: la canción fija del bloque {f.get("bloque")} no se puede reproducir: {f["artista"]} – {f["titulo"]}. '
                'Busca otro vídeo o quita la sección del guion')
            continue
        ok.append(f)
        if f['id'] not in conocidas:
            d.pool['canciones'].append({'id': f['id'], 'titulo': f['titulo'], 'artistas': f.get('artistas') or [f['artista']],
                                        'genero': f.get('genero') or 'sin_clasificar', 'listas': [],
                                        'añadida': a.fecha.isoformat(), 'estado': 200, 'origen': 'fija'})
            d.guardar_pool()
    return ok


def buscar_lanzamientos(a, d):
    """Candidatas recientes de los canales del perfil, sin las que ya tiene o ya han sonado."""
    import glob
    import lanzamientos
    import youtube
    usados = {n['id'] for f in glob.glob(d.p('novedades', '*.json')) if not f.endswith(f'{a.fecha}.json') for n in leer_json(f, [])}
    lista, fallan = lanzamientos.buscar(d.perfil, d.pool, usados, a.fecha, lambda c: youtube.ultimos_videos(c, reintentos=5))
    if fallan:
        log(f'AVISO: canales sin leer: {", ".join(fallan)}')
    return lista


def cmd_lanzamientos(a, d):
    """Lista lo último de sus sellos y artistas: género, fecha, visitas al día y si ya tiene algo de ese artista."""
    import seleccion
    descansan = seleccion.artistas_en_descanso(d.historial, d.pool, a.fecha, d.perfil.get('descanso_artista_dias', 0))
    lista = buscar_lanzamientos(a, d)
    for c in lista:
        quien = f'tiene {c["suyas"]} suyas' if c['suyas'] else 'artista nuevo'
        pausa = ' · DESCANSA' if {x.lower() for x in c['artistas']} & descansan else ''
        print(f'{c["id"]}  {c["fecha"]}  {c["genero"] or "?":10s} {c["al_dia"]:>6}/día  {c["canal"]}: {c["artista"]} – {c["titulo"]}  ({quien}{pausa})')
    log(f'{len(lista)} lanzamientos de los últimos {d.perfil["novedades"].get("antiguedad_max_dias", 60)} días')


def completar_novedades(a, d, lista):
    """Quita las novedades viejas o de artistas que descansan y rellena los huecos libres con lanzamientos de sus sellos."""
    import lanzamientos
    import seleccion
    modo = a.modo or modo_del_dia(d.perfil, a.fecha)
    huecos = [h for h in d.perfil['plantillas'].get(modo, []) if h['tipo'] == 'novedad']
    limite = a.fecha - dt.timedelta(days=d.perfil['novedades'].get('antiguedad_max_dias', 60))
    descansan = seleccion.artistas_en_descanso(d.historial, d.pool, a.fecha, d.perfil.get('descanso_artista_dias', 0))
    buenas = []
    for n in lista:
        n.setdefault('artistas', lanzamientos.lista_artistas(n.get('artista', '')))
        if not n.get('fecha'):
            log(f'AVISO: novedad sin «fecha» de publicación, no se usa: {n.get("titulo")}')
        elif dt.date.fromisoformat(n['fecha']) < limite:
            log(f'AVISO: no es novedad, salió el {n["fecha"]}: {n.get("titulo")}')
        else:
            buenas.append({**n, 'nota': n.get('nota') or lanzamientos.etiqueta(n['fecha'])})
    if len(lanzamientos.repartir(buenas, huecos)) < len(huecos) and (d.perfil['novedades'].get('canales')):
        antes = len(buenas)
        ultimos = [leer_json(d.p('novedades', f'{a.fecha - dt.timedelta(days=k)}.json'), []) for k in (1, 2)]
        buenas = lanzamientos.completar(buenas, buscar_lanzamientos(a, d), huecos, descansan, d.perfil['generos_gimnasio'],
                                        {n.get('canal') for dia in ultimos for n in dia}, a.fecha.isoformat())
        for n in buenas[antes:]:
            log(f'novedad automática: {n["artista"]} – {n["titulo"]} ({n["canal"]}, {n["fecha"]}, {n["genero"]})')
    return buenas


def cmd_novedades(a, d):
    """Verifica data/novedades/FECHA.json (lo escribe la tarea) y añade las válidas a la bolsa."""
    import youtube
    ruta = d.p('novedades', f'{a.fecha}.json')
    lista = completar_novedades(a, d, leer_json(ruta, []))
    if not lista:
        log('no hay novedades para hoy')
        escribir_json(NOV_OK, [])
        return
    escribir_json(ruta, lista)
    info = youtube.consultar_varios([n['id'] for n in lista])
    pesos = d.perfil['generos_gimnasio']
    ok, por_id = [], {c['id']: c for c in d.pool['canciones']}
    for n in lista:
        i = info.get(n['id'], {})
        if not youtube.disponible(i):
            log(f'novedad descartada ({i.get("estado")}): {n.get("titulo")} [{n["id"]}]')
            continue
        if n.get('genero') not in pesos:
            log(f'novedad descartada (género {n.get("genero")} fuera del gimnasio): {n.get("titulo")}')
            continue
        n.setdefault('artistas', [x.strip() for x in re.split(r'\s*(?:,|&| x )\s*', n.get('artista', '')) if x.strip()])
        ok.append(n)
        if n['id'] not in por_id:
            d.pool['canciones'].append({'id': n['id'], 'titulo': n.get('titulo') or i.get('titulo'),
                                        'artistas': n['artistas'], 'genero': n['genero'], 'listas': [],
                                        'añadida': a.fecha.isoformat(), 'estado': 200, 'origen': 'novedad'})
    d.guardar_pool()
    escribir_json(NOV_OK, ok)
    log(f'novedades válidas: {len(ok)} de {len(lista)}')


def cmd_seleccionar(a, d):
    import seleccion
    import youtube
    modo = a.modo or modo_del_dia(d.perfil, a.fecha)
    if modo == 'nada':
        escribir_json(PLAN, {'fecha': a.fecha.isoformat(), 'modo': modo, 'items': []})
        log('hoy no hay sesión')
        return
    novedades = leer_json(NOV_OK, [])
    plan = seleccion.seleccionar(d.perfil, d.pool, d.historial, novedades, a.fecha, modo, d.favoritas)
    plan = seleccion.poner_fijas(plan, leer_fijas(a, d))
    # Comprobar que todo se puede reproducir; sustituir lo que no
    malos = set()
    estado_pool = {c['id']: c for c in d.pool['canciones']}
    for _ in range(5):
        ids = [x for p in plan if p['tipo'] != 'noticias' for x in (p['id'], p.get('alt')) if x]
        info = youtube.consultar_varios([i for i in ids if i not in malos])
        cambios = False
        for i, p in enumerate(plan):
            if p['tipo'] == 'noticias':
                continue
            if p.get('alt') and not youtube.disponible(info.get(p['alt'], {'estado': 200})):
                malos.add(p.pop('alt'))
            if not youtube.disponible(info.get(p['id'], {'estado': 200})):
                malos.add(p['id'])
                if p['id'] in estado_pool:
                    estado_pool[p['id']]['estado'] = info[p['id']]['estado']
                cambios = seleccion.reemplazar(plan, i, d.perfil, d.pool, d.historial, a.fecha, modo, d.favoritas, malos) or cambios
        if not cambios:
            break
    plan = [p for p in plan if p['tipo'] == 'noticias' or p['id'] not in malos]
    if malos:
        d.guardar_pool()
        log(f'{len(malos)} vídeos no disponibles marcados en la bolsa')
    plan = anadir_reservas(plan, d, a.fecha, modo)
    escribir_json(PLAN, {'fecha': a.fecha.isoformat(), 'modo': modo, 'items': plan})
    for p in plan:
        log(f"{p['tipo']:9s} {p.get('bloque', '')}{p.get('genero', '') or ''}  {p.get('artista', '')} – {p.get('titulo', '')}"
            + ('' if p['tipo'] == 'noticias' else f"  [{de_quien_es(p, d, novedades)}]"))


def de_quien_es(p, d, novedades):
    """Para el locutor: si la canción ya es suya o es un descubrimiento, y qué tiene de ese artista."""
    import seleccion
    c = next((x for x in d.pool['canciones'] if x['id'] == p['id']), {})
    arts = {x.lower() for x in c.get('artistas', [])}
    suyas = sum(1 for x in d.pool['canciones'] if x['id'] != p['id'] and seleccion.es_suya(x)
                and arts & {y.lower() for y in x.get('artistas', [])})
    otras = f'tiene {suyas} más de este artista' if suyas else 'no tiene nada más de este artista'
    n = next((x for x in novedades or [] if x['id'] == p['id']), None)
    if n:
        return f'NUEVA · publicada el {n.get("fecha", "?")}{" en " + n["canal"] if n.get("canal") else ""} · {otras}'
    if c and seleccion.es_suya(c):
        listas = f' · en su lista «{c["listas"][0]}»' if c.get('listas') else ''
        return f'YA LA TIENE{listas} · {otras}'
    return f'LA TRAJO LA RADIO · {otras}'


RESERVAS_POR_CANCION = 3


def anadir_reservas(plan, d, fecha, modo):
    """Añade a cada canción del plan sus reservas para el botón «Otra», ya comprobadas en YouTube."""
    import seleccion
    import youtube
    malos = set()
    for _ in range(3):
        res = seleccion.reservas(plan, d.perfil, d.pool, d.historial, fecha, modo, d.favoritas,
                                 n=RESERVAS_POR_CANCION + 1, excluir=malos)
        info = youtube.consultar_varios([r['id'] for lst in res.values() for r in lst])
        nuevos = {r['id'] for lst in res.values() for r in lst
                  if not youtube.disponible(info.get(r['id'], {'estado': 200}))}
        if not nuevos:
            break
        malos |= nuevos
    for i, lst in res.items():
        plan[i]['reservas'] = [r for r in lst if r['id'] not in malos][:RESERVAS_POR_CANCION]
    total = sum(len(p.get('reservas', [])) for p in plan)
    log(f'reservas para «Otra»: {total}' + (f' ({len(malos)} descartadas por no estar disponibles)' if malos else ''))
    return plan


def cmd_reservas(a, d):
    """Añade reservas a un plan ya hecho sin cambiar sus canciones."""
    plan = leer_json(PLAN)
    plan['items'] = anadir_reservas(plan['items'], d, dt.date.fromisoformat(plan['fecha']), plan['modo'])
    escribir_json(PLAN, plan)


def contexto_bloques(items):
    """Para cada bloque de noticias del plan: qué música lleva al entrar y al salir."""
    ctx = []
    for i, it in enumerate(items):
        if it['tipo'] != 'noticias':
            continue
        sig = items[i + 1] if i + 1 < len(items) else None
        ctx.append({'entrada': 'sintonia' if i == 0 else 'dial' if items[i - 1]['tipo'] == 'noticias' else 'nada',
                    'salida': 'cierre' if sig is None else ('nada' if sig['tipo'] == 'noticias' else 'cancion')})
    return ctx


def con_tu_dia(items, hay_guion):
    """Pone (o quita) el bloque de apertura «Tu día», que es el bloque 0. Sin guion, la sesión sale sin él."""
    items = [p for p in items if not (p['tipo'] == 'noticias' and p.get('bloque') == 0)]
    return ([{'tipo': 'noticias', 'bloque': 0, 'titulo': 'Tu día'}] if hay_guion else []) + items


def leer_clave_gemini(d):
    """Clave gratuita de Google AI Studio que Pablo guarda en `gemini.txt`. None si no está."""
    try:
        with open(d.p('gemini.txt'), encoding='utf-8') as f:
            return f.read().strip() or None
    except FileNotFoundError:
        return None


def cmd_noticias(a, d):
    import voz
    plan = leer_json(PLAN)
    carpeta = d.p('noticias', a.fecha.isoformat())
    activo = (d.perfil.get('noticias', {}).get('tu_dia') or {}).get('activo', False)
    plan['items'] = con_tu_dia(plan['items'], activo and os.path.exists(os.path.join(carpeta, 'dia.txt')))
    escribir_json(PLAN, plan)
    if activo and plan['items'][0].get('bloque') != 0:
        log('sin «Tu día»: falta dia.txt')
    bloques = [p['bloque'] for p in plan['items'] if p['tipo'] == 'noticias']
    textos = []
    for b in bloques:
        ruta = os.path.join(carpeta, f'bloque-{b}.txt' if b else 'dia.txt')
        if not os.path.exists(ruta):
            raise SystemExit(f'Falta el guion {ruta}')
        textos.append(open(ruta, encoding='utf-8').read().strip())
    for f in os.listdir(DIR_AUDIO) if os.path.isdir(DIR_AUDIO) else []:
        if f.startswith('noticias-') and f.endswith('.mp3'):
            os.remove(os.path.join(DIR_AUDIO, f))
    estilo = dict(d.perfil.get('voz') or {})
    if estilo.get('indicativo'):
        estilo['indicativo'] = d.p(estilo['indicativo'])
    rutas, pies = voz.montar_bloques(textos, DIR_MUSICA, DIR_AUDIO, d.pronunciacion, estilo,
                                     contexto_bloques(plan['items']), leer_clave_gemini(d))
    por_bloque = dict(zip(bloques, pies))
    for p in plan['items']:
        p.pop('pie', None)
        if p['tipo'] == 'noticias' and por_bloque[p['bloque']]:
            p['pie'] = por_bloque[p['bloque']]
    escribir_json(PLAN, plan)
    for ruta, b in zip(rutas, bloques):        # montar_bloques numera por orden; aquí, por número de bloque
        os.replace(ruta, os.path.join(DIR_AUDIO, f'noticias-{b}.mp3'))
    log(f'{len(rutas)} bloques de noticias generados')


def para_ver(fecha):
    """Vídeos nuevos de sus voces para el apartado «Para ver luego» de la web (solo los de esta sesión)."""
    v = leer_json(VOCES, {})
    if v.get('fecha') != fecha or not v.get('videos'):
        return {}
    return {'para_ver': [{k: x[k] for k in ('voz', 'id', 'titulo', 'fecha')} for x in v['videos']]}


def config_web(perfil):
    """Ajustes que viajan cifrados dentro de sesion.json (no se publican en claro)."""
    yt = (perfil or {}).get('youtube') or {}
    if yt.get('activo') is False:
        return {}
    cid = str(yt.get('client_id') or '').strip()
    if not re.fullmatch(r'[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com', cid):
        return {}
    cfg = {'client_id': cid}
    if yt.get('lista'):
        cfg['lista'] = str(yt['lista']).strip()
    return {'youtube': cfg}


def cmd_montar(a, d=None):
    plan = leer_json(PLAN)
    titulos = (d.perfil.get('noticias', {}).get('titulos_bloques', []) if d else [])
    items = []
    for p in plan['items']:
        if p['tipo'] == 'noticias':
            b = p['bloque']
            items.append({'tipo': 'noticias', 'src': f'audio/noticias-{b}.mp3',
                          'titulo': p.get('titulo') or (titulos[b - 1] if b <= len(titulos) else f'Noticias {b}'),
                          **({'pie': p['pie']} if p.get('pie') else {})})
        else:
            items.append({k: p[k] for k in ('tipo', 'id', 'alt', 'titulo', 'artista', 'nota', 'reservas') if p.get(k)})
    fecha = dt.date.fromisoformat(plan['fecha'])
    escribir_json(SESION, {'fecha': plan['fecha'], 'modo': plan['modo'],
                           'titulo': comun.titulo_sesion(fecha), 'items': items,
                           **config_web(d.perfil if d else None), **para_ver(plan['fecha'])})
    log(f'sesion.json escrito con {len(items)} elementos')


def validar_sesion(ruta_sesion=SESION, comprobar_audio=True):
    import voz
    errores = []
    s = leer_json(ruta_sesion)
    if not s:
        return ['no existe sesion.json']
    for k in ('fecha', 'titulo', 'items'):
        if k not in s:
            errores.append(f'falta el campo {k}')
    items = s.get('items', [])
    if not items and s.get('modo') != 'nada':
        errores.append('la sesión está vacía')
    for i, it in enumerate(items):
        if it.get('tipo') == 'noticias':
            ruta = os.path.join(os.path.dirname(ruta_sesion), it.get('src', ''))
            if not os.path.exists(ruta):
                errores.append(f'item {i}: falta el audio {it.get("src")}')
            elif comprobar_audio:
                lufs, dur = voz.loudness(ruta), voz.duracion(ruta)
                if lufs is None or not -16.5 <= lufs <= -11.5:
                    errores.append(f'item {i}: volumen fuera de rango ({lufs} LUFS)')
                if 'pie' in it and not 0 < it['pie'] < dur:
                    errores.append(f'item {i}: la canción entraría fuera del audio ({it["pie"]} s)')
                if 'pie' in it and dur - it['pie'] > voz.SECCION_MAX + 3:
                    errores.append(f'item {i}: la voz tapa la canción {dur - it["pie"]:.0f} s')
                if not 15 <= dur <= MAX_BLOQUE:
                    errores.append(f'item {i}: duración rara ({dur:.0f} s)')
        elif it.get('tipo') == 'cancion':
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}', it.get('id', '')):
                errores.append(f'item {i}: id de vídeo no válido')
            for r in it.get('reservas', []):
                if not re.fullmatch(r'[A-Za-z0-9_-]{11}', r.get('id', '')):
                    errores.append(f'item {i}: reserva con id no válido')
        else:
            errores.append(f'item {i}: tipo desconocido')
    for x in s.get('para_ver', []):
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', x.get('id', '')):
            errores.append('para_ver: id de vídeo no válido')
    return errores


def cmd_validar(a, d=None):
    errores = validar_sesion()
    if errores:
        for e in errores:
            print('✗', e)
        raise SystemExit(1)
    log('validación correcta')


def cmd_cifrar(a, d):
    """Cifra sesion.json y audio/*.mp3 → sesion.enc y audio/*.bin, y borra los originales.

    Lo que queda en la carpeta web es lo único que se puede publicar. Una copia sin cifrar queda en
    .build/publicada/ (no se versiona) para revisarla o validarla.
    """
    import shutil
    import cifrado
    clave = cifrado.clave_publicacion(d.p())
    copia = os.path.join(BUILD, 'publicada')
    shutil.rmtree(copia, ignore_errors=True)
    os.makedirs(os.path.join(copia, 'audio'), exist_ok=True)
    sesion = leer_json(SESION)
    for it in sesion['items']:
        if it['tipo'] == 'noticias' and it['src'].endswith('.mp3'):
            mp3 = os.path.join(RAIZ_WEB, it['src'])
            shutil.copy(mp3, os.path.join(copia, it['src']))
            binario = it['src'][:-4] + '.bin'
            with open(mp3, 'rb') as f, open(os.path.join(RAIZ_WEB, binario), 'wb') as g:
                g.write(cifrado.cifrar(clave, f.read()))
            it['src'] = binario
    shutil.copy(SESION, os.path.join(copia, 'sesion.json'))
    with open(os.path.join(RAIZ_WEB, 'sesion.enc'), 'wb') as g:
        g.write(cifrado.cifrar(clave, json.dumps(sesion, ensure_ascii=False).encode()))
    # Nada sin cifrar en la carpeta web
    os.remove(SESION)
    for f in os.listdir(DIR_AUDIO):
        if f.endswith('.mp3'):
            os.remove(os.path.join(DIR_AUDIO, f))
    usados = {os.path.basename(it['src']) for it in sesion['items'] if it['tipo'] == 'noticias'}
    for f in os.listdir(DIR_AUDIO):
        if f.endswith('.bin') and f not in usados:
            os.remove(os.path.join(DIR_AUDIO, f))
    log(f'sesión cifrada: sesion.enc + {len(usados)} audios .bin')


VOCES = os.path.join(BUILD, 'voces.json')


def cmd_voces(a, d):
    """Vídeos nuevos (últimos días) de las voces que sigue Pablo, para el «Para ver luego» y las noticias."""
    import youtube
    voces = d.perfil.get('voces') or []
    dias = (d.perfil.get('voces_opciones') or {}).get('dias', 3)
    max_voz = (d.perfil.get('voces_opciones') or {}).get('max_por_voz', 2)
    corte = dt.datetime.combine(a.fecha, dt.time(6, 0), tzinfo=comun.TZ) - dt.timedelta(days=dias)
    antes = leer_json(VOCES, {})
    antes = antes.get('videos', []) if antes.get('fecha') == a.fecha.isoformat() else []
    nuevos, sin_leer = [], []
    for v in voces:
        for canal in v.get('youtube') or []:
            videos = youtube.ultimos_videos(canal)
            if videos is None:
                sin_leer.append(v['nombre'])
                nuevos += [x for x in antes if x['voz'] == v['nombre'] and x not in nuevos]   # lo ya leído hoy no se pierde
                continue
            recientes = [x for x in videos if x['fecha'] >= corte]
            for x in sorted(recientes, key=lambda x: x['fecha'], reverse=True)[:max_voz]:
                if x['id']:
                    nuevos.append({'voz': v['nombre'], 'id': x['id'], 'titulo': x['titulo'],
                                   'fecha': x['fecha'].astimezone(comun.TZ).date().isoformat(),
                                   'descripcion': x.get('descripcion', '')})
    nuevos.sort(key=lambda x: x['fecha'], reverse=True)
    escribir_json(VOCES, {'fecha': a.fecha.isoformat(), 'videos': nuevos[:6]})
    log(f'voces: {len(nuevos)} vídeos nuevos' + ''.join(f'\n  · {x["voz"]}: {x["titulo"]} ({x["fecha"]})\n    {x.get("descripcion") or "(sin descripción)"}'
                                                      for x in nuevos[:6]))
    if sin_leer:
        log(f'AVISO: no se ha podido leer el canal de {", ".join(sin_leer)}; repite «voces» en un par de minutos')


def cmd_construir(a, d):
    cmd_preparar(a, d)
    cmd_favoritas(a, d)
    cmd_novedades(a, d)
    try:
        cmd_voces(a, d)
    except Exception as e:                     # las voces son un extra: si fallan, la sesión sigue
        log(f'voces: no se pudieron consultar ({e})')
    d.pool = leer_json(d.p('canciones.json'))
    cmd_seleccionar(a, d)
    plan = leer_json(PLAN)
    if plan['modo'] == 'nada':
        return
    try:
        cmd_noticias(a, d)
    except SystemExit as e:
        if not a.sin_noticias_ok:
            raise
        log(f'sin noticias ({e}); la sesión saldrá solo con música')
        plan['items'] = [p for p in plan['items'] if p['tipo'] != 'noticias']
        escribir_json(PLAN, plan)
    cmd_montar(a, d)
    cmd_validar(a, d)
    cmd_cifrar(a, d)


def _git(*args, cwd, entorno=None):
    r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **(entorno or {})})
    if r.returncode:
        raise SystemExit(f'git {args[0]} ha fallado: {(r.stderr or r.stdout).strip()[-400:]}')
    return r.stdout.strip()


FICHEROS_SESION = ('sesion.enc', 'audio')


def publicar(raiz, fecha):
    """Publica la sesión del día y borra del historial público las anteriores. El historial del código se conserva.

    Trabaja en un clon temporal: quita sesion.enc y audio/ de todos los commits, añade un único commit con la sesión
    de hoy y sube con --force-with-lease (si alguien ha subido algo entretanto, no lo pisa: falla)."""
    import shutil
    import tempfile
    if not os.path.exists(os.path.join(raiz, 'sesion.enc')):
        raise SystemExit('no hay sesion.enc: ejecuta antes construir')
    claros = [f for f in os.listdir(os.path.join(raiz, 'audio')) if not f.endswith('.bin')]
    if claros or os.path.exists(os.path.join(raiz, 'sesion.json')):
        raise SystemExit('hay ficheros sin cifrar en la carpeta web: ejecuta antes cifrar')
    cambios = [x.split(maxsplit=1)[1] for x in _git('status', '--porcelain', cwd=raiz).splitlines()]
    sucio = [x for x in cambios if not x.startswith(('sesion.enc', 'audio/'))]
    if sucio:
        raise SystemExit('hay cambios de código sin commit: ' + ', '.join(sucio))
    if _git('rev-parse', '--is-shallow-repository', cwd=raiz) == 'true':
        _git('fetch', '-q', '--unshallow', 'origin', cwd=raiz)
    _git('fetch', '-q', 'origin', '+main:refs/remotes/origin/main', cwd=raiz)   # explícito: un clon puede no seguir la rama
    remoto = _git('rev-parse', 'origin/main', cwd=raiz)
    if subprocess.run(['git', 'merge-base', '--is-ancestor', remoto, 'HEAD'], cwd=raiz).returncode:
        raise SystemExit('el repositorio remoto tiene cambios que no están aquí: haz git pull antes')
    url = _git('remote', 'get-url', 'origin', cwd=raiz)
    autor = ['-c', 'user.name=Radio Gym', '-c', 'user.email=noreply@anthropic.com']
    with tempfile.TemporaryDirectory() as tmp:
        clon = os.path.join(tmp, 'web')
        _git('clone', '-q', '--no-local', '--single-branch', raiz, clon, cwd=tmp)
        _git(*autor, 'filter-branch', '-f', '--prune-empty', '--index-filter',
             'git rm -r -q --cached --ignore-unmatch ' + ' '.join(FICHEROS_SESION), 'HEAD', cwd=clon,
             entorno={'FILTER_BRANCH_SQUELCH_WARNING': '1'})
        shutil.rmtree(os.path.join(clon, 'audio'), ignore_errors=True)
        shutil.copy(os.path.join(raiz, 'sesion.enc'), clon)
        shutil.copytree(os.path.join(raiz, 'audio'), os.path.join(clon, 'audio'))
        _git('add', '-A', *FICHEROS_SESION, cwd=clon)
        _git(*autor, 'commit', '-q', '-m', f'Sesión {fecha}', cwd=clon)
        n = len(_git('log', '--format=%h', '--', *FICHEROS_SESION, cwd=clon).splitlines())
        if n != 1:
            raise SystemExit(f'esperaba una sola sesión en el historial y hay {n}: no se sube nada')
        _git('push', '-q', f'--force-with-lease=main:{remoto}', url, 'HEAD:main', cwd=clon)
    _git('fetch', '-q', 'origin', '+main:refs/remotes/origin/main', cwd=raiz)
    _git('reset', '-q', '--mixed', 'origin/main', cwd=raiz)
    return _git('rev-parse', '--short', 'HEAD', cwd=raiz)


def cmd_publicar(a, d):
    log(f'publicada en {publicar(RAIZ_WEB, a.fecha.isoformat())}: solo queda la sesión de hoy en el historial')


ENLACE = """# Enlace personal de Onda Corta

**No lo compartas.** Para abrir la radio hacen falta este enlace **y** tu contraseña (`contrasena.txt`).

https://pablofuertesgarcia.github.io/daily-radio/#k={clave}

- Ábrelo una vez en cada navegador o dispositivo y escribe la contraseña. Después la web se abre sola.
- Para cambiar la contraseña, edita `contrasena.txt`: la siguiente sesión ya la pide.
- Si se filtra el enlace, se genera otro con `python3 src/radio.py activar-contrasena` (ver MANTENIMIENTO.md).
"""


def cmd_activar_contrasena(a, d):
    """Clave nueva + contraseña: el enlace anterior deja de abrir las sesiones nuevas. Vuelve a cifrar la de hoy."""
    import shutil
    import cifrado
    try:
        cifrado.leer_contrasena(d.p())
    except ValueError as e:
        raise SystemExit(f'No se activa: {e}')
    copia = os.path.join(BUILD, 'publicada')
    if not os.path.exists(os.path.join(copia, 'sesion.json')):
        raise SystemExit('No se activa: no hay sesión en .build/publicada para volver a cifrarla (ejecuta construir)')
    clave = cifrado.nueva_clave()
    with open(d.p('clave.txt'), 'w', encoding='utf-8') as f:
        f.write(clave + '\n')
    with open(d.p('ENLACE.md'), 'w', encoding='utf-8') as f:
        f.write(ENLACE.format(clave=clave))
    escribir_json(d.p('acceso.json'), {'contrasena': True, 'desde': a.fecha.isoformat()})
    shutil.copy(os.path.join(copia, 'sesion.json'), SESION)
    os.makedirs(DIR_AUDIO, exist_ok=True)
    for f in os.listdir(os.path.join(copia, 'audio')):
        shutil.copy(os.path.join(copia, 'audio', f), DIR_AUDIO)
    cmd_cifrar(a, d)
    log('contraseña activada y clave nueva: el enlace está en ENLACE.md del repo de datos')


def cmd_registrar(a, d):
    plan = leer_json(PLAN, {'items': [], 'modo': '?'})
    if a.estado in ('ok', 'parcial') and plan.get('items'):
        d.historial['sesiones'] = [s for s in d.historial['sesiones'] if s['fecha'] != a.fecha.isoformat()]
        d.historial['sesiones'].append({
            'fecha': a.fecha.isoformat(), 'modo': plan['modo'],
            'canciones': [{'id': p['id'], 'genero': p.get('genero'), 'origen': p.get('origen')}
                          for p in plan['items'] if p['tipo'] == 'cancion'],
            'noticias': sum(1 for p in plan['items'] if p['tipo'] == 'noticias')})
        d.historial['sesiones'] = d.historial['sesiones'][-400:]
        escribir_json(d.p('historial.json'), d.historial)
        cerrar_buzon(a, d)
    linea = {'fecha': a.fecha.isoformat(), 'hora': dt.datetime.now(comun.TZ).strftime('%H:%M'),
             'estado': a.estado, 'modo': plan.get('modo'), 'nota': a.nota or ''}
    with open(d.p('ejecuciones.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps(linea, ensure_ascii=False) + '\n')
    log(f'registrado: {linea}')


def cmd_mantenimiento(a, d):
    """Revisión mensual: revisa la bolsa entera y escribe un informe en informes/AAAA-MM.md."""
    import youtube
    info = youtube.consultar_varios([c['id'] for c in d.pool['canciones']])
    caidas = 0
    for c in d.pool['canciones']:
        e = info.get(c['id'], {}).get('estado', -1)
        if e != -1:
            if c.get('estado', 200) == 200 and e != 200:
                caidas += 1
            c['estado'] = e
    d.guardar_pool()
    desde = a.fecha - dt.timedelta(days=30)
    ses = [s for s in d.historial['sesiones'] if dt.date.fromisoformat(s['fecha']) >= desde]
    gen = Counter(c.get('genero') for s in ses for c in s['canciones'])
    tot = sum(gen.values()) or 1
    por_id = {c['id']: c for c in d.pool['canciones']}
    arts = Counter(a_ for s in ses for c in s['canciones'] for a_ in por_id.get(c['id'], {}).get('artistas', []))
    eje = [json.loads(l) for l in open(d.p('ejecuciones.jsonl'), encoding='utf-8')] if os.path.exists(d.p('ejecuciones.jsonl')) else []
    eje = [e for e in eje if dt.date.fromisoformat(e['fecha']) >= desde]
    pesos = d.perfil['generos_gimnasio']
    lineas = [f'# Informe de mantenimiento · {a.fecha:%Y-%m}', '',
              f'- Sesiones en los últimos 30 días: {len(ses)}',
              f'- Ejecuciones: {Counter(e["estado"] for e in eje)}',
              f'- Canciones en la bolsa: {len(d.pool["canciones"])} · disponibles: {sum(1 for c in d.pool["canciones"] if c.get("estado", 200) == 200)} · caídas este mes: {caidas}',
              f'- Favoritas acumuladas: {len(d.favoritas["ids"])}', '', '## Reparto real frente al objetivo', '',
              '| Género | Objetivo | Real |', '|---|---|---|']
    for g, w in pesos.items():
        lineas.append(f'| {g} | {w:.0%} | {gen[g] / tot:.0%} |')
    lineas += ['', '## Artistas que más han sonado', '', ', '.join(f'{k} ({v})' for k, v in arts.most_common(15)), '']
    os.makedirs(d.p('informes'), exist_ok=True)
    ruta = d.p('informes', f'{a.fecha:%Y-%m}.md')
    open(ruta, 'w', encoding='utf-8').write('\n'.join(lineas))
    print('\n'.join(lineas))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('comando', choices=['modo', 'preparar', 'buzon', 'inventario', 'favoritas', 'lanzamientos', 'novedades', 'voces', 'seleccionar', 'noticias',
                                        'reservas', 'montar', 'validar', 'cifrar', 'construir', 'publicar', 'activar-contrasena', 'registrar', 'mantenimiento'])
    ap.add_argument('--data', default=os.path.join(os.path.dirname(RAIZ_WEB), 'daily-radio-data'))
    ap.add_argument('--fecha', type=comun.parse_fecha, default=comun.hoy())
    ap.add_argument('--modo', choices=['gimnasio', 'camino', 'nada'])
    ap.add_argument('--estado', choices=['ok', 'parcial', 'fallo'], default='ok')
    ap.add_argument('--nota')
    ap.add_argument('--sin-noticias-ok', action='store_true', help='si faltan guiones, publicar solo música')
    a = ap.parse_args()
    necesita_datos = a.comando not in ('preparar', 'validar')
    d = Datos(a.data) if necesita_datos or os.path.exists(a.data) else None
    globals()[f"cmd_{a.comando.replace('-', '_')}"](a, d)


if __name__ == '__main__':
    main()
