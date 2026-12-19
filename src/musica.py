"""Música original de la radio (sintonía, cortinilla, fondo y cierre) en estilo house melódico.

Uso directo: python3 src/musica.py CARPETA_SALIDA
Normalmente se llama desde `radio.py preparar`. Es determinista (semilla fija): siempre genera
los mismos archivos, así que no hace falta guardarlos en el repositorio.
Style: warm sidechained pads, plucky arpeggio with ping-pong delay, rolling sub bass,
soft kick and shakers, long reverb. All sounds synthesized here; no samples.
"""
import sys, os
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile

SR = 44100
BPM = 122
BEAT = 60 / BPM
BAR = 4 * BEAT
rng = np.random.default_rng(11)

def n(s): return int(round(s * SR))
def midi(m): return 440.0 * 2 ** ((m - 69) / 12)
def lp(x, fc, o=2): return sosfilt(butter(o, fc, 'low', fs=SR, output='sos'), x, axis=0)
def hp(x, fc, o=2): return sosfilt(butter(o, fc, 'high', fs=SR, output='sos'), x, axis=0)
def bp(x, lo, hi, o=2): return sosfilt(butter(o, [lo, hi], 'band', fs=SR, output='sos'), x, axis=0)

def saw(f, L, det=0.0):
    t = np.arange(L) / SR
    return 2 * ((t * f * (1 + det) + rng.random()) % 1.0) - 1

def add(buf, x, start):
    s = n(start)
    if s >= len(buf): return
    e = min(len(buf), s + len(x))
    buf[s:e] += x[:e - s]

def env(L, a, r, hold=None):
    e = np.ones(L)
    A = min(n(a), L); e[:A] = np.linspace(0, 1, A)
    R = min(n(r), L); e[L - R:] *= np.linspace(1, 0, R) ** 2
    return e

# Am  F  C  Em  (i - VI - III - v), voiced warm and close
CHORDS = [[57, 60, 64, 67], [53, 57, 60, 64], [48, 55, 60, 64], [52, 55, 59, 64]]
ROOTS = [33, 29, 36, 28]
ARP = [[69, 72, 76, 79, 76, 72, 69, 64], [65, 69, 72, 76, 72, 69, 65, 64],
       [67, 72, 76, 79, 76, 72, 67, 64], [64, 67, 71, 76, 71, 67, 64, 59]]

def reverb_ir(sec=2.6, seed=0):
    r = np.random.default_rng(seed)
    L = n(sec)
    t = np.arange(L) / SR
    ir = r.standard_normal((L, 2)) * np.exp(-t * 3.2)[:, None]
    ir = lp(ir, 6000)
    ir[:n(0.012)] = 0
    return ir / np.sqrt(np.sum(ir ** 2, axis=0))

IR = reverb_ir()

def reverb(x, wet):
    if x.ndim == 1: x = np.stack([x, x], 1)
    y = np.stack([fftconvolve(x[:, 0], IR[:, 0]), fftconvolve(x[:, 1], IR[:, 1])], 1)[:len(x)]
    return x * (1 - wet * 0.5) + y * wet

def pingpong(x, delay, fb=0.38, taps=5):
    out = np.stack([x, x], 1) * 0.0
    out[:, 0] += x; out[:, 1] += x
    d = n(delay)
    for k in range(1, taps + 1):
        g = fb ** k
        ch = k % 2
        if d * k < len(x):
            out[d * k:, ch] += lp(x[:len(x) - d * k], 3500) * g
    return out

def pump_curve(L, strength=0.75):
    """Sidechain-style ducking on every beat."""
    t = (np.arange(L) / SR) % BEAT
    return 1 - strength * np.exp(-t / 0.09)

def kick():
    L = n(0.4); t = np.arange(L) / SR
    f = 48 + 70 * np.exp(-t * 40)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5)
    click = lp(rng.standard_normal(n(0.004)), 4000) * 0.15
    x[:len(click)] += click
    return np.tanh(x * 1.6) * 0.75

def shaker(g=0.06):
    L = n(0.07)
    x = bp(rng.standard_normal(L), 5000, 11000)
    return x * env(L, 0.012, 0.05) * g

def clap():
    L = n(0.25)
    x = bp(rng.standard_normal(L), 900, 4500)
    e = np.zeros(L)
    for k in (0.0, 0.011, 0.022):
        s = n(k); e[s:] += np.exp(-np.arange(L - s) / SR * (70 if k < 0.02 else 18))
    return x * e * 0.12

def pad_bar(chord, bright):
    L = n(BAR)
    x = np.zeros(L)
    for m in chord:
        for det in (-0.006, -0.002, 0.003, 0.007):
            x += saw(midi(m), L, det)
    x /= 4 * len(chord)
    # slow filter movement inside the bar
    lo = lp(x, bright * 0.6); hi = lp(x, bright * 1.4)
    mix = 0.5 + 0.5 * np.sin(np.linspace(0, np.pi, L))
    return (lo * (1 - mix) + hi * mix) * 0.30

def arp_bar(notes, gain=0.16):
    L = n(BAR); out = np.zeros(L)
    step = BEAT / 2  # eighths
    for i in range(8):
        m = notes[i % len(notes)]
        Ln = n(step * 0.9); t = np.arange(Ln) / SR
        f = midi(m)
        tone = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) + 0.12 * saw(f, Ln)
        tone = lp(tone, 2800) * np.exp(-t * 11) * gain
        add(out, tone, i * step)
    return out

def bass_bar(root, gain=0.42):
    L = n(BAR); out = np.zeros(L)
    for i in range(8):
        if i % 2 == 0: continue  # rolling offbeat bass
        Ln = n(BEAT / 2 * 0.85); t = np.arange(Ln) / SR
        f = midi(root + 12)
        x = np.sin(2 * np.pi * f * t) + 0.25 * lp(saw(f, Ln), 400)
        add(out, x * env(Ln, 0.006, 0.05) * gain, i * BEAT / 2)
    return out

def section(bars, kick_on=True, perc=True, arp=True, bass=True, bright=1400, arp_gain=0.16, kick_gain=1.0, clap_on=True):
    L = n(bars * BAR) + n(3.0)
    pads = np.zeros(L); music = np.zeros(L); drums = np.zeros(L); arpb = np.zeros(L)
    K = kick() * kick_gain
    for b in range(bars):
        t0 = b * BAR; ci = b % 4
        add(pads, pad_bar(CHORDS[ci], bright), t0)
        if bass: add(music, bass_bar(ROOTS[ci]), t0)
        if arp: add(arpb, arp_bar(ARP[ci], arp_gain), t0)
        for bt in range(4):
            tb = t0 + bt * BEAT
            if kick_on: add(drums, K, tb)
            if perc:
                for s in range(4):
                    add(drums, shaker(0.05 if s % 2 else 0.03), tb + s * BEAT / 4)
                if clap_on and bt in (1, 3): add(drums, clap(), tb)
    pump = pump_curve(L, 0.7 if kick_on else 0.35)
    pads *= pump; music *= pump if kick_on else 1
    st = reverb(pads, 0.55) + reverb(pingpong(arpb, BEAT * 0.75), 0.35) + np.stack([music, music], 1) + np.stack([drums, drums], 1)
    return st

def riser(sec):
    L = n(sec); t = np.arange(L) / SR
    x = rng.standard_normal(L); out = np.zeros(L)
    chunks = 48
    for i in range(chunks):
        a, b = L * i // chunks, L * (i + 1) // chunks
        fc = 300 + 7000 * (i / chunks) ** 2
        out[a:b] = bp(x[a:b], fc * 0.7, min(fc * 1.4, 18000))
    return reverb(out * (t / sec) ** 2 * 0.22, 0.5)

def fade(x, fin=0.0, fout=0.0):
    x = x.copy()
    if fin: k = n(fin); x[:k] *= np.linspace(0, 1, k)[:, None]
    if fout: k = n(fout); x[-k:] *= (np.linspace(1, 0, k) ** 1.5)[:, None]
    return x

def master(x, peak=0.9):
    x = hp(x, 30)
    x = np.tanh(x * 1.3) / np.tanh(1.3)
    return x / (np.max(np.abs(x)) + 1e-9) * peak

def save(path, x):
    wavfile.write(path, SR, (x * 32767).astype(np.int16))

def generar(out):
    os.makedirs(out, exist_ok=True)
    # Intro: 2 bars atmospheric pads + riser, then 4 bars full groove with arp
    a = section(2, kick_on=False, perc=False, arp=True, bass=False, bright=900, arp_gain=0.10)[:n(2 * BAR)]
    r = riser(2 * BAR); a[:len(r)] += r[:len(a)]
    b = section(4, bright=1800)
    intro = np.concatenate([a, b])[: n(6 * BAR) + n(2.0)]
    save(f'{out}/intro.wav', master(fade(intro, 0.4, 2.0)))
    # Stinger: 2 bars of groove with a short filter-opening, quick tail
    st = section(2, bright=2200)[: n(2 * BAR) + n(1.2)]
    save(f'{out}/stinger.wav', master(fade(st, 0.05, 1.2), 0.85))
    # Bed: soft, sits under the voice: pads + gentle arp + soft kick, no clap
    full = section(8, kick_on=True, perc=True, arp=True, bass=True, bright=1000, arp_gain=0.09, kick_gain=0.45, clap_on=False)
    L8 = n(8 * BAR)
    bed = full[:L8].copy()
    tail = full[L8:L8 * 2]
    bed[:len(tail)] += tail  # wrap reverb/delay tails so the loop is seamless
    bed = lp(bed, 3200)
    k = n(0.004); bed[:k] *= np.linspace(0, 1, k)[:, None]; bed[-k:] *= np.linspace(1, 0, k)[:, None]
    save(f'{out}/bed.wav', master(bed, 0.6))
    # Outro: 4 bars groove, long fade with reverb tail
    o = section(4, bright=1600)[: n(4 * BAR) + n(3.0)]
    save(f'{out}/outro.wav', master(fade(o, 0.05, 4.5)))


if __name__ == '__main__':
    generar(sys.argv[1])
    print('ok')
