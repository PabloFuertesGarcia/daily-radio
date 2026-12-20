"""Música de fondo de las noticias: ambiente etéreo, sin notas ni ritmo.

Uso directo: python3 src/musica.py CARPETA_SALIDA
Normalmente se llama desde `radio.py preparar`. Es determinista (semilla fija): siempre genera los
mismos archivos, así que no hace falta guardarlos en el repositorio. Si cambias el sonido, sube VERSION
para que `preparar` lo regenere aunque haya una copia antigua en la caché.

Sonido: aire (ruido rosa repartido en bandas que respiran despacio), un zumbido grave muy suave hecho de
parciales puros con batidos lentos, un brillo agudo apenas audible y una reverberación larga. Sin
melodía, sin acordes que cambien y sin percusión. Todo sintetizado aquí; no hay muestras.

Archivos: intro.wav (abre la sesión), stinger.wav (paso a una canción), bed.wav (fondo en bucle, sin
costuras) y outro.wav (cierre).
"""
import os
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

VERSION = 'ambiente-1'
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


def capa_zumbido(L, rng):
    """Parciales puros graves (fundamental y quintas) con batidos lentos: un fondo tonal, sin notas."""
    base = 55.0
    parciales = [(1.0, 1.0), (2.0, 0.55), (3.0, 0.32), (4.0, 0.16), (6.0, 0.07)]
    t = np.arange(L) / SR
    paso = SR / L                                    # resolución: frecuencias enteras por bucle
    out = np.zeros((L, 2))
    for k, (mult, g) in enumerate(parciales):
        for c, des in enumerate((-0.11, 0.13)):
            for d2 in (0.0, 0.07 * (k + 1)):
                f = round((base * mult + des + d2) / paso) * paso
                out[:, c] += np.sin(2 * np.pi * f * t + rng.random() * 6.28) * g
    respira = lfo(L, 2, 0.0, 0.45)[:, None]
    return out / np.max(np.abs(out)) * respira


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


def generar(out):
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(23)
    L = n(BUCLE)
    ir = ir_reverb(5.5, rng)

    aire, zumbido = capa_aire(L, rng), capa_zumbido(L, rng)
    textura = aire / np.std(aire) * 0.55 + zumbido / np.std(zumbido) * 0.45
    bed = reverb_circular(textura, ir, 0.6)
    bed = lp(np.concatenate([bed, bed]), 6500)[L:]   # filtrar sobre dos vueltas para no dejar costura
    guardar(f'{out}/bed.wav', nivel(bed, NIVELES['bed']))

    def tramo(seg, desde=0.0):
        k0 = n(desde)
        return np.concatenate([bed] * int(np.ceil((k0 + n(seg)) / L + 1)))[k0:k0 + n(seg)]

    # Sintonía: el ambiente aparece desde el silencio con un soplo que se abre
    s = soplo(5.5, rng, 0.75)
    intro = fundido(tramo(7.0), entrada=4.0)
    intro[:len(s)] += reverb(s, ir, 0.5) / (np.std(s) + 1e-12) * np.std(intro) * 0.8
    guardar(f'{out}/intro.wav', nivel(fundido(intro, salida=0.3), NIVELES['intro']))

    # Cortinilla (antes de una canción): un soplo corto que sube y se disuelve
    s = soplo(3.6, rng, 0.55)
    st = fundido(tramo(4.2, 5.0), entrada=0.6, salida=1.6) * 0.6
    st[:len(s)] += reverb(s, ir, 0.45) / (np.std(s) + 1e-12) * np.std(st) * 1.3
    guardar(f'{out}/stinger.wav', nivel(fundido(st, salida=0.8), NIVELES['stinger']))

    # Cierre: el ambiente crece un poco y se apaga despacio
    o = tramo(8.0, 11.0)
    o *= np.interp(np.arange(len(o)), [0, n(2.5), len(o)], [0.8, 1.15, 1.0])[:, None]
    guardar(f'{out}/outro.wav', nivel(fundido(o, entrada=0.3, salida=5.5), NIVELES['outro']))

    with open(f'{out}/version.txt', 'w') as f:
        f.write(VERSION)


if __name__ == '__main__':
    generar(sys.argv[1])
    print('ok')
