"""Elección de canciones para una sesión.

Reglas (todas configurables en data/perfil.yaml):
- Solo géneros con peso en `generos_gimnasio`; el resto (lofi, reggaetón…) no entra.
- Cada hueco de la plantilla admite unos géneros. Se elige el género según su peso,
  corregido por lo que ha sonado en los últimos 30 días (si un género va por debajo de su
  objetivo, gana probabilidad).
- Dentro del género, más probabilidad para: artistas clave, artistas de tus favoritas y
  canciones de listas activas. Nunca se repite una canción en `no_repetir_dias` días ni un
  artista dos veces en la misma sesión.
- Un artista descansa `descanso_artista_dias` días después de sonar.
- Los huecos de tipo `novedad` usan las novedades verificadas del día que encajan por género; si no hay, se
  rellenan con su biblioteca y se dice: la etiqueta pasa a ser «De tu música».
- Cada canción lleva `conocida` si es de su biblioteca, para que el locutor no la presente como nueva.
- La semilla es la fecha: el mismo día y los mismos datos dan siempre la misma sesión.
"""
import datetime as dt
import random
import re
from collections import Counter

from lanzamientos import repartir

RUIDO = re.compile(r'\s*[\(\[](official|oficial|video|audio|visuali[sz]er|lyric|music video|videoclip|hq|hd)[^\)\]]*[\)\]]', re.I)


def limpiar_titulo(titulo, artistas):
    t = RUIDO.sub('', titulo or '').strip()
    m = re.match(r'^(.+?)\s+[-–—]\s+(.+)$', t)
    if m and any(a.lower() in m.group(1).lower() for a in artistas or []):
        t = m.group(2).strip()
    return t


def nombre_artistas(artistas):
    a = [x for x in artistas or [] if x]
    return ' & '.join(a[:3]) if a else ''


def _reciente(historial, fecha, dias):
    limite = fecha - dt.timedelta(days=dias)
    ids, generos = set(), Counter()
    for s in historial.get('sesiones', []):
        f = dt.date.fromisoformat(s['fecha'])
        if limite <= f < fecha:
            for c in s.get('canciones', []):
                ids.add(c['id'])
                generos[c.get('genero')] += 1
    return ids, generos


def artistas_en_descanso(historial, pool, fecha, dias):
    """Artistas (en minúsculas) que han sonado en los últimos `dias` días."""
    por_id = {c['id']: c for c in pool['canciones']}
    ids, _ = _reciente(historial, fecha, dias)
    return {a.lower() for i in ids if i in por_id for a in por_id[i].get('artistas', [])}


def es_suya(c):
    """True si la canción salió de sus listas o de su historial, no de la propia radio."""
    return c.get('origen') not in ('novedad', 'fija')


def seleccionar(perfil, pool, historial, novedades, fecha, modo, favoritas=None):
    rng = random.Random(f'{fecha.isoformat()}-{modo}')
    pesos = perfil['generos_gimnasio']
    dias = perfil.get('no_repetir_dias', 30)
    recientes, generos_previos = _reciente(historial, fecha, dias)
    total_previo = sum(generos_previos[g] for g in pesos) or 1
    clave = {a.lower() for a in perfil.get('artistas_clave', [])}
    fav = favoritas or {}
    fav_artistas = {a.lower() for a in fav.get('artistas', [])}
    fav_ids = set(fav.get('ids', []))
    activas = set(perfil.get('listas_activas', []))
    desde_activa = dt.date.fromisoformat(perfil.get('activas_desde', '2026-06-01'))

    por_genero = {}
    for c in pool['canciones']:
        if c.get('estado', 200) != 200 or c.get('genero') not in pesos or c['id'] in recientes:
            continue
        por_genero.setdefault(c['genero'], []).append(c)

    usados_ids, usados_art = set(), set()
    descansan = artistas_en_descanso(historial, pool, fecha, perfil.get('descanso_artista_dias', 0))

    def puntuacion(c):
        p = 1.0
        arts = {a.lower() for a in c.get('artistas', [])}
        if arts & clave:
            p *= 2.0
        if arts & fav_artistas:
            p *= 2.0
        if c['id'] in fav_ids:
            p *= 3.0
        if set(c.get('listas', [])) & activas:
            p *= 1.5
        if c.get('añadida') and dt.date.fromisoformat(c['añadida']) >= desde_activa:
            p *= 1.5
        return p

    def elegir_genero(admitidos):
        admitidos = [g for g in admitidos if g in pesos and por_genero.get(g)]
        if not admitidos:
            admitidos = [g for g in pesos if por_genero.get(g)]
        w = []
        for g in admitidos:
            real = generos_previos[g] / total_previo
            w.append(pesos[g] * (1 + max(0.0, pesos[g] - real) * 3))
        return rng.choices(admitidos, weights=w)[0]

    def elegir_cancion(genero, excluir=()):
        cands = [c for c in por_genero.get(genero, [])
                 if c['id'] not in usados_ids and c['id'] not in excluir
                 and not ({a.lower() for a in c.get('artistas', [])} & usados_art)]
        if not cands:
            return None
        cands = [c for c in cands if not ({a.lower() for a in c.get('artistas', [])} & descansan)] or cands
        return rng.choices(cands, weights=[puntuacion(c) for c in cands])[0]

    def item_de(c, nota, genero):
        return {'tipo': 'cancion', 'id': c['id'], 'titulo': limpiar_titulo(c.get('titulo'), c.get('artistas')),
                'artista': nombre_artistas(c.get('artistas')), 'genero': genero, 'nota': nota,
                'origen': c.get('origen', 'biblioteca'), 'conocida': es_suya(c)}

    plan = []
    huecos_nov = [h for h in perfil['plantillas'][modo] if h['tipo'] == 'novedad']
    puestas = repartir([n for n in (novedades or []) if n['id'] not in recientes], huecos_nov)
    for n in puestas.values():                     # sus artistas no se repiten en los demás huecos
        usados_ids.add(n['id'])
        usados_art.update(a.lower() for a in n.get('artistas', []))
    nov_i = -1
    for hueco in perfil['plantillas'][modo]:
        if hueco['tipo'] == 'noticias':
            plan.append(dict(hueco))
            continue
        nov_i += hueco['tipo'] == 'novedad'
        if hueco['tipo'] == 'novedad' and nov_i in puestas:
            n = puestas[nov_i]
            it = item_de(n, n.get('nota') or 'Novedad', n.get('genero'))
            it.update(origen='novedad', conocida=False, artista=n.get('artista') or it['artista'])
            plan.append(it)
            continue
        g = elegir_genero(hueco.get('generos') or list(pesos))
        c = elegir_cancion(g)
        if not c:
            continue
        usados_ids.add(c['id'])
        usados_art.update(a.lower() for a in c.get('artistas', []))
        nota = 'De tu música' if hueco['tipo'] == 'novedad' else hueco.get('nota') or 'De tus listas'
        it = item_de(c, nota, g)
        alt = elegir_cancion(g, excluir={c['id']})
        if alt:
            it['alt'] = alt['id']
            usados_ids.add(alt['id'])
        plan.append(it)
    return plan


def poner_fijas(plan, fijas):
    """Coloca canciones elegidas a mano (una sección o una petición) justo después de su bloque de noticias."""
    for f in fijas:
        i = next((k + 1 for k, p in enumerate(plan) if p['tipo'] == 'noticias' and p.get('bloque') == f.get('bloque')), None)
        if i is None or i >= len(plan) or plan[i]['tipo'] == 'noticias':
            continue
        nueva = {'tipo': 'cancion', 'id': f['id'], 'titulo': f['titulo'], 'artista': f['artista'], 'genero': f.get('genero'),
                 'nota': f.get('nota') or 'Elegida para hoy', 'origen': 'fija', 'conocida': bool(f.get('conocida'))}
        ya = next((k for k, p in enumerate(plan) if p.get('id') == f['id']), None)
        if ya is not None and ya != i:             # ya salía en otro hueco: se cambian de sitio
            plan[ya] = plan[i]
        plan[i] = nueva
        for p in plan:
            if p.get('alt') == f['id']:
                p.pop('alt')
    return plan


def reemplazar(plan, i, perfil, pool, historial, fecha, modo, favoritas, no_validos):
    """Sustituye la canción del hueco i por otra del mismo género que no esté en no_validos."""
    g = plan[i]['genero']
    usados = {p.get('id') for p in plan} | {p.get('alt') for p in plan} | set(no_validos)
    arts = {a.lower() for p in plan if p['tipo'] == 'cancion' for a in p.get('artista', '').split(' & ')}
    cands = [c for c in pool['canciones'] if c.get('genero') == g and c['id'] not in usados
             and c.get('estado', 200) == 200 and not ({a.lower() for a in c.get('artistas', [])} & arts)]
    if not cands:
        return False
    rng = random.Random(f'{fecha}-{modo}-{i}-{len(no_validos)}')
    c = rng.choice(cands)
    plan[i].update({'id': c['id'], 'titulo': limpiar_titulo(c.get('titulo'), c.get('artistas')),
                    'artista': nombre_artistas(c.get('artistas'))})
    plan[i].pop('alt', None)
    plan[i].update(origen=c.get('origen', 'biblioteca'), conocida=es_suya(c))
    if 'novedad' in plan[i].get('nota', '').lower():
        plan[i]['nota'] = 'De tu música'
    return True


def reservas(plan, perfil, pool, historial, fecha, modo, favoritas=None, n=3, excluir=()):
    """Para cada canción del plan, n candidatas del mismo género para el botón «Otra» de la web.

    Mismas reglas que la selección: nada de los últimos días, ni artistas que ya suenan en la sesión,
    y el mismo peso para artistas clave, favoritas y listas activas. Ninguna reserva se repite."""
    rng = random.Random(f'{fecha.isoformat()}-{modo}-reservas')
    pesos = perfil['generos_gimnasio']
    recientes, _ = _reciente(historial, fecha, perfil.get('no_repetir_dias', 30))
    clave = {a.lower() for a in perfil.get('artistas_clave', [])}
    fav = favoritas or {}
    fav_artistas = {a.lower() for a in fav.get('artistas', [])}
    fav_ids = set(fav.get('ids', []))
    activas = set(perfil.get('listas_activas', []))
    desde_activa = dt.date.fromisoformat(perfil.get('activas_desde', '2026-06-01'))

    def puntuacion(c):
        p = 1.0
        arts = {a.lower() for a in c.get('artistas', [])}
        p *= 2.0 if arts & clave else 1.0
        p *= 2.0 if arts & fav_artistas else 1.0
        p *= 3.0 if c['id'] in fav_ids else 1.0
        p *= 1.5 if set(c.get('listas', [])) & activas else 1.0
        if c.get('añadida') and dt.date.fromisoformat(c['añadida']) >= desde_activa:
            p *= 1.5
        return p

    usados = {x for p in plan if p['tipo'] != 'noticias' for x in (p.get('id'), p.get('alt')) if x} | set(excluir)
    arts_plan = {a.strip().lower() for p in plan if p['tipo'] != 'noticias'
                 for a in p.get('artista', '').replace(' & ', ',').split(',') if a.strip()}
    salida, arts_res = {}, set()
    descansan = artistas_en_descanso(historial, pool, fecha, perfil.get('descanso_artista_dias', 0))
    for i, p in enumerate(plan):
        if p['tipo'] == 'noticias':
            continue
        generos = [p['genero']] if p.get('genero') in pesos else list(pesos)
        cands = [c for c in pool['canciones'] if c.get('genero') in generos and c.get('estado', 200) == 200
                 and c['id'] not in usados and c['id'] not in recientes
                 and not ({a.lower() for a in c.get('artistas', [])} & (arts_plan | arts_res))]
        frescas = [c for c in cands if not ({a.lower() for a in c.get('artistas', [])} & descansan)]
        cands = frescas if len(frescas) >= n else cands
        elegidas = []
        while cands and len(elegidas) < n:
            c = rng.choices(cands, weights=[puntuacion(x) for x in cands])[0]
            cands = [x for x in cands if x['id'] != c['id']
                     and not ({a.lower() for a in x.get('artistas', [])} & {a.lower() for a in c.get('artistas', [])})]
            usados.add(c['id'])
            arts_res.update(a.lower() for a in c.get('artistas', []))
            elegidas.append({'id': c['id'], 'titulo': limpiar_titulo(c.get('titulo'), c.get('artistas')),
                             'artista': nombre_artistas(c.get('artistas'))})
        salida[i] = elegidas
    return salida

