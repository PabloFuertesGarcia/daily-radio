"""Voz y montaje de los bloques de noticias.

- Voz principal: Gemini TTS, de Google (perfil.yaml → voz.gemini). Necesita `gemini.txt` en el repo de datos y permitir
  el dominio generativelanguage.googleapis.com. Lee el guion tal cual: pronuncia bien sin el diccionario.
- Primera reserva: Supertonic 3, con una mezcla de sus voces. El paquete fija la versión del modelo que descarga.
- Segunda reserva: `davefx` (Piper), con huella comprobada. Cada reserva entra sola si falla la anterior.
- Con las voces de reserva, aplica el diccionario de pronunciación (pronunciacion.yaml) antes de leer.
- Monta cada bloque: sintonía o cortinilla + voz sobre base musical + cortinilla o cierre.
- Normaliza el volumen a -14 LUFS (el nivel de YouTube) para que no haya saltos con las canciones.
"""
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import numpy as np
from scipy.io import wavfile

from comun import CACHE
from musica import dial

SR = 44100
VOZ_BASE = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/'
VOZ = {
    'es_ES-davefx-medium.onnx': 'd2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07',
    'es_ES-davefx-medium.onnx.json': '7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256',
}
DIR_VOZ = os.path.join(CACHE, 'voz')
DIR_LEIDOS = os.path.join(CACHE, 'leidos')
MODELO = os.path.join(DIR_VOZ, 'es_ES-davefx-medium.onnx')


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def descargar_voz():
    os.makedirs(DIR_VOZ, exist_ok=True)
    for nombre, huella in VOZ.items():
        destino = os.path.join(DIR_VOZ, nombre)
        if os.path.exists(destino) and _sha(destino) == huella:
            continue
        urllib.request.urlretrieve(VOZ_BASE + nombre, destino)
        if _sha(destino) != huella:
            raise RuntimeError(f'La voz descargada ({nombre}) no coincide con la huella esperada.')
    return MODELO


def aplicar_pronunciacion(texto, dic):
    for escrito, dicho in (dic or {}).items():
        texto = re.sub(rf'\b{re.escape(escrito)}\b', dicho, texto)
    return texto


def _cargar(path):
    sr, x = wavfile.read(path)
    x = x.astype(np.float32) / 32768
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    if sr != SR:
        raise ValueError(f'{path}: {sr} Hz en lugar de {SR}')
    return x


# Estilo de locución (perfil.yaml → voz). Valores por defecto = voz natural de davefx.
ESTILO_DEFECTO = {'velocidad': 1.0, 'expresividad': 0.667, 'ritmo_variable': 0.8, 'tono': 1.0,
                  'procesado_radio': False, 'pausa_frases': 0.35}
RADIO = ('highpass=f=90,equalizer=f=220:t=o:w=1:g=-2,equalizer=f=3200:t=o:w=1.5:g=4,'
         'equalizer=f=8000:t=o:w=1:g=2,acompressor=threshold=-20dB:ratio=4:attack=5:release=90:makeup=4')


SUAVE = 'highpass=f=70,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2,loudnorm=I=-18:TP=-2'
SUPERTONIC_DEFECTO = {'mezcla': {'M1': 0.65, 'M5': 0.35}, 'velocidad': 1.05, 'pasos': 16, 'pausa_frases': 0.3,
                      'pausa_parrafos': 0.55}
COSIDO = 'cosido-2'          # cámbialo si cambia la forma de unir los trozos: invalida los bloques guardados
TROZO_MAX = 300              # letras que el modelo lee de una vez con buen resultado
_supertonic = {}


def cargar_supertonic():
    """Carga el modelo (y lo descarga la primera vez). Lanza una excepción si no se puede."""
    if 'tts' not in _supertonic:
        os.environ.setdefault('SUPERTONIC_CACHE_DIR', os.path.join(CACHE, 'supertonic'))
        from supertonic import TTS
        _supertonic['tts'] = TTS()
    return _supertonic['tts']


def mezclar_estilos(estilos, pesos):
    """Media ponderada de varias voces del modelo: da una voz intermedia. Los pesos se normalizan."""
    total = float(sum(pesos))
    if not estilos or total <= 0:
        raise ValueError('la mezcla de voces está vacía')
    base = estilos[0]
    for campo in ('ttl', 'dp'):
        suma = sum(getattr(s, campo) * (p / total) for s, p in zip(estilos, pesos))
        setattr(base, campo, suma.astype(getattr(base, campo).dtype))
    return base


def trocear(parrafo, maximo=TROZO_MAX):
    """Parte un párrafo por frases en trozos de tamaño parecido. Los trozos muy cortos se leen con prisa y otro tono."""
    frases = re.split(r'(?<=[.!?])\s+', parrafo.strip())
    total = len(parrafo.strip())
    if total <= maximo or len(frases) == 1:
        return [parrafo.strip()]
    ideal = total / -(-total // maximo)
    mejor = [(0.0, 0)] + [None] * len(frases)      # mejor[j]: coste de las j primeras frases y dónde empieza su último trozo
    for j in range(1, len(frases) + 1):
        for i in range(j):
            largo = len(' '.join(frases[i:j]))
            if largo <= maximo or i == j - 1:
                coste = mejor[i][0] + (largo - ideal) ** 2
                if mejor[j] is None or coste < mejor[j][0]:
                    mejor[j] = (coste, i)
    trozos, j = [], len(frases)
    while j:
        i = mejor[j][1]
        trozos.insert(0, ' '.join(frases[i:j]))
        j = i
    return trozos


def recortar(x, sr, margen=0.05, umbral=0.01):
    """Quita el silencio que el modelo añade al principio y al final de cada trozo (cerca de un segundo entre los dos)."""
    n = max(1, int(sr * 0.01))
    nivel = np.sqrt(np.convolve(x ** 2, np.ones(n) / n, 'same'))
    suena = np.where(nivel > umbral * max(np.max(np.abs(x)), 1e-9))[0]
    if not len(suena):
        return x
    m = int(sr * margen)
    y = x[max(0, suena[0] - m):suena[-1] + m].copy()
    f = min(int(sr * 0.01), len(y) // 2)
    y[:f] *= np.linspace(0, 1, f, dtype=y.dtype)
    y[len(y) - f:] *= np.linspace(1, 0, f, dtype=y.dtype)
    return y


def tono(x, sr):
    """Tono medio de la voz en hercios (autocorrelación). 0 si no hay voz clara."""
    w, tonos = int(0.08 * sr), []
    lo, hi = int(sr / 220), int(sr / 65)
    for a in range(0, len(x) - w, int(0.03 * sr)):
        t = x[a:a + w] - np.mean(x[a:a + w])
        if np.sqrt(np.mean(t ** 2)) < 0.02:
            continue
        ac = np.fft.irfft(np.abs(np.fft.rfft(t, 2 * w)) ** 2)[:w]
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.45 * ac[0]:
            tonos.append(sr / k)
    return float(np.median(tonos)) if tonos else 0.0


def leer_trozos(leer, trozos, sr, velocidad, repeticiones=2):
    """Lee los trozos y repite los que desentonan: demasiado rápidos, o con el tono a más de un 5 % del resto.
    `leer(texto, velocidad)` devuelve el audio. Se queda con la mejor toma de cada uno."""
    tomas = [recortar(leer(t, velocidad), sr) for t in trozos]
    ritmo = [len(t) * sr / len(x) for t, x in zip(trozos, tomas)]
    tonos = [tono(x, sr) for x in tomas]
    r0, t0 = np.median(ritmo), np.median([t for t in tonos if t] or [0])
    for i, t in enumerate(trozos):
        v = velocidad
        if ritmo[i] > 1.12 * r0:
            v = max(0.75, velocidad * 1.04 * r0 / ritmo[i])
            tomas[i] = recortar(leer(t, v), sr)
            tonos[i] = tono(tomas[i], sr)
        for _ in range(repeticiones):
            if not t0 or not tonos[i] or abs(tonos[i] / t0 - 1) <= 0.05:
                break
            x = recortar(leer(t, v), sr)
            nuevo = tono(x, sr)
            if nuevo and abs(nuevo / t0 - 1) < abs(tonos[i] / t0 - 1):
                tomas[i], tonos[i] = x, nuevo
    return tomas


def _tts_supertonic(texto, tmp, i, estilo=None):
    """Lee un bloque. Guarda cada bloque ya leído: si el proceso se corta, al repetirlo sigue donde estaba."""
    e = {**SUPERTONIC_DEFECTO, **(estilo or {})}
    marca = hashlib.sha256(repr((texto, i, sorted((k, str(e[k])) for k in SUPERTONIC_DEFECTO), SUAVE, COSIDO)).encode()).hexdigest()
    guardado = os.path.join(DIR_LEIDOS, marca[:24] + '.npy')
    if os.path.exists(guardado):
        return np.load(guardado)
    tts = cargar_supertonic()
    voz = mezclar_estilos([tts.get_voice_style(n) for n in e['mezcla']], list(e['mezcla'].values()))
    np.random.seed(1000 + i)                       # mismo guion → mismo audio

    def leer(t, velocidad):
        x, _ = tts.model([t], voz, int(e['pasos']), float(velocidad), 'es')
        x = np.asarray(x, np.float32).squeeze()
        if not np.isfinite(x).all() or np.sqrt(np.mean(x ** 2)) < 1e-3:
            raise RuntimeError('la voz ha devuelto un audio vacío')
        return x

    trozos, pausas = [], []
    for parrafo in [p.strip() for p in texto.splitlines() if p.strip()]:
        t = trocear(parrafo)
        trozos += t
        pausas += [float(e['pausa_frases'])] * (len(t) - 1) + [float(e['pausa_parrafos'])]
    partes = []
    for x, p in zip(leer_trozos(leer, trozos, tts.sample_rate, float(e['velocidad'])), pausas):
        partes += [x, np.zeros(int(p * tts.sample_rate), np.float32)]
    crudo, fino = os.path.join(tmp, f'v{i}.wav'), os.path.join(tmp, f'v{i}_44.wav')
    x = np.concatenate(partes[:-1])
    wavfile.write(crudo, tts.sample_rate, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', crudo, '-af', SUAVE, '-ar', str(SR), '-ac', '2', fino],
                   check=True)
    v = _cargar(fino)
    v = (v / (np.max(np.abs(v)) + 1e-9) * 0.9).astype(np.float32)
    _guardar_leido(guardado, v)
    return v


def _guardar_leido(ruta, v):
    os.makedirs(DIR_LEIDOS, exist_ok=True)
    for f in os.listdir(DIR_LEIDOS):               # solo interesan los de hoy
        vieja = os.path.join(DIR_LEIDOS, f)
        if time.time() - os.path.getmtime(vieja) > 86400:
            os.remove(vieja)
    np.save(ruta + '.tmp.npy', v)
    os.replace(ruta + '.tmp.npy', ruta)


GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/interactions'
GEMINI_DEFECTO = {'modelo': 'gemini-3.8-flash-tts', 'voz': 'Iapetus', 'estilo': ''}
GEMINI_MODELOS = ('gemini-3.8-flash-tts', 'gemini-3.8-flash-lite-tts')   # cada uno tiene su propio cupo diario
GEMINI_ESPERA = 30           # segundos entre peticiones: la parte gratuita tiene límite por minuto y por día
_gemini = {'ultima': 0.0}


def _pedir_gemini(cuerpo, clave, plazo=240):
    r = urllib.request.Request(GEMINI_URL, json.dumps(cuerpo).encode(),
                               {'x-goog-api-key': clave, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(r, timeout=plazo) as f:
        return json.load(f)


def _tts_gemini(texto, tmp, i, estilo, clave):
    """Lee un bloque con Gemini TTS. Un solo reintento: las peticiones gratis del día son pocas."""
    e = {**GEMINI_DEFECTO, **(estilo or {})}
    marca = hashlib.sha256(repr((texto, i, sorted((k, str(e[k])) for k in GEMINI_DEFECTO))).encode()).hexdigest()
    guardado = os.path.join(DIR_LEIDOS, 'g' + marca[:24] + '.npy')
    if os.path.exists(guardado):
        return np.load(guardado)
    contenido = {'type': 'text', 'text': texto}
    if e['estilo']:
        contenido['annotations'] = [{'type': 'speech_metadata', 'style': e['estilo']}]
    cuerpo = {'model': e['modelo'], 'input': [{'type': 'user_input', 'content': [contenido]}],
              'response_format': {'type': 'audio'}, 'generation_config': {'speech_config': [{'voice': e['voz']}]}}
    for intento in (1, 2):
        time.sleep(max(0.0, _gemini['ultima'] + GEMINI_ESPERA * (3 if intento == 2 else 1) - time.time()))
        _gemini['ultima'] = time.time()
        try:
            d = _pedir_gemini(cuerpo, clave)
            break
        except urllib.error.HTTPError as error:
            if error.code == 429 and 'perday' in error.read().decode('utf-8', 'replace').lower():
                raise RuntimeError('se ha acabado lo gratis de hoy') from None
            if intento == 2 or error.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f'Gemini responde {error.code}') from None
        except (urllib.error.URLError, TimeoutError) as error:
            if intento == 2:
                raise RuntimeError(f'Gemini no responde: {error}') from None
    audios = [c['data'] for p in d.get('steps', []) if p.get('type') == 'model_output'
              for c in p.get('content', []) if c.get('type') == 'audio' and c.get('data')]
    if not audios:
        raise RuntimeError('Gemini no ha devuelto audio')
    sr, x = wavfile.read(io.BytesIO(base64.b64decode(audios[-1])))
    x = recortar(x.astype(np.float32).reshape(len(x), -1)[:, 0] / 32768.0, sr, margen=0.1)
    ritmo = len(texto) * sr / max(len(x), 1)       # lo normal son unas 15 letras por segundo
    if not 9 <= ritmo <= 24:
        raise RuntimeError(f'la lectura de Gemini no cuadra con el guion ({ritmo:.0f} letras por segundo)')
    crudo, fino = os.path.join(tmp, f'g{i}.wav'), os.path.join(tmp, f'g{i}_44.wav')
    wavfile.write(crudo, sr, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', crudo, '-ar', str(SR), '-ac', '2', fino], check=True)
    v = _cargar(fino)
    v = (v / (np.max(np.abs(v)) + 1e-9) * 0.9).astype(np.float32)
    _guardar_leido(guardado, v)
    return v


def leer_gemini(textos, tmp, estilo, clave):
    """Todos los bloques con el mismo modelo, e igualados a la voz de referencia (`voz.gemini.referencia`)."""
    modelos = estilo.get('modelos') or GEMINI_MODELOS
    for n, modelo in enumerate(modelos):
        try:
            voces = [_tts_gemini(t, tmp, i, {**estilo, 'modelo': modelo}, clave) for i, t in enumerate(textos, 1)]
            break
        except RuntimeError as error:
            if n == len(modelos) - 1:
                raise
            print(f'· {modelo}: {error}; se prueba con {modelos[n + 1]}', flush=True)
    ref = estilo.get('referencia')
    return [igualar(v, ref) for v in voces] if ref else voces


BANDAS = (90, 180, 300, 450, 650, 950, 1400, 2000, 3000, 4500, 7000, 11000)


def color(x, sr):
    """Reparto de la energía por bandas, en decibelios respecto a su media: el timbre medio de la voz."""
    w = 2048
    t = np.lib.stride_tricks.sliding_window_view(x, w)[::w // 2] * np.hanning(w)
    e = np.abs(np.fft.rfft(t, axis=1)) ** 2
    total = e.sum(1)
    p = e[total > np.percentile(total, 40)].mean(0)
    f = np.fft.rfftfreq(w, 1 / sr)
    d = np.array([10 * np.log10(p[(f >= a) & (f < b)].mean() + 1e-12) for a, b in zip(BANDAS, BANDAS[1:])])
    return d - d.mean()


def referencia(v):
    """Color de una lectura que gusta, para guardarlo en el perfil."""
    return {'color': [round(float(d), 1) for d in color(v.mean(1).astype(np.float64), SR)]}


def partir_en_silencios(x, sr, cada=20.0):
    """Cortes en las pausas, en tramos de unos `cada` segundos: Gemini cambia de voz también dentro de una lectura."""
    n = int(sr * 0.02)
    nivel = np.sqrt(np.convolve(x ** 2, np.ones(n) / n, 'same'))
    cortes, desde = [0], 0
    while len(x) - desde > 1.5 * cada * sr:
        a, b = int(desde + 0.7 * cada * sr), int(desde + 1.3 * cada * sr)
        # el centro de la pausa más silenciosa y larga de la ventana
        suave = np.convolve(nivel[a:b], np.ones(int(sr * 0.25)) / int(sr * 0.25), 'same')
        desde = a + int(np.argmin(suave))
        cortes.append(desde)
    return list(zip(cortes, cortes[1:] + [len(x)]))


def igualar(v, ref, maximo_db=6.0):
    """Acerca el color y el volumen de cada tramo a los de la referencia, para que los bloques no parezcan grabados aparte.
    El tono no se toca: medido con huellas de voz, corregirlo hacía que sonara a otra persona."""
    x = v.mean(1).astype(np.float64)
    centros = np.sqrt(np.array(BANDAS[:-1]) * np.array(BANDAS[1:], float))
    salida = []
    for a, b in partir_en_silencios(x, SR):
        t = x[a:b]
        ganancia = np.clip(np.array(ref['color']) - color(t, SR), -maximo_db, maximo_db)
        f = np.fft.rfftfreq(1024, 1 / SR)
        curva = 10 ** (np.interp(np.log(np.maximum(f, 20)), np.log(centros), ganancia) / 20)
        filtro = np.roll(np.fft.irfft(curva), 512) * np.hanning(1024)
        t = np.convolve(t, filtro, 'same')
        fuerte = np.abs(t) > 0.02
        t *= 0.11 / (np.sqrt(np.mean(t[fuerte] ** 2)) + 1e-9) if fuerte.any() else 1.0
        n = min(int(SR * 0.01), len(t) // 2)
        t[:n] *= np.linspace(0, 1, n)
        t[len(t) - n:] *= np.linspace(1, 0, n)
        salida.append(t)
    y = np.concatenate(salida)
    y = (y / (np.max(np.abs(y)) + 1e-9) * 0.9).astype(np.float32)
    return np.stack([y, y], 1)


def locutar(textos, tmp, estilo=None, pronunciacion=None, clave_gemini=None):
    """Lee todos los bloques con la misma voz. Si una falla en alguno, los lee todos con la siguiente:
    Gemini → Supertonic → Piper."""
    e = estilo or {}
    motor = e.get('motor')
    if motor == 'gemini':
        try:
            if not clave_gemini:
                raise RuntimeError('falta gemini.txt en el repo de datos')
            return leer_gemini(textos, tmp, e.get('gemini') or {}, clave_gemini), 'gemini'
        except Exception as error:
            print(f'· AVISO: la voz de Google ha fallado ({error}); se usa Supertonic', flush=True)
    textos = [aplicar_pronunciacion(t, pronunciacion) for t in textos]
    if motor in ('gemini', 'supertonic'):
        try:
            return [_tts_supertonic(t, tmp, i, e) for i, t in enumerate(textos, 1)], 'supertonic'
        except Exception as error:
            print(f'· AVISO: Supertonic ha fallado ({error}); se usa la última reserva, Piper', flush=True)
        e = e.get('reserva') or {}
    descargar_voz()
    return [_tts(t, tmp, i, e) for i, t in enumerate(textos, 1)], 'piper'


def _tts(texto, tmp, i, estilo=None):
    e = {**ESTILO_DEFECTO, **(estilo or {})}
    crudo, fino = os.path.join(tmp, f'v{i}.wav'), os.path.join(tmp, f'v{i}_44.wav')
    subprocess.run([sys.executable, '-m', 'piper', '-m', MODELO, '-f', crudo,
                    '--sentence-silence', str(e['pausa_frases']),
                    '--length-scale', str(1 / e['velocidad']), '--noise-scale', str(e['expresividad']),
                    '--noise-w-scale', str(e['ritmo_variable'])],
                   input=texto.encode(), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    filtros = []
    if e['tono'] != 1.0:   # sube o baja el tono sin cambiar la duración
        filtros.append(f"asetrate=22050*{e['tono']},aresample=22050,atempo={1 / e['tono']:.4f}")
    if e['procesado_radio']:
        filtros.append(RADIO)
    af = ['-af', ','.join(filtros)] if filtros else []
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', crudo, *af, '-ar', str(SR), '-ac', '2', fino], check=True)
    v = _cargar(fino)
    return v / (np.max(np.abs(v)) + 1e-9) * 0.9


def _sobre_base(voz, base, entrada=1.0, salida=1.2, nivel=0.16, realce=True, abierto=None, desfase=0, hasta=None):
    L = len(voz) + int((entrada + salida) * SR)
    if abierto:
        llena = np.zeros((L, 2), np.float32)
        llena[int(entrada * SR):int(entrada * SR) + len(voz)] = voz
        b = _hueco(llena, base, nivel, abierto, desfase)
        realce = False
    else:
        b = np.tile(base, (int(np.ceil(L / len(base))), 1))[:L] * nivel
    fi, fo = int(min(0.4, entrada) * SR), int(salida * SR)
    b[:fi] *= np.linspace(0, 1, fi)[:, None]
    b[-fo:] *= np.linspace(1, 0, fo)[:, None]
    s = int(entrada * SR)
    if realce:   # tras la sintonía, la base suena más antes de que entre la voz
        r = np.ones(L)
        r[:s] = np.linspace(2.2, 1.0, s)
        b *= r[:, None]
    if hasta is not None:   # segundo de la voz en que el fondo deja sitio a la canción
        t = np.arange(L) / SR - entrada
        b *= np.clip(1 - (t - hasta) / 2.0, 0, 1)[:, None]
    b[s:s + len(voz)] += voz
    return b


def _hueco(voz, base, nivel, abierto, desfase):
    """Fondo que se aparta mientras se habla, sobre todo en la zona de la voz, y vuelve en las pausas largas."""
    from scipy.signal import butter, sosfiltfilt
    L = len(voz)
    b = np.take(base, np.arange(desfase, desfase + L), axis=0, mode='wrap')
    medios = sosfiltfilt(butter(1, [350, 2600], 'band', fs=SR, output='sos'), b, axis=0)
    habla = (np.abs(voz).max(1) > 0.03).astype(float)
    paso = SR // 100
    h = habla[:L // paso * paso].reshape(-1, paso).max(1) if L >= paso else np.zeros(1)
    e, y = np.zeros(len(h)), 0.0
    for i, k in enumerate(h):                      # baja en 0,15 s y vuelve en algo más de 1 s
        y += (k - y) * (0.065 if k > y else 0.009)
        e[i] = y
    e = np.interp(np.arange(L), np.arange(len(e)) * paso, e)[:, None]
    return (b - medios * 0.6 * e) * (abierto + (nivel - abierto) * e)


def _solapar(a, b, seg):
    k = int(seg * SR)
    out = np.concatenate([a, np.zeros((len(b) - k, 2), np.float32)])
    out[len(a) - k:] += b
    return out


def _mp3(x, path, tmp):
    """Sube todo por igual hasta -14 LUFS y frena solo los picos. (`loudnorm` a una pasada subía las partes
    flojas y dejaba la música de la entrada tan alta como la voz.)"""
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.95
    w = os.path.join(tmp, 'x.wav')
    wavfile.write(w, SR, (x * 32767).astype(np.int16))
    sube = -14 - (loudness(w) or -14)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', w,
                    '-af', f'volume={sube:.2f}dB,alimiter=limit=0.82:attack=5:release=80:level=disabled',
                    '-ar', str(SR), '-codec:a', 'libmp3lame', '-q:a', '3', path], check=True)


MARCA_CANCION = re.compile(r'^[ \t]*\[canci[oó]n\][ \t]*\n?', re.I | re.M)
SECCION_MAX = 75.0           # segundos: más tiempo por debajo de la voz se come la canción


def separar_marca(texto):
    """Quita la línea `[canción]` de un guion. Devuelve el texto que se lee y lo que va sobre la canción (o None)."""
    m = MARCA_CANCION.search(texto)
    if not m:
        return texto.strip(), None
    sobre = MARCA_CANCION.sub('', texto[m.end():]).strip()
    return MARCA_CANCION.sub('', texto).strip(), sobre or None


def momento_de_la_cancion(v, texto, maximo=14.0, minimo=3.5, sobre=None):
    """Segundo de la lectura en que el locutor empieza a presentar la canción: ahí entra la música por debajo.
    La presentación es el último párrafo (o sus últimas frases, si es largo). El sitio se calcula por la proporción de
    letras y se ajusta a la pausa más clara de alrededor. None si no hay manera de saberlo.
    Con `sobre` (lo que va tras la marca `[canción]`), la música entra ahí aunque sea una sección entera."""
    texto = texto.strip()
    dura = len(v) / SR
    if not texto or dura < minimo * 2:
        return None
    ritmo = dura / len(texto)
    frases = re.split(r'(?<=[.!?…])\s+', texto.split('\n')[-1].strip())
    while len(frases) > 1 and len(' '.join(frases)) * ritmo > maximo:
        frases.pop(0)
    if sobre:
        frases, maximo = [sobre], SECCION_MAX
    quedan = min(max(len(' '.join(frases)) * ritmo, minimo), maximo)
    margen = max(2.5, quedan * 0.08)               # cuanto más largo, menos exacto es el cálculo por letras
    paso = SR // 100
    nivel = np.abs(v).reshape(len(v), -1).max(1)[:len(v) // paso * paso].reshape(-1, paso).max(1)
    mejor, inicio = None, None
    for i, callado in enumerate(np.append(nivel < 0.03, False)):
        if callado and inicio is None:
            inicio = i
        elif not callado and inicio is not None:
            t, largo, inicio = inicio / 100, (i - inicio) / 100, None
            lejos = abs(t + largo / 2 - (dura - quedan))
            if largo >= 0.12 and lejos <= margen and dura - t >= minimo and (mejor is None or largo - 0.3 * lejos / margen > mejor[0]):
                mejor = (largo - 0.3 * lejos / margen, t)
    return round(mejor[1] if mejor else dura - quedan, 2)


OIDO = ('Systran/faster-whisper-base', 'ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66')   # modelo que transcribe, con versión fija
_oido = {}


def _palabras(texto):
    import unicodedata
    t = ''.join(c for c in unicodedata.normalize('NFD', texto.lower()) if not unicodedata.combining(c))
    return re.findall(r'[a-z0-9]+', t)


def encajar(dichas, buscadas, minimo=0.6):
    """dichas: [(palabra, segundo)]. Segundo en que empiezan las palabras buscadas, o None si no se reconocen con claridad."""
    import difflib
    n, mejor = len(buscadas), (minimo, None)
    for i in range(len(dichas) - n + 1):
        tramo = [p for p, _ in dichas[i:i + n]]
        parecido = difflib.SequenceMatcher(None, ' '.join(tramo), ' '.join(buscadas)).ratio()
        primera = difflib.SequenceMatcher(None, tramo[0], buscadas[0]).ratio()
        if parecido + 0.1 * primera > mejor[0]:
            mejor = (parecido + 0.1 * primera, dichas[i][1])
    return mejor[1]


def oir_inicio(v, texto, sobre, palabras=8):
    """Escucha la lectura alrededor de donde debería empezar la presentación y devuelve el segundo exacto. None si no puede."""
    try:
        from scipy.signal import resample_poly
        if 'm' not in _oido:
            from faster_whisper import WhisperModel
            _oido['m'] = WhisperModel(OIDO[0], device='cpu', compute_type='int8', revision=OIDO[1])
        dura = len(v) / SR
        espera = dura * (1 - len(sobre) / len(texto))
        a, b = max(0.0, espera - 15), min(dura, espera + 15)
        x = resample_poly(v[int(a * SR):int(b * SR)].mean(1), 160, 441).astype(np.float32)
        dichas = [(p, a + w.start) for s in _oido['m'].transcribe(x, language='es', word_timestamps=True)[0]
                  for w in s.words for p in _palabras(w.word)]
        t = encajar(dichas, _palabras(sobre)[:palabras])
    except Exception as e:                         # es una ayuda: sin ella queda el cálculo por letras
        print(f'· AVISO: no se pudo escuchar la lectura para colocar la canción ({e}); se calcula por letras', flush=True)
        return None
    if t is None:
        return None
    paso = SR // 100                               # retrocede hasta donde empieza el silencio de antes de esa palabra
    nivel = np.abs(v[:int((t + 0.15) * SR) // paso * paso]).max(1).reshape(-1, paso).max(1) < 0.03
    fin = next((i for i in range(len(nivel) - 1, max(0, len(nivel) - 90), -1) if nivel[i]), None)
    if fin is None:
        return round(max(0.0, t - 0.1), 2)
    while fin > 0 and nivel[fin - 1]:
        fin -= 1
    return round(fin / 100, 2)


def entrada_de_la_cancion(v, texto, sobre=None):
    """Dónde entra la música: escuchando la lectura y, si no se puede, con el cálculo por letras."""
    if len(v) / SR < 7:
        return None
    oido = oir_inicio(v, texto, sobre or texto.strip().split('\n')[-1])
    if oido is not None and 3.5 <= len(v) / SR - oido <= SECCION_MAX:
        return oido
    return momento_de_la_cancion(v, texto, sobre=sobre)


COLA_INDICATIVO = 3.4        # segundos finales del indicativo (el eco) que suenan ya sobre la sintonía
CORTE_SINTONIA = 3.6         # con indicativo, la sintonía empieza más adelante: así la voz no tarda en entrar


def cargar_indicativo(ruta, tmp):
    """El indicativo es un extra: si falta o no se puede leer, la sesión abre con la sintonía de siempre."""
    if not ruta:
        return None
    try:
        wav = os.path.join(tmp, 'indicativo.wav')
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', ruta, '-ar', str(SR), '-ac', '2', wav], check=True)
        x = _cargar(wav)
        if not 2 <= len(x) / SR <= 15:
            raise ValueError(f'dura {len(x) / SR:.0f} s')
        return x
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f'· AVISO: la sesión sale sin indicativo ({e})', flush=True)
        return None


def _fuerza(x):
    """Volumen de las partes habladas: el de los tramos más fuertes, sin contar pausas ni ecos."""
    p = SR // 20
    r = np.sqrt(np.mean(x[:len(x) // p * p].reshape(-1, p * x.shape[1]) ** 2, axis=1))
    return float(np.percentile(r, 85)) + 1e-9


def abrir_con_indicativo(indicativo, sintonia, voz):
    """Indicativo con la misma fuerza que la voz, y la sintonía entrando por debajo de su eco."""
    a = indicativo * min(_fuerza(voz) / _fuerza(indicativo), 0.98 / (np.max(np.abs(indicativo)) + 1e-9))
    b = sintonia[int(CORTE_SINTONIA * SR):].copy()
    k = min(int(1.5 * SR), len(b))
    b[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
    desde = max(0, len(a) - int(COLA_INDICATIVO * SR))
    x = np.zeros((max(len(a), desde + len(b)), 2), np.float32)
    x[:len(a)] += a
    x[desde:desde + len(b)] += b
    return x


def montar_bloques(textos, dir_musica, dir_salida, pronunciacion=None, estilo=None, contexto=None, clave_gemini=None):
    """textos: un guion por bloque. contexto: por bloque, {'entrada': 'sintonia'|'dial'|'nada',
    'salida': 'cortinilla'|'cierre'|'nada'} (ver radio.contexto_bloques). Devuelve las rutas de los MP3 y,
    por bloque, el segundo en que debe entrar la canción siguiente por debajo de la voz (o None).

    - entrada 'sintonia': solo cuando las noticias abren la sesión. Si se viene de una canción, la voz
      entra directamente (la canción anterior ya hace de música) con la base suave por debajo.
    - entrada 'dial' si se viene de otro bloque: suena el ruido de buscar la emisora.
    - salida 'cancion' si después suena una canción: el fondo se va cuando se presenta y el audio acaba con su voz,
      porque la web ya la está poniendo por debajo. 'cortinilla' es lo mismo con un soplo al final y sin solape, 'cierre' si es lo último, 'nada' si sigue otro bloque.
    """
    intro, cortinilla, base, cierre = (_cargar(os.path.join(dir_musica, f'{k}.wav'))
                                       for k in ('intro', 'stinger', 'bed', 'outro'))
    os.makedirs(dir_salida, exist_ok=True)
    n = len(textos)
    noche = (estilo or {}).get('fondo') == 'noche'
    contexto = contexto or [{'entrada': 'sintonia' if i == 0 else 'nada',
                             'salida': 'cierre' if i == n - 1 else 'cortinilla'} for i in range(n)]
    rutas, pies = [], []
    textos, sobre = zip(*map(separar_marca, textos))
    with tempfile.TemporaryDirectory() as tmp:
        voces, motor = locutar(textos, tmp, estilo, pronunciacion, clave_gemini)
        print(f'· voz usada: {motor}', flush=True)
        indicativo = cargar_indicativo((estilo or {}).get('indicativo'), tmp)
        for i, (voz, ctx) in enumerate(zip(voces, contexto), 1):
            entra = entrada_de_la_cancion(voz, textos[i - 1], sobre[i - 1]) if ctx['salida'] == 'cancion' else None
            # fondo «noche»: se aparta al hablar. El primer bloque sigue donde acaba la sintonía (8 s menos 1,6 de cruce)
            # y los demás empiezan en otro punto, para que no suenen igual
            mezcla = {'nivel': 0.13, 'abierto': 0.21, 'desfase': int((6.4 + (i - 1) * 37) * SR)} if noche else {}
            if entra is not None:
                mezcla |= {'hasta': entra, 'salida': 0.3}
            if ctx['entrada'] == 'sintonia':
                abre = intro * 0.6 if indicativo is None else abrir_con_indicativo(indicativo, intro * 0.6, voz)
                x = _solapar(abre, _sobre_base(voz, base, **mezcla), 1.6)
            elif ctx['entrada'] == 'dial':
                x = _solapar(dial(semilla=i), _sobre_base(voz, base, entrada=0.45, realce=False, **mezcla), 0.9)
            else:
                x = _sobre_base(voz, base, entrada=0.3, realce=False, **mezcla)
            salida = {'cierre': cierre * 0.6, 'cortinilla': cortinilla * 0.7}.get(ctx['salida'])
            if salida is not None:
                x = _solapar(x, salida, 0.4)
            pies.append(None if entra is None else round((len(x) - len(voz)) / SR - 0.3 + entra, 2))
            ruta = os.path.join(dir_salida, f'noticias-{i}.mp3')
            _mp3(x, ruta, tmp)
            rutas.append(ruta)
    return rutas, pies


def loudness(path):
    """Devuelve el volumen integrado (LUFS) de un archivo de audio."""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-af', 'ebur128', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr)
    return float(m[-1]) if m else None


def duracion(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0
