"""Música de fondo de las noticias: un pad etéreo y sostenido, sin melodía ni ritmo.

Uso directo: python3 src/musica.py CARPETA_SALIDA
Normalmente se llama desde `radio.py preparar`. Es determinista (semilla fija): siempre genera los
mismos archivos, así que no hace falta guardarlos en el repositorio. Si cambias el sonido, sube VERSION
para que `preparar` lo regenere aunque haya una copia antigua en la caché.

Sonido: un acorde abierto que se sostiene sin cambiar (quintas y novena), hecho de muchas voces
ligeramente desafinadas que baten despacio y se abren y cierran de brillo; un destello cristalino agudo;
un grave profundo que respira; un poco de aire, y una reverberación muy larga. Sin melodía, sin cambios de
acorde y sin percusión. Todo sintetizado aquí; no hay muestras. Es un sonido original.

Hay dos fondos (`perfil.yaml → voz.fondo`): `etereo`, el de arriba, y `noche`: unas pocas
notas cortas que se pierden en un eco de oído a oído, sobre un acorde lejano. Dura 80 s y se aparta cuando se habla.
`dial()` es el ruido de sintonizar que separa dos bloques seguidos.

Archivos: intro.wav (abre la sesión), stinger.wav (paso a una canción), bed.wav (fondo en bucle, sin
costuras) y outro.wav (cierre).
"""
import os
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

VERSION = 'etereo-1'
SR = 44100
BUCLE = 32.0                      # segundos del fondo en bucle
NIVELES = {'bed': -18.0, 'intro': -19.0, 'stinger': -21.0, 'outro': -16.0}   # RMS en dBFS (≈ -17, -14, -15 y -14 LUFS)


def n(s):
    return int(round(s * SR))


def lp(x, fc, o=2):
    return sosfilt(butter(o, fc, 'low', fs=SR, output='sos'), x, axis=0)


def bp(x, lo, hi, o=2):
    return sosfilt(butter(o, [lo, hi], 'band', fs=SR, output='sos'), x, axis=0)


def ruido_rosa_periodico(L, rng, lo, hi):
    """Ruido rosa limitado a una banda y periódico en L muestras (el bucle no tiene costura)."""
    f = np.fft.rfftfreq(L, 1 / SR)
    espectro = rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))
    forma = np.where((f >= lo) & (f <= hi), 1 / np.sqrt(np.maximum(f, 1)), 0)
    # bordes suaves de la banda
    forma *= np.clip((f - lo * 0.8) / (lo * 0.4 + 1e-9), 0, 1) * np.clip((hi * 1.25 - f) / (hi * 0.5), 0, 1)
    x = np.fft.irfft(espectro * forma, L)
    return x / (np.std(x) + 1e-12)


def lfo(L, ciclos, fase=0.0, prof=1.0):
    """Oscilación lenta con un número entero de ciclos en L (para que el bucle cierre)."""
    t = np.arange(L) / L
    return 1 - prof * 0.5 * (1 - np.cos(2 * np.pi * ciclos * t + fase))


def capa_aire(L, rng):
    # menos energía entre 600 y 4000 Hz, que es donde está la voz: el aire envuelve sin tapar lo que se dice
    bandas = [((180, 600), 1.0, 1, 0.3), ((600, 1600), 0.38, 2, 1.7),
              ((1600, 4200), 0.16, 3, 3.1), ((5500, 11000), 0.12, 1, 4.6)]
    out = np.zeros((L, 2))
    for (lo, hi), g, ciclos, fase in bandas:
        for c in range(2):
            out[:, c] += ruido_rosa_periodico(L, rng, lo, hi) * g * lfo(L, ciclos, fase + c * 0.9, 0.85)
    return out


def _seno_periodico(f, L, fase):
    paso = SR / L                                   # frecuencias con un número entero de ciclos por bucle
    f = round(f / paso) * paso
    return np.sin(2 * np.pi * f * np.arange(L) / SR + fase)


def capa_pad(L, rng):
    """Acorde sostenido (re, la, mi, la, mi, si): voces desafinadas por síntesis aditiva, con brillo que respira."""
    voces = [73.42, 110.0, 164.81, 220.0, 329.63, 493.88]
    ganancia = [0.55, 0.75, 0.8, 0.6, 0.45, 0.3]
    desafines = [(-7, 0.15), (0, 0.5), (6, 0.85)]          # cents y posición en el estéreo
    brillo = lfo(L, 2, 1.2, 0.7)                             # los armónicos altos se abren y cierran
    out = np.zeros((L, 2))
    for f0, g in zip(voces, ganancia):
        for cents, pan in desafines:
            f = f0 * 2 ** (cents / 1200)
            mono = np.zeros(L)
            for k in range(1, 13):
                if f * k > 3200:
                    break
                amp = 1 / k ** 1.7
                onda = _seno_periodico(f * k, L, rng.random() * 6.28) * amp
                mono += onda * (brillo if k > 2 else 1.0)
            out[:, 0] += mono * g * np.cos(pan * np.pi / 2)
            out[:, 1] += mono * g * np.sin(pan * np.pi / 2)
    return out / np.max(np.abs(out))


def capa_cristal(L, rng):
    """Destello agudo: senos puros muy altos que aparecen y desaparecen despacio."""
    out = np.zeros((L, 2))
    for i, f in enumerate((1318.5, 1760.0, 1975.5, 2637.0)):
        for c in range(2):
            out[:, c] += _seno_periodico(f * (1 + 0.0007 * (c * 2 - 1)), L, rng.random() * 6.28) \
                * lfo(L, 1 + i % 3, i * 1.9 + c, 0.95) / (1 + i)
    return out / np.max(np.abs(out))


def capa_grave(L, rng):
    """Grave profundo que se hincha y se recoge."""
    x = _seno_periodico(36.71, L, 0) + 0.4 * _seno_periodico(73.42, L, 1.0)
    return np.stack([x, x], 1) * lfo(L, 1, 0.0, 0.6)[:, None] / 1.4


def ir_reverb(seg, rng):
    L = n(seg)
    t = np.arange(L) / SR
    ir = rng.standard_normal((L, 2)) * np.exp(-t * (6.9 / seg))[:, None]
    ir = lp(ir, 5000)
    ir[:n(0.02)] = 0
    return ir / np.sqrt(np.sum(ir ** 2, axis=0))


def reverb_circular(x, ir, mezcla):
    """Reverberación por convolución circular: la cola del final vuelve al principio del bucle."""
    L = len(x)
    y = np.stack([np.fft.irfft(np.fft.rfft(x[:, c]) * np.fft.rfft(ir[:, c], L), L) for c in range(2)], 1)
    return x * (1 - mezcla) + y * mezcla


def reverb(x, ir, mezcla):
    y = np.stack([fftconvolve(x[:, c], ir[:, c])[:len(x)] for c in range(2)], 1)
    return x * (1 - mezcla) + y * mezcla


def soplo(seg, rng, subida=0.65):
    """Barrido de aire que se abre y se cierra (sin tono): sustituye a las cortinillas musicales."""
    L = n(seg)
    x = rng.standard_normal((L, 2))
    out = np.zeros((L, 2))
    trozos = 64
    for i in range(trozos):
        a, b = L * i // trozos, L * (i + 1) // trozos
        p = i / trozos
        k = p / subida if p < subida else 1 - (p - subida) / (1 - subida)
        fc = 250 + 5200 * k ** 2
        out[a:b] = bp(x[a:b], fc * 0.6, min(fc * 1.6, 16000))
    t = np.arange(L) / L
    env = np.where(t < subida, (t / subida) ** 2.2, ((1 - t) / (1 - subida)) ** 1.6)
    return out * env[:, None]


def nivel(x, dbfs):
    rms = np.sqrt(np.mean(x ** 2)) + 1e-12
    return x * (10 ** (dbfs / 20) / rms)


def fundido(x, entrada=0.0, salida=0.0):
    x = x.copy()
    if entrada:
        k = n(entrada)
        x[:k] *= (np.linspace(0, 1, k) ** 2)[:, None]
    if salida:
        k = n(salida)
        x[-k:] *= (np.linspace(1, 0, k) ** 1.5)[:, None]
    return x


def guardar(path, x):
    x = np.clip(x, -0.98, 0.98)
    wavfile.write(path, SR, (x * 32767).astype(np.int16))


def version(fondo='etereo'):
    return VERSION_NOCHE if fondo == 'noche' else VERSION


# ---------- «noche»: notas cortas y sueltas que se pierden en el eco, sobre un acorde lejano ----------
VERSION_NOCHE = 'noche-2'
BUCLE_NOCHE = 80.0
NIVELES_NOCHE = {'bed': -20.3, 'intro': -24.0, 'stinger': -27.0, 'outro': -23.0}
ACORDES_NOCHE = [(50, 57, 60, 64), (53, 57, 60, 64), (48, 55, 59, 64), (45, 52, 57, 64)]      # notas MIDI
# (segundo, nota MIDI, fuerza): pocas y separadas, para que cada una tenga sitio
GOTAS_NOCHE = [(1, 76, .8), (2.5, 72, .5), (9, 69, .7), (16, 71, .6), (22, 72, .8), (23.5, 76, .5), (30, 67, .6), (37, 72, .6),
               (43, 71, .8), (44.5, 67, .5), (51, 64, .6), (58, 71, .6), (63, 69, .8), (64.5, 76, .45), (72, 72, .6)]
MEZCLA_NOCHE = {'gotas': 0.30, 'colchon': 0.55, 'aire': 0.05}


def _hz(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def _poner(out, x, seg, g, pan):
    """Suma un sonido en un punto del bucle; lo que se sale por el final sigue por el principio."""
    i = (np.arange(len(x)) + n(seg)) % len(out)
    np.add.at(out[:, 0], i, x * g * np.cos(pan * np.pi / 2))
    np.add.at(out[:, 1], i, x * g * np.sin(pan * np.pi / 2))


def _lp_bucle(x, fc, o=2):
    return lp(np.concatenate([x, x]), fc, o)[len(x):]


def eco(x, seg, veces, g, corte):
    """Eco de un oído al otro; cada repetición llega más floja y más apagada."""
    total, r = x.copy(), x
    for i in range(1, veces + 1):
        r = _lp_bucle(np.roll(r, n(seg), axis=0)[:, ::-1], corte * 0.86 ** i, 1) * g
        total = total + r
    return total


def _lejos(x, rng, cola, mezcla, corte):
    ir = ir_reverb(cola, rng)
    ir[:n(0.06)] = 0
    return _lp_bucle(reverb_circular(x, ir, mezcla), corte)


def capa_gotas(L, rng):
    out = np.zeros((L, 2))
    t = np.arange(n(0.55)) / SR
    env = np.clip(t / 0.012, 0, 1) ** 1.5 * np.exp(-np.maximum(0, t - 0.012) * 11) * np.clip((0.55 - t) / 0.1, 0, 1)
    for seg, midi, v in GOTAS_NOCHE:
        w = 2 * np.pi * _hz(midi) * t
        x = np.sin(w + 0.45 * np.exp(-t * 9) * np.sin(w)) + 0.25 * np.sin(w / 2)
        _poner(out, x * env, seg, v, 0.28 if rng.random() < 0.5 else 0.72)
    return _lejos(eco(out, 1.5, 9, 0.74, 2600), rng, 6.0, 0.55, 2100)


def capa_colchon(L, rng):
    out = np.zeros((L, 2))
    dura = L / SR / len(ACORDES_NOCHE)
    t = np.arange(n(dura * 1.7)) / SR
    env = np.sin(np.pi * t / t[-1]) ** 1.5
    for c, acorde in enumerate(ACORDES_NOCHE):
        for j, midi in enumerate(acorde):
            x = sum(np.sin(2 * np.pi * _hz(midi) * k * t * (1 + d)) / k ** 2.4 for k in (1, 2, 3) for d in (-.0022, .0022))
            _poner(out, x * env, c * dura - dura * 0.35, 0.5, 0.2 + 0.2 * j)
    return _lejos(out, rng, 7.5, 0.8, 900)


def fondo_noche(rng):
    L = n(BUCLE_NOCHE)
    aire = np.stack([ruido_rosa_periodico(L, rng, 250, 3500) for _ in range(2)], 1) * lfo(L, 2, 1.0, 0.6)[:, None]
    capas = {'gotas': capa_gotas(L, rng), 'colchon': capa_colchon(L, rng), 'aire': aire}
    return sum(x / np.std(x) * MEZCLA_NOCHE[k] for k, x in capas.items())


def dial(seg=1.5, semilla=0):
    """Ruido de buscar una emisora: suena entre dos bloques seguidos."""
    r = np.random.default_rng(100 + semilla)
    L = n(seg)
    t = np.arange(L) / SR
    u = t / seg
    ruido = bp(r.standard_normal(L), 350, 3200, 4)
    ruido /= np.max(np.abs(ruido))
    f = 1900 * np.exp(-((u - .15) / .35) * 1.1) + 260 + 90 * np.sin(2 * np.pi * 3 * t)
    silbido = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-((u - .45) / .22) ** 2)
    x = (0.20 * ruido * (0.65 + 0.35 * np.sin(2 * np.pi * (5 * t + 2 * np.sin(3 * t)))) + 0.055 * silbido) \
        * np.clip(np.minimum(u / .12, (1 - u) / .25), 0, 1)
    return np.stack([x, x], 1).astype(np.float32)


def generar(out, fondo='etereo'):
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(23)
    noche = fondo == 'noche'
    niveles = NIVELES_NOCHE if noche else NIVELES
    ir = ir_reverb(7.5, rng)
    if noche:
        bed = fondo_noche(rng)
        L = len(bed)
    else:
        L = n(BUCLE)
        capas = [(capa_pad(L, rng), 0.62), (capa_cristal(L, rng), 0.13), (capa_grave(L, rng), 0.22), (capa_aire(L, rng), 0.12)]
        textura = sum(c / np.std(c) * g for c, g in capas)
        bed = reverb_circular(textura, ir, 0.7)
        bed = lp(np.concatenate([bed, bed]), 7500)[L:]   # filtrar sobre dos vueltas para no dejar costura
    guardar(f'{out}/bed.wav', nivel(bed, niveles['bed']))
    # de qué segundo del bucle sale cada pieza (en «noche», donde hay notas) y cuánto soplo lleva
    desde = {'intro': 0.0, 'stinger': 42.6, 'outro': 21.5} if noche else {'intro': 3.0, 'stinger': 5.0, 'outro': 11.0}
    aire = 0.4 if noche else 1.0

    def tramo(seg, desde=0.0):
        k0 = n(desde)
        return np.concatenate([bed] * int(np.ceil((k0 + n(seg)) / L + 1)))[k0:k0 + n(seg)]

    # Sintonía: el ambiente aparece desde el silencio con un soplo que se abre
    s = soplo(5.5, rng, 0.75)
    intro = tramo(8.0, desde['intro'])
    t = np.arange(len(intro)) / SR
    intro = lp(intro, 900) * np.clip(1 - t / 4.5, 0, 1)[:, None] + intro * np.clip(t / 4.5, 0, 1)[:, None]
    intro = fundido(intro, entrada=1.6 if noche else 3.5)
    intro[:len(s)] += fundido(reverb(s, ir, 0.5), salida=2.0) / (np.std(s) + 1e-12) * np.std(intro) * 0.35 * aire
    guardar(f'{out}/intro.wav', nivel(fundido(intro, salida=0.3), niveles['intro']))

    # Cortinilla (antes de una canción): un soplo corto que sube y se disuelve
    s = soplo(3.6, rng, 0.55)
    st = fundido(tramo(4.2, desde['stinger']), entrada=0.6, salida=1.6) * 0.6
    st[:len(s)] += fundido(reverb(s, ir, 0.45), salida=1.2) / (np.std(s) + 1e-12) * np.std(st) * aire
    guardar(f'{out}/stinger.wav', nivel(fundido(st, salida=0.8), niveles['stinger']))

    # Cierre: el ambiente crece un poco y se apaga despacio
    o = tramo(8.0, desde['outro'])
    o *= np.interp(np.arange(len(o)), [0, n(2.5), len(o)], [0.8, 1.15, 1.0])[:, None]
    guardar(f'{out}/outro.wav', nivel(fundido(o, entrada=0.3, salida=5.5), niveles['outro']))

    with open(f'{out}/version.txt', 'w') as f:
        f.write(version(fondo))


if __name__ == '__main__':
    generar(*sys.argv[1:3])
    print('ok')
