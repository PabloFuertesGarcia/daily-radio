"""Cifrado de la sesión publicada (AES-256-GCM).

La web es pública (GitHub Pages), así que lo que se publica va cifrado: sin la clave, `sesion.enc` y
`audio/*.bin` son ilegibles. La clave vive en el repo privado (`clave.txt`) y Pablo la tiene en su
enlace personal (…/daily-radio/#k=CLAVE). La web descifra en el navegador con WebCrypto.

Formato de cada archivo cifrado: 12 bytes de IV + texto cifrado con la etiqueta GCM al final
(lo mismo que espera `crypto.subtle.decrypt({name: 'AES-GCM', iv}, …)`).
"""
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def de_b64url(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def nueva_clave():
    return b64url(AESGCM.generate_key(bit_length=256))


def leer_clave(ruta):
    with open(ruta, encoding='utf-8') as f:
        clave = de_b64url(f.read().strip())
    if len(clave) != 32:
        raise ValueError('La clave debe tener 32 bytes (AES-256).')
    return clave


def cifrar(clave, datos: bytes) -> bytes:
    iv = os.urandom(12)
    return iv + AESGCM(clave).encrypt(iv, datos, None)


def descifrar(clave, blob: bytes) -> bytes:
    return AESGCM(clave).decrypt(blob[:12], blob[12:], None)
