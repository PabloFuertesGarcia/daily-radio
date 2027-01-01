"""Pruebas rápidas sin red. Ejecutar: python3 -m unittest discover -s tests -v"""
import datetime as dt
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
import radio  # noqa: E402
import seleccion  # noqa: E402
from radio import con_tu_dia, config_web, contexto_bloques, modo_del_dia, validar_sesion  # noqa: E402

PERFIL = {
    'dias_gimnasio': ['lunes', 'miercoles', 'viernes'], 'dias_camino': ['martes', 'jueves'],
    'generos_gimnasio': {'tech_house': 0.5, 'melodico': 0.5},
    'artistas_clave': ['CamelPhat'], 'listas_activas': [], 'no_repetir_dias': 30,
    'plantillas': {'gimnasio': [
        {'tipo': 'noticias', 'bloque': 1, 'titulo': 'A'},
        {'tipo': 'cancion', 'generos': ['melodico']},
        {'tipo': 'novedad', 'generos': ['tech_house']},
        {'tipo': 'cancion', 'generos': ['tech_house']},
        {'tipo': 'cancion', 'generos': ['tech_house', 'melodico']},
    ]},
}


def pool():
    canciones = []
    for g in ('tech_house', 'melodico', 'lofi'):
        for k in range(20):
            canciones.append({'id': f'{g[:4]}{k:07d}', 'titulo': f'{g} {k}', 'artistas': [f'{g}-art{k}'],
                              'genero': g, 'listas': [], 'añadida': '2026-01-01', 'estado': 200})
    return {'canciones': canciones}


class Pruebas(unittest.TestCase):
    def test_modo(self):
        self.assertEqual(modo_del_dia(PERFIL, dt.date(2026, 12, 21)), 'gimnasio')  # lunes
        self.assertEqual(modo_del_dia(PERFIL, dt.date(2026, 12, 22)), 'camino')    # martes
        self.assertEqual(modo_del_dia(PERFIL, dt.date(2026, 12, 20)), 'nada')      # domingo

    def test_seleccion_respeta_reglas(self):
        plan = seleccion.seleccionar(PERFIL, pool(), {'sesiones': []}, [], dt.date(2026, 12, 21), 'gimnasio')
        canciones = [p for p in plan if p['tipo'] == 'cancion']
        self.assertEqual(len(canciones), 4)
        self.assertTrue(all(p['genero'] in PERFIL['generos_gimnasio'] for p in canciones))
        artistas = [p['artista'] for p in canciones]
        self.assertEqual(len(artistas), len(set(artistas)))
        self.assertEqual(plan[1]['genero'], 'melodico')

    def test_determinista(self):
        a = seleccion.seleccionar(PERFIL, pool(), {'sesiones': []}, [], dt.date(2026, 12, 21), 'gimnasio')
        b = seleccion.seleccionar(PERFIL, pool(), {'sesiones': []}, [], dt.date(2026, 12, 21), 'gimnasio')
        self.assertEqual(a, b)

    def test_no_repite_recientes(self):
        p = pool()
        hist = {'sesiones': [{'fecha': '2026-12-20', 'canciones': [{'id': c['id'], 'genero': c['genero']}
                                                                   for c in p['canciones'][:19]]}]}
        plan = seleccion.seleccionar(PERFIL, p, hist, [], dt.date(2026, 12, 21), 'gimnasio')
        usados = {c['id'] for c in p['canciones'][:19]}
        self.assertFalse(any(x.get('id') in usados for x in plan))

    def test_novedad_entra(self):
        nov = [{'id': 'NOVEDAD0001', 'titulo': 'Nueva', 'artistas': ['X'], 'genero': 'tech_house'}]
        plan = seleccion.seleccionar(PERFIL, pool(), {'sesiones': []}, nov, dt.date(2026, 12, 21), 'gimnasio')
        self.assertEqual(plan[2]['id'], 'NOVEDAD0001')

    def test_contexto_bloques(self):
        N, C = {'tipo': 'noticias'}, {'tipo': 'cancion'}
        # gimnasio: abre con noticias; los demás bloques vienen tras una canción → sin sintonía
        self.assertEqual(contexto_bloques([N, C, N, C, N, C]), [
            {'entrada': 'sintonia', 'salida': 'cancion'}, {'entrada': 'nada', 'salida': 'cancion'},
            {'entrada': 'nada', 'salida': 'cancion'}])
        # camino: bloques seguidos → sin música entre ellos; cierre si es lo último
        self.assertEqual(contexto_bloques([N, N, N]), [
            {'entrada': 'sintonia', 'salida': 'nada'}, {'entrada': 'dial', 'salida': 'nada'},
            {'entrada': 'dial', 'salida': 'cierre'}])

    def test_tu_dia(self):
        items = [{'tipo': 'noticias', 'bloque': 1}, {'tipo': 'cancion'}]
        con = con_tu_dia(items, True)
        self.assertEqual([p.get('bloque') for p in con], [0, 1, None])
        self.assertEqual(con_tu_dia(con, True), con)      # repetirlo no lo duplica
        self.assertEqual(con_tu_dia(con, False), items)   # sin guion, se quita

    def test_limpiar_titulo(self):
        self.assertEqual(seleccion.limpiar_titulo('CamelPhat - Hope (Official Video)', ['CamelPhat']), 'Hope')

    def test_cifrado_ida_y_vuelta(self):
        import cifrado
        k = cifrado.de_b64url(cifrado.nueva_clave())
        datos = 'sesión ñ ✓'.encode()
        blob = cifrado.cifrar(k, datos)
        self.assertNotIn(datos, blob)
        self.assertEqual(cifrado.descifrar(k, blob), datos)

    def test_no_se_publica_nada_sin_cifrar(self):
        raiz = os.path.join(os.path.dirname(__file__), '..')
        self.assertFalse(os.path.exists(os.path.join(raiz, 'sesion.json')), 'sesion.json sin cifrar en la web')
        audio = os.path.join(raiz, 'audio')
        self.assertFalse([f for f in os.listdir(audio) if f.endswith('.mp3')] if os.path.isdir(audio) else [])

    def test_sesion_publicada_es_valida(self):
        """Descifra la sesión publicada (si hay clave a mano) y comprueba su formato."""
        import json, tempfile, cifrado
        raiz = os.path.join(os.path.dirname(__file__), '..')
        clave = os.path.join(raiz, '..', 'daily-radio-data', 'clave.txt')
        enc = os.path.join(raiz, 'sesion.enc')
        if not (os.path.exists(clave) and os.path.exists(enc)):
            self.skipTest('sin clave o sin sesión publicada')
        sesion = json.loads(cifrado.descifrar(cifrado.clave_publicacion(os.path.dirname(clave)), open(enc, 'rb').read()))
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, 'sesion.json')
            json.dump(sesion, open(ruta, 'w', encoding='utf-8'))
            os.makedirs(os.path.join(tmp, 'audio'))
            for it in sesion['items']:
                if it['tipo'] == 'noticias':
                    self.assertTrue(os.path.exists(os.path.join(raiz, it['src'])), it['src'])
                    open(os.path.join(tmp, it['src']), 'wb').close()
            self.assertEqual(validar_sesion(ruta, comprobar_audio=False), [])



class TestContrasena(unittest.TestCase):
    def test_hacen_falta_las_dos_cosas(self):
        import tempfile
        import cifrado
        with tempfile.TemporaryDirectory() as t:
            def poner(nombre, texto):
                with open(os.path.join(t, nombre), 'w', encoding='utf-8') as f:
                    f.write(texto)
            enlace = cifrado.nueva_clave()
            poner('clave.txt', enlace)
            self.assertEqual(cifrado.clave_publicacion(t), cifrado.de_b64url(enlace))      # sin activar: solo el enlace
            poner('acceso.json', '{"contrasena": true}')
            with self.assertRaises(ValueError):                                            # activa y sin fichero: falla
                cifrado.clave_publicacion(t)
            poner('contrasena.txt', 'corta')
            with self.assertRaises(ValueError):
                cifrado.clave_publicacion(t)
            poner('contrasena.txt', 'una frase bien larga ñ\n')
            k = cifrado.clave_publicacion(t)
            blob = cifrado.cifrar(k, b'hola')
            self.assertEqual(cifrado.descifrar(k, blob), b'hola')
            for mala in (cifrado.de_b64url(enlace), cifrado.derivar(cifrado.de_b64url(enlace), 'otra frase larga')):
                with self.assertRaises(Exception):
                    cifrado.descifrar(mala, blob)


class TestPublicar(unittest.TestCase):
    def test_solo_queda_la_sesion_de_hoy(self):
        import subprocess
        import tempfile
        from radio import publicar

        def git(cwd, *args):
            return subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@t', *args], cwd=cwd, check=True,
                                  capture_output=True, text=True).stdout.strip()

        def escribir(ruta, texto):
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with open(ruta, 'w') as f:
                f.write(texto)

        with tempfile.TemporaryDirectory() as tmp:
            remoto, local = os.path.join(tmp, 'r.git'), os.path.join(tmp, 'l')
            git(tmp, 'init', '-q', '--bare', '-b', 'main', remoto)
            git(tmp, 'clone', '-q', remoto, local)
            git(local, 'checkout', '-q', '-B', 'main')
            for i in range(3):
                escribir(os.path.join(local, 'codigo.py'), f'v{i}')
                git(local, 'add', '-A')
                git(local, 'commit', '-qm', f'codigo {i}')
                escribir(os.path.join(local, 'sesion.enc'), f'sesion {i}')
                escribir(os.path.join(local, 'audio', 'noticias-1.bin'), f'audio {i}')
                git(local, 'add', '-A')
                git(local, 'commit', '-qm', f'Sesión {i}')
            git(local, 'push', '-q', 'origin', 'main')
            git(local, 'config', '--unset-all', 'remote.origin.fetch')   # clon que no sigue la rama remota
            git(local, 'update-ref', 'refs/remotes/origin/main', 'HEAD~2')
            for dia in ('hoy', 'manana'):                 # dos días seguidos
                escribir(os.path.join(local, 'sesion.enc'), dia)
                publicar(local, dia)
            log = git(remoto, 'log', '--format=%s', 'main').splitlines()
            self.assertEqual(log, ['Sesión manana', 'codigo 2', 'codigo 1', 'codigo 0'])
            self.assertEqual(git(remoto, 'show', 'main:sesion.enc'), 'manana')
            self.assertEqual(git(remoto, 'show', 'main:codigo.py'), 'v2')
            self.assertEqual(git(local, 'status', '--porcelain'), '')


class TestReservas(unittest.TestCase):
    def test_reservas_del_mismo_genero_sin_repetir(self):
        p, fecha = pool(), dt.date(2026, 12, 21)
        plan = seleccion.seleccionar(PERFIL, p, {'sesiones': []}, [], fecha, 'gimnasio')
        res = seleccion.reservas(plan, PERFIL, p, {'sesiones': []}, fecha, 'gimnasio', n=3)
        genero = {c['id']: c['genero'] for c in p['canciones']}
        en_plan = {x for it in plan if it['tipo'] != 'noticias' for x in (it.get('id'), it.get('alt')) if x}
        todas = [r['id'] for lst in res.values() for r in lst]
        self.assertEqual(len(todas), len(set(todas)))
        self.assertFalse(set(todas) & en_plan)
        for i, lst in res.items():
            self.assertEqual(len(lst), 3)
            if plan[i].get('genero') in PERFIL['generos_gimnasio']:
                self.assertTrue(all(genero[r['id']] == plan[i]['genero'] for r in lst))
        self.assertEqual(res, seleccion.reservas(plan, PERFIL, p, {'sesiones': []}, fecha, 'gimnasio', n=3))


class TestFijasYBuzon(unittest.TestCase):
    def test_cancion_fija_tras_su_bloque(self):
        import seleccion
        def plan():
            return [{'tipo': 'noticias', 'bloque': 1}, {'tipo': 'cancion', 'id': 'a' * 11, 'alt': 'z' * 11},
                    {'tipo': 'cancion', 'id': 'b' * 11}, {'tipo': 'noticias', 'bloque': 2}, {'tipo': 'cancion', 'id': 'c' * 11}]
        def ids(p):
            return [x.get('id', '-')[0] for x in p]
        f = {'bloque': 2, 'titulo': 'T', 'artista': 'A', 'genero': 'afro'}
        self.assertEqual(ids(seleccion.poner_fijas(plan(), [{**f, 'id': 'x' * 11}])), list('-ab-x'))
        self.assertEqual(ids(seleccion.poner_fijas(plan(), [{**f, 'id': 'b' * 11}])), list('-ac-b'))   # ya salía: se cambian
        self.assertNotIn('alt', seleccion.poner_fijas(plan(), [{**f, 'id': 'z' * 11}])[1])
        self.assertEqual(ids(seleccion.poner_fijas(plan(), [{**f, 'bloque': 9, 'id': 'x' * 11}])), list('-ab-c'))

    def test_inventario(self):
        v = [{'voz': 'Ana', 'titulo': 'Vídeo', 'id': 'a' * 11}]
        bien = '# F\n## Inventario\n- [contado] vídeo · ' + 'a' * 11 + '\n- [fuera: chiste] X · 123\n\n## Lo esencial\n- otra cosa\n'
        self.assertEqual(radio.revisar_inventario(bien, v), [])
        self.assertEqual(len(radio.revisar_inventario('# F\n', v)), 1)
        mal = '## Inventario\n- [fuera] X · 123\n- X · 456\n'
        self.assertEqual(len(radio.revisar_inventario(mal, v)), 3)   # sin motivo, sin estado y falta el vídeo

    def test_buzon(self):
        def issue(n, titulo, quien='PabloFuertesGarcia', texto='hola'):
            return {'number': n, 'title': titulo, 'user': {'login': quien}, 'body': texto, 'created_at': '2026-12-26T10:00:00Z'}
        m = radio.mensajes_buzon([issue(5, 'Buzón 2026-12-26'), issue(3, 'buzon'), issue(4, 'Favoritas 2026-12-26'),
                                  issue(6, 'Buzón', quien='otra'), issue(7, 'Buzón', texto=' '), issue(2, 'Buzón')], [2])
        self.assertEqual([x['numero'] for x in m], [3, 5])


class TestVozReserva(unittest.TestCase):
    def test_mezcla_de_voces(self):
        import numpy as np
        import voz
        from types import SimpleNamespace as V
        a = V(ttl=np.zeros((1, 2), np.float32), dp=np.zeros((1, 2), np.float32))
        b = V(ttl=np.ones((1, 2), np.float32), dp=np.ones((1, 2), np.float32))
        m = voz.mezclar_estilos([a, b], [65, 35])
        self.assertTrue(np.allclose(m.ttl, 0.35) and m.ttl.dtype == np.float32)

    def test_cosido_de_trozos(self):
        import numpy as np
        import voz
        p = ' '.join(['Esta frase tiene unas cuantas palabras para contar algo.'] * 6)      # 341 letras
        t = voz.trocear(p)
        self.assertEqual(' '.join(t), p)
        self.assertTrue(len(t) == 2 and max(map(len, t)) - min(map(len, t)) < 60)
        sr = 8000
        def onda(hz, seg):
            y = 0.5 * np.sin(2 * np.pi * hz * np.arange(int(sr * seg)) / sr)
            return np.concatenate([np.zeros(sr // 2), y, np.zeros(sr)]).astype(np.float32)
        self.assertAlmostEqual(len(voz.recortar(onda(110, 1), sr)) / sr, 1.1, delta=0.03)
        tomas = {'a': [110], 'b': [111], 'c': [140, 112]}                                   # la primera toma de «c» desentona
        r = voz.leer_trozos(lambda t, v: onda(tomas[t].pop(0) if len(tomas[t]) > 1 else tomas[t][0], 1), list('abc'), sr, 1.0)
        self.assertAlmostEqual(voz.tono(r[2], sr), 112, delta=3)

    def test_si_falla_la_principal_todo_va_con_la_reserva(self):
        import voz
        from unittest import mock
        def falla_en_el_segundo(texto, tmp, i, *a):
            if i == 2:
                raise RuntimeError('fallo a mitad')
            return 'principal'
        reserva = {'velocidad': 1.05}
        with mock.patch.object(voz, '_tts_gemini', falla_en_el_segundo), mock.patch.object(voz, 'descargar_voz'), \
                mock.patch.object(voz, '_tts', lambda t, tmp, i, e=None: ('piper', t, e)):
            with mock.patch.object(voz, '_tts_supertonic', lambda t, tmp, i, e: t):
                r, motor = voz.locutar(['Claude', 'b'], '/tmp', {'motor': 'gemini'}, {'Claude': 'Clod'}, 'k')
                self.assertEqual((motor, r), ('supertonic', ['Clod', 'b']))       # la reserva sí usa el diccionario
                self.assertEqual(voz.locutar(['a'], '/tmp', {'motor': 'gemini'})[1], 'supertonic')      # sin clave
            with mock.patch.object(voz, '_tts_supertonic', falla_en_el_segundo):
                r, motor = voz.locutar(['a', 'b'], '/tmp', {'motor': 'gemini', 'reserva': reserva}, None, 'k')
        self.assertEqual((motor, r), ('piper', [('piper', 'a', reserva), ('piper', 'b', reserva)]))

    def test_fondo_y_dial(self):
        import musica
        import numpy as np
        import voz
        d = musica.dial(1.5, 1)
        self.assertEqual(d.shape, (int(1.5 * voz.SR), 2))
        self.assertLess(abs(d[[0, -1]]).max(), 0.01)                     # empieza y acaba en silencio
        t = np.arange(4 * voz.SR) / voz.SR
        base = np.stack([np.sin(2 * np.pi * 220 * t)] * 2, 1).astype(np.float32)
        habla = np.stack([0.5 * np.sin(2 * np.pi * 700 * t)] * 2, 1).astype(np.float32)
        habla[2 * voz.SR:] = 0
        f = voz._hueco(habla, base, 0.17, 0.34, 0)
        self.assertLess(abs(f[voz.SR:2 * voz.SR]).max(), 0.6 * abs(f[-voz.SR // 4:]).max())   # se aparta y vuelve

    def test_volumen_final(self):
        """Lo que va flojo sigue flojo: el ajuste de volumen no puede subir la música hasta el nivel de la voz."""
        import tempfile
        import numpy as np
        import voz
        t = np.arange(12 * voz.SR) / voz.SR
        x = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, 1).astype(np.float32) * 0.3
        x[:4 * voz.SR] *= 0.1                                             # 20 dB por debajo
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, 'a.mp3')
            voz._mp3(x, ruta, tmp)
            self.assertAlmostEqual(voz.loudness(ruta), -14, delta=1)
            wav = os.path.join(tmp, 'a.wav')
            subprocess.run(['ffmpeg', '-v', 'error', '-i', ruta, wav], check=True)
            y = voz._cargar(wav)
        baja, alta = (np.sqrt(np.mean(y[a * voz.SR:b * voz.SR] ** 2)) for a, b in ((1, 3), (6, 10)))
        self.assertAlmostEqual(20 * np.log10(alta / baja), 20, delta=1.5)

    def test_momento_de_la_cancion(self):
        """La canción entra en la pausa que hay justo antes del último párrafo, aunque el cálculo por letras no sea exacto."""
        import numpy as np
        import voz
        def habla(seg):
            return np.full((int(seg * voz.SR), 2), 0.4, np.float32)
        silencio = np.zeros((int(0.5 * voz.SR), 2), np.float32)
        v = np.concatenate([habla(41), silencio, habla(9.5)])
        texto = 'a' * 599 + '.\n' + 'Y ahora te dejo con una canción. ' + 'b' * 110 + '.'
        self.assertAlmostEqual(voz.momento_de_la_cancion(v, texto), 41, delta=0.05)
        self.assertIsNone(voz.momento_de_la_cancion(habla(5), 'Hola.'))
        largo = voz.momento_de_la_cancion(habla(60), 'c' * 900)            # sin pausas ni párrafos: nunca más de 14 s
        self.assertGreaterEqual(largo, 46)

    def test_seccion_sobre_una_cancion(self):
        """La marca [canción] no se lee, y la música entra ahí aunque queden muchos segundos y varios párrafos."""
        import numpy as np
        import voz
        def habla(seg):
            return np.full((int(seg * voz.SR), 2), 0.4, np.float32)
        def calla(seg):
            return np.zeros((int(seg * voz.SR), 2), np.float32)
        guion = 'a' * 1000 + '.\n[canción]\n' + 'b' * 500 + '.\n' + 'c' * 400 + '.'
        texto, sobre = voz.separar_marca(guion)
        self.assertNotIn('[', texto)
        self.assertEqual(sobre, 'b' * 500 + '.\n' + 'c' * 400 + '.')
        v = np.concatenate([habla(56), calla(0.7), habla(25), calla(0.7), habla(20)])   # la voz no va exacta con las letras
        self.assertAlmostEqual(voz.momento_de_la_cancion(v, texto, sobre=sobre), 56, delta=0.05)
        largo = voz.momento_de_la_cancion(habla(200), 'd' * 900, sobre='d' * 800)
        self.assertGreaterEqual(largo, 200 - voz.SECCION_MAX)
        self.assertEqual(voz.separar_marca('Hola.\nAdiós.'), ('Hola.\nAdiós.', None))

    def test_encajar_lo_que_se_oye(self):
        """Encuentra dónde empieza la presentación aunque el oído se equivoque en alguna palabra."""
        import voz
        dichas = [(p, i * 0.4) for i, p in enumerate('bebes tambien acaban pidiendo habitacion deja ahi las cuentas y me vuelvo a los platos'.split())]
        self.assertAlmostEqual(voz.encajar(dichas, voz._palabras('Dejo ahí las cuentas y me vuelvo')), 2.0)
        self.assertIsNone(voz.encajar(dichas, voz._palabras('Suena ahora un clásico de Chicago')))

    def test_indicativo(self):
        """Abre la sesión con la fuerza de la voz, la sintonía entra bajo su eco y, si falta el archivo, no pasa nada."""
        import tempfile
        import numpy as np
        import voz
        t = np.arange(9 * voz.SR) / voz.SR
        ident = np.stack([0.1 * np.sin(2 * np.pi * 300 * t)] * 2, 1).astype(np.float32)
        habla = np.stack([0.4 * np.sin(2 * np.pi * 200 * t)] * 2, 1).astype(np.float32)
        sintonia = np.full((8 * voz.SR, 2), 0.05, np.float32)
        x = voz.abrir_con_indicativo(ident, sintonia, habla)
        self.assertAlmostEqual(len(x) / voz.SR, 9 - voz.COLA_INDICATIVO + 8 - voz.CORTE_SINTONIA, delta=0.01)
        self.assertAlmostEqual(voz._fuerza(x[:5 * voz.SR]) / voz._fuerza(habla), 1, delta=0.05)
        self.assertLess(np.max(np.abs(x)), 1)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(voz.cargar_indicativo(os.path.join(tmp, 'no-existe.mp3'), tmp))
            self.assertIsNone(voz.cargar_indicativo(None, tmp))

    def test_igualar_la_voz(self):
        import numpy as np, voz
        def habla(hz, brillo):                       # «voz» con armónicos y pausas
            t = np.arange(voz.SR * 24) / voz.SR
            x = sum(np.sin(2 * np.pi * hz * k * t) / k ** brillo for k in range(1, 60)) * (np.sin(2 * np.pi * t / 3) > -0.8)
            return np.stack([0.3 * x / np.max(np.abs(x))] * 2, 1).astype(np.float32)
        ref = voz.referencia(habla(110, 1.0))
        r = voz.referencia(voz.igualar(habla(104, 1.2), ref))
        antes = np.abs(np.array(voz.referencia(habla(104, 1.2))['color']) - ref['color']).mean()
        self.assertLess(np.abs(np.array(r['color']) - ref['color']).mean(), antes / 2)

    def test_gemini(self):
        import base64, io, tempfile, numpy as np, voz
        from unittest import mock
        from scipy.io import wavfile
        f = io.BytesIO()
        wavfile.write(f, 24000, (8000 * np.sin(np.arange(24000 * 4) / 20)).astype(np.int16))
        def respuesta(texto):
            visto.append(texto)
            return {'steps': [{'type': 'model_output', 'content': [
                {'type': 'audio', 'data': base64.b64encode(f.getvalue()).decode()}]}]}
        visto = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(voz, 'DIR_LEIDOS', tmp), \
                mock.patch.object(voz, 'GEMINI_ESPERA', 0), \
                mock.patch.object(voz, '_pedir_gemini', lambda c, k: respuesta(c['input'][0]['content'][0]['text'])):
            guion = 'a' * 60
            self.assertEqual(voz._tts_gemini(guion, tmp, 1, {}, 'k').shape[1], 2)
            voz._tts_gemini(guion, tmp, 1, {}, 'k')
            self.assertEqual(visto, [guion])                        # la segunda vez sale de lo guardado
            with self.assertRaises(RuntimeError):                   # audio demasiado corto para el guion
                voz._tts_gemini('a' * 600, tmp, 1, {}, 'k')


class TestVoces(unittest.TestCase):
    def test_rss_de_youtube(self):
        import youtube
        xml = ('<?xml version="1.0"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
               'xmlns="http://www.w3.org/2005/Atom"><title>Canal</title>'
               '<entry><yt:videoId>Kp_RD-ceai8</yt:videoId><title>Un vídeo</title>'
               '<published>2026-12-08T17:00:01+00:00</published></entry></feed>')
        v = youtube.parsear_rss(xml)
        self.assertEqual([(x['id'], x['titulo'], x['fecha'].date().isoformat()) for x in v],
                         [('Kp_RD-ceai8', 'Un vídeo', '2026-12-08')])
        self.assertEqual(v[0]['descripcion'], '')
        con = xml.replace('</entry>', '<m:group xmlns:m="http://search.yahoo.com/mrss/"><m:description>Habla de vivienda.\n\n'
                          '00:00 Inicio\nMi web: https://x.es\nY de alquiler.</m:description></m:group></entry>')
        self.assertEqual(youtube.parsear_rss(con)[0]['descripcion'], 'Habla de vivienda. Y de alquiler.')

    def test_un_fallo_no_borra_lo_leido(self):
        import tempfile
        from types import SimpleNamespace as N
        from unittest import mock
        hoy = dt.date(2026, 12, 26)
        d = N(perfil={'voces': [{'nombre': 'Ana', 'youtube': ['UCx']}]})
        video = {'id': 'a' * 11, 'titulo': 'T', 'fecha': dt.datetime(2026, 12, 25, 18, tzinfo=dt.timezone.utc), 'descripcion': 'De qué va'}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(radio, 'VOCES', os.path.join(tmp, 'voces.json')):
            for respuesta in ([video], None):
                with mock.patch('youtube.ultimos_videos', return_value=respuesta):
                    radio.cmd_voces(N(fecha=hoy), d)
                self.assertEqual(len(radio.leer_json(radio.VOCES)['videos']), 1)
            self.assertEqual(set(radio.para_ver('2026-12-26')['para_ver'][0]), {'voz', 'id', 'titulo', 'fecha'})   # la descripción no viaja


class TestConfigWeb(unittest.TestCase):
    def test_rss_que_no_responde(self):
        import youtube
        from unittest import mock
        with mock.patch('urllib.request.urlopen', side_effect=OSError('503')), mock.patch('time.sleep'):
            self.assertIsNone(youtube.ultimos_videos('UCx', reintentos=2))   # «no se ha podido mirar», no «nada nuevo»

    def test_youtube(self):
        self.assertEqual(config_web({}), {})
        self.assertEqual(config_web({'youtube': {'client_id': 'no-valido'}}), {})
        cid = '123456789012-abc123def456.apps.googleusercontent.com'
        self.assertEqual(config_web({'youtube': {'client_id': cid, 'lista': 'PLx'}}),
                         {'youtube': {'client_id': cid, 'lista': 'PLx'}})
        self.assertEqual(config_web({'youtube': {'client_id': cid, 'activo': False}}), {})


class TestLanzamientos(unittest.TestCase):
    HUECOS = [{'tipo': 'novedad', 'generos': ['afro']}, {'tipo': 'novedad', 'generos': ['techno']}]

    def test_solo_canciones_recientes_y_desconocidas(self):
        import datetime as dt
        import lanzamientos as L
        hoy = dt.date(2027, 1, 1)
        v = lambda i, t, d, **k: {'id': i, 'titulo': t, 'fecha': dt.datetime(2026, 12, d, tzinfo=dt.timezone.utc), 'visitas': 100, **k}
        videos = [v('a', 'Ana x Leo - Luz [Sello Records]', 20), v('b', 'Best of Sello 2026 - House Mix', 20), v('c', 'Ana - Vieja', 1),
                  v('d', 'Ana - Corta', 20, corto=True), v('e', 'Ana - La tiene', 20), v('f', 'Ana Live at Sitio - Madrid', 20)]
        perfil = {'novedades': {'antiguedad_max_dias': 20, 'canales': {'Sello': {'id': 'x', 'genero': 'afro'}, 'Roto': {'id': 'y', 'genero': 'afro'}}}}
        pool = {'canciones': [{'id': 'e', 'artistas': ['Ana'], 'origen': 'takeout'}]}
        lista, fallan = L.buscar(perfil, pool, set(), hoy, lambda c: videos if c == 'x' else None)
        self.assertEqual([c['id'] for c in lista], ['a'])
        self.assertEqual((lista[0]['artistas'], lista[0]['titulo'], lista[0]['suyas']), (['Ana', 'Leo'], 'Luz', 1))
        self.assertEqual(fallan, ['Roto'])

    def test_completar_respeta_genero_sello_y_descanso(self):
        import lanzamientos as L
        c = lambda i, a, g, s, tipo='sello': {'id': i, 'artistas': [a], 'artista': a, 'titulo': i, 'genero': g, 'canal': s, 'tipo': tipo,
                                              'fecha': '2026-12-18', 'al_dia': 5}
        cands = [c('1', 'Cansado', 'afro', 'S1'), c('2', 'Eva', 'afro', 'S2'), c('3', 'Famoso', 'techno', 'F', 'artista'), c('4', 'Iris', 'techno', 'S3')]
        r = L.completar([], cands, self.HUECOS, {'cansado'}, {'afro': .5, 'techno': .5}, (), 'x')
        self.assertEqual([n['id'] for n in r], ['2', '4'])
        self.assertEqual(r[0]['nota'], 'Novedad · 18 dic')

    def test_sin_novedad_no_se_etiqueta_como_novedad(self):
        import datetime as dt
        import seleccion as S
        pool = {'canciones': [{'id': str(i), 'titulo': f'T{i}', 'artistas': [f'A{i}'], 'genero': 'afro', 'origen': 'takeout'} for i in range(6)]}
        perfil = {'generos_gimnasio': {'afro': 1.0}, 'plantillas': {'gimnasio': [{'tipo': 'novedad', 'generos': ['afro'], 'nota': 'Novedad'}] * 2}}
        nueva = {'id': 'n', 'titulo': 'N', 'artista': 'Zoe', 'artistas': ['Zoe'], 'genero': 'afro', 'nota': 'Novedad · 18 dic'}
        plan = S.seleccionar(perfil, pool, {}, [nueva], dt.date(2027, 1, 2), 'gimnasio')
        self.assertEqual([(p['nota'], p['conocida']) for p in plan], [('Novedad · 18 dic', False), ('De tu música', True)])

    def test_el_artista_descansa(self):
        import datetime as dt
        import seleccion as S
        pool = {'canciones': [{'id': str(i), 'titulo': f'T{i}', 'artistas': ['Louie' if i < 20 else 'Otra'], 'genero': 'afro', 'origen': 'takeout'}
                              for i in range(21)]}
        perfil = {'generos_gimnasio': {'afro': 1.0}, 'descanso_artista_dias': 10, 'plantillas': {'gimnasio': [{'tipo': 'cancion', 'generos': ['afro']}]}}
        hist = {'sesiones': [{'fecha': '2026-12-30', 'canciones': [{'id': '0', 'genero': 'afro'}]}]}
        for dia in range(1, 9):
            plan = S.seleccionar(perfil, pool, hist, [], dt.date(2027, 1, dia), 'gimnasio')
            self.assertEqual(plan[0]['artista'], 'Otra')


if __name__ == '__main__':
    unittest.main()
