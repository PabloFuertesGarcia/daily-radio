"""Música de fondo de las noticias: un pad etéreo y sostenido, sin melodía ni ritmo.

Uso directo: python3 src/musica.py CARPETA_SALIDA
Normalmente se llama desde `radio.py preparar`. Es determinista (semilla fija): siempre genera los
mismos archivos, así que no hace falta guardarlos en el repositorio. Si cambias el sonido, sube VERSION
para que `preparar` lo regenere aunque haya una copia antigua en la caché.

Sonido: un acorde abierto que se sostiene sin cambiar (quintas y novena), hecho de muchas voces
ligeramente desafinadas que baten despacio y se abren y cierran de brillo; un destello cristalino agudo;
un grave profundo que respira; un poco de aire, y una reverberación muy larga. Sin melodía, sin cambios de
acorde y sin percusión. Todo sintetizado aquí; no hay muestras. Es un sonido original.

Hay dos fondos (`perfil.yaml → voz.fondo`): `etereo`, el de arriba, y `noche`, más largo, que cambia de color muy despacio.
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


# ---------- «noche»: el mismo aire etéreo, pero largo, con cambios muy lentos y hueco para la voz ----------
VERSION_NOCHE = 'noche-1'
BUCLE_NOCHE = 128.0
# (frecuencia, ganancia, en cuáles de las cuatro partes suena). El la y el mi no se van nunca: por eso los cambios casi no se notan.
NOTAS_NOCHE = [(73.42, .55, '1000'), (61.74, .55, '0100'), (98.00, .45, '0010'), (110.0, .5, '1001'), (123.47, .4, '0100'),
               (146.83, .4, '0010'), (164.81, .6, '1111'), (220.0, .6, '1111'), (246.94, .3, '0111'), (293.66, .28, '0101'),
               (369.99, .2, '0010'), (493.88, .16, '1001')]


def _presencia(L, partes):
    """Curva suave de 0 a 1 con la que una nota entra y sale; cierra el bucle."""
    p = np.array([int(c) for c in partes], float)
    if p.all():
        return 1.0
    t = np.arange(L) / L * len(p) - 0.5
    i = np.floor(t).astype(int)
    k = 0.5 - 0.5 * np.cos(np.pi * (t - i))
    return p[i % len(p)] * (1 - k) + p[(i + 1) % len(p)] * k


def capa_noche(L, rng):
    out = np.zeros((L, 2))
    for f0, g, partes in NOTAS_NOCHE:
        env = _presencia(L, partes) * lfo(L, int(rng.integers(3, 7)), rng.random() * 6.28, 0.45)
        for cents, pan in ((-5, 0.25), (5, 0.75)):
            mono = sum(_seno_periodico(f0 * 2 ** (cents / 1200) * k, L, rng.random() * 6.28) / k ** 2.1
                       for k in range(1, 9) if f0 * k < 2400)
            out[:, 0] += mono * env * g * np.cos(pan * np.pi / 2)
            out[:, 1] += mono * env * g * np.sin(pan * np.pi / 2)
    return out / np.max(np.abs(out))


def capa_lejos(L, rng):
    """Señales muy lejanas de onda corta: silbidos que asoman y se van. Pocas, y casi fuera del oído."""
    out = np.zeros((L, 2))
    for _ in range(7):
        d = n(rng.uniform(4, 8))
        t = np.arange(d) / d
        f = rng.uniform(700, 1500) * (1 + rng.uniform(-.18, .18) * t) + 14 * np.sin(2 * np.pi * rng.uniform(2, 5) * t)
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t) ** 2 * (0.6 + 0.4 * np.sin(2 * np.pi * rng.uniform(9, 20) * t))
        i, pan = int(rng.integers(0, L - d)), rng.uniform(0.15, 0.85)
        out[i:i + d, 0] += x * np.cos(pan * np.pi / 2)
        out[i:i + d, 1] += x * np.sin(pan * np.pi / 2)
    return out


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
    L = n(BUCLE_NOCHE if fondo == 'noche' else BUCLE)
    ir = ir_reverb(7.5, rng)

    capas = [(capa_noche(L, rng), 0.66), (capa_cristal(L, rng), 0.05), (capa_aire(L, rng), 0.13),
             (capa_lejos(L, rng), 0.035)] if fondo == 'noche' else [(capa_pad(L, rng), 0.62), (capa_cristal(L, rng), 0.13), (capa_grave(L, rng), 0.22), (capa_aire(L, rng), 0.12)]
    textura = sum(c / np.std(c) * g for c, g in capas)
    bed = reverb_circular(textura, ir, 0.7)
    bed = lp(np.concatenate([bed, bed]), 7500)[L:]   # filtrar sobre dos vueltas para no dejar costura
    guardar(f'{out}/bed.wav', nivel(bed, NIVELES['bed']))

    def tramo(seg, desde=0.0):
        k0 = n(desde)
        return np.concatenate([bed] * int(np.ceil((k0 + n(seg)) / L + 1)))[k0:k0 + n(seg)]

    # Sintonía: el ambiente aparece desde el silencio con un soplo que se abre
    s = soplo(5.5, rng, 0.75)
    intro = tramo(8.0, 3.0)
    t = np.arange(len(intro)) / SR
    intro = lp(intro, 900) * np.clip(1 - t / 4.5, 0, 1)[:, None] + intro * np.clip(t / 4.5, 0, 1)[:, None]
    intro = fundido(intro, entrada=3.5)
    intro[:len(s)] += fundido(reverb(s, ir, 0.5), salida=2.0) / (np.std(s) + 1e-12) * np.std(intro) * 0.35
    guardar(f'{out}/intro.wav', nivel(fundido(intro, salida=0.3), NIVELES['intro']))

    # Cortinilla (antes de una canción): un soplo corto que sube y se disuelve
    s = soplo(3.6, rng, 0.55)
    st = fundido(tramo(4.2, 5.0), entrada=0.6, salida=1.6) * 0.6
    st[:len(s)] += fundido(reverb(s, ir, 0.45), salida=1.2) / (np.std(s) + 1e-12) * np.std(st) * 1.0
    guardar(f'{out}/stinger.wav', nivel(fundido(st, salida=0.8), NIVELES['stinger']))

    # Cierre: el ambiente crece un poco y se apaga despacio
    o = tramo(8.0, 11.0)
    o *= np.interp(np.arange(len(o)), [0, n(2.5), len(o)], [0.8, 1.15, 1.0])[:, None]
    guardar(f'{out}/outro.wav', nivel(fundido(o, entrada=0.3, salida=5.5), NIVELES['outro']))

    with open(f'{out}/version.txt', 'w') as f:
        f.write(version(fondo))


if __name__ == '__main__':
    generar(*sys.argv[1:3])
    print('ok')
