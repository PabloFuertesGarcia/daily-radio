"""Voz y montaje de los bloques de noticias.

- Voz principal: Supertonic 3, con una mezcla de sus voces (perfil.yaml → voz.mezcla). El paquete fija la versión
  exacta del modelo que descarga de Hugging Face.
- Voz de reserva: `davefx` (Piper), con huella comprobada. Entra sola si la principal falla.
- Aplica el diccionario de pronunciación (data/pronunciacion.yaml) antes de leer el texto.
- Monta cada bloque: sintonía o cortinilla + voz sobre base musical + cortinilla o cierre.
- Normaliza el volumen a -14 LUFS (el nivel de YouTube) para que no haya saltos con las canciones.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

import numpy as np
from scipy.io import wavfile

from comun import CACHE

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


def _tts_supertonic(texto, tmp, i, estilo=None):
    """Lee un bloque. Guarda cada bloque ya leído: si el proceso se corta, al repetirlo sigue donde estaba."""
    e = {**SUPERTONIC_DEFECTO, **(estilo or {})}
    marca = hashlib.sha256(repr((texto, i, sorted((k, str(e[k])) for k in SUPERTONIC_DEFECTO), SUAVE)).encode()).hexdigest()
    guardado = os.path.join(DIR_LEIDOS, marca[:24] + '.npy')
    if os.path.exists(guardado):
        return np.load(guardado)
    tts = cargar_supertonic()
    voz = mezclar_estilos([tts.get_voice_style(n) for n in e['mezcla']], list(e['mezcla'].values()))
    np.random.seed(1000 + i)                       # mismo guion → mismo audio
    partes = []
    for parrafo in [p.strip() for p in texto.splitlines() if p.strip()]:
        x, _ = tts.synthesize(parrafo, voice_style=voz, total_steps=int(e['pasos']), speed=float(e['velocidad']),
                              silence_duration=float(e['pausa_frases']), lang='es')
        x = np.asarray(x, np.float32).squeeze()
        if not np.isfinite(x).all() or np.sqrt(np.mean(x ** 2)) < 1e-3:
            raise RuntimeError('la voz ha devuelto un audio vacío')
        partes += [x, np.zeros(int(float(e['pausa_parrafos']) * tts.sample_rate), np.float32)]
    crudo, fino = os.path.join(tmp, f'v{i}.wav'), os.path.join(tmp, f'v{i}_44.wav')
    x = np.concatenate(partes[:-1])
    wavfile.write(crudo, tts.sample_rate, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', crudo, '-af', SUAVE, '-ar', str(SR), '-ac', '2', fino],
                   check=True)
    v = _cargar(fino)
    v = (v / (np.max(np.abs(v)) + 1e-9) * 0.9).astype(np.float32)
    os.makedirs(DIR_LEIDOS, exist_ok=True)
    for f in os.listdir(DIR_LEIDOS):               # solo interesan los de hoy
        ruta = os.path.join(DIR_LEIDOS, f)
        if time.time() - os.path.getmtime(ruta) > 86400:
            os.remove(ruta)
    np.save(guardado + '.tmp.npy', v)
    os.replace(guardado + '.tmp.npy', guardado)
    return v


def locutar(textos, tmp, estilo=None):
    """Lee todos los bloques con la misma voz. Si la principal falla en alguno, los lee todos con la de reserva."""
    e = estilo or {}
    if e.get('motor') == 'supertonic':
        try:
            return [_tts_supertonic(t, tmp, i, e) for i, t in enumerate(textos, 1)], 'supertonic'
        except Exception as error:
            print(f'· AVISO: la voz principal ha fallado ({error}); se usa la de reserva', flush=True)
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


def _sobre_base(voz, base, entrada=1.0, salida=1.2, nivel=0.16, realce=True):
    L = len(voz) + int((entrada + salida) * SR)
    b = np.tile(base, (int(np.ceil(L / len(base))), 1))[:L] * nivel
    fi, fo = int(min(0.4, entrada) * SR), int(salida * SR)
    b[:fi] *= np.linspace(0, 1, fi)[:, None]
    b[-fo:] *= np.linspace(1, 0, fo)[:, None]
    s = int(entrada * SR)
    if realce:   # tras la sintonía, la base suena más antes de que entre la voz
        r = np.ones(L)
        r[:s] = np.linspace(2.2, 1.0, s)
        b *= r[:, None]
    b[s:s + len(voz)] += voz
    return b


def _solapar(a, b, seg):
    k = int(seg * SR)
    out = np.concatenate([a, np.zeros((len(b) - k, 2), np.float32)])
    out[len(a) - k:] += b
    return out


def _mp3(x, path, tmp):
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.95
    w = os.path.join(tmp, 'x.wav')
    wavfile.write(w, SR, (x * 32767).astype(np.int16))
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', w, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11',
                    '-ar', str(SR), '-codec:a', 'libmp3lame', '-q:a', '3', path], check=True)


def montar_bloques(textos, dir_musica, dir_salida, pronunciacion=None, estilo=None, contexto=None):
    """textos: un guion por bloque. contexto: por bloque, {'entrada': 'sintonia'|'nada',
    'salida': 'cortinilla'|'cierre'|'nada'} (ver radio.contexto_bloques). Devuelve las rutas de los MP3.

    - entrada 'sintonia': solo cuando las noticias abren la sesión. Si se viene de una canción, la voz
      entra directamente (la canción anterior ya hace de música) con la base suave por debajo.
    - salida 'cortinilla' si después suena una canción, 'cierre' si es lo último, 'nada' si sigue otro bloque.
    """
    intro, cortinilla, base, cierre = (_cargar(os.path.join(dir_musica, f'{k}.wav'))
                                       for k in ('intro', 'stinger', 'bed', 'outro'))
    os.makedirs(dir_salida, exist_ok=True)
    n = len(textos)
    contexto = contexto or [{'entrada': 'sintonia' if i == 0 else 'nada',
                             'salida': 'cierre' if i == n - 1 else 'cortinilla'} for i in range(n)]
    rutas = []
    with tempfile.TemporaryDirectory() as tmp:
        voces, _ = locutar([aplicar_pronunciacion(t, pronunciacion) for t in textos], tmp, estilo)
        for i, (voz, ctx) in enumerate(zip(voces, contexto), 1):
            if ctx['entrada'] == 'sintonia':
                x = _solapar(intro * 0.6, _sobre_base(voz, base), 1.6)
            else:
                x = _sobre_base(voz, base, entrada=0.3, realce=False)
            salida = {'cierre': cierre * 0.6, 'cortinilla': cortinilla * 0.7}.get(ctx['salida'])
            if salida is not None:
                x = _solapar(x, salida, 0.4)
            ruta = os.path.join(dir_salida, f'noticias-{i}.mp3')
            _mp3(x, ruta, tmp)
            rutas.append(ruta)
    return rutas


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
