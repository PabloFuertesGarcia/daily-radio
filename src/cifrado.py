"""Cifrado de la sesión publicada (AES-256-GCM).

La web es pública (GitHub Pages), así que lo que se publica va cifrado: sin la clave, `sesion.enc` y
`audio/*.bin` son ilegibles. La clave vive en el repo privado (`clave.txt`) y Pablo la tiene en su
enlace personal (…/daily-radio/#k=CLAVE). La web descifra en el navegador con WebCrypto.

Si la contraseña está activada (`acceso.json`), lo publicado se cifra con una clave derivada de las dos cosas:
PBKDF2-HMAC-SHA256(contraseña, sal = clave del enlace). Ni el enlace solo ni la contraseña sola abren nada.

Formato de cada archivo cifrado: 12 bytes de IV + texto cifrado con la etiqueta GCM al final
(lo mismo que espera `crypto.subtle.decrypt({name: 'AES-GCM', iv}, …)`).
"""
import base64
import hashlib
import json
import os
import unicodedata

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


ITERACIONES = 600_000          # el mismo número está en index.html (derivar)
MIN_CONTRASENA = 12


def derivar(clave_enlace: bytes, contrasena: str) -> bytes:
    texto = unicodedata.normalize('NFC', contrasena.strip()).encode()
    return hashlib.pbkdf2_hmac('sha256', texto, clave_enlace, ITERACIONES, 32)


def leer_contrasena(carpeta):
    ruta = os.path.join(carpeta, 'contrasena.txt')
    if not os.path.exists(ruta):
        raise ValueError('falta contrasena.txt en el repo de datos')
    with open(ruta, encoding='utf-8-sig') as f:
        texto = f.read().strip()
    if len(texto) < MIN_CONTRASENA or '\n' in texto:
        raise ValueError(f'contrasena.txt debe tener una sola línea de {MIN_CONTRASENA} caracteres o más')
    return texto


def contrasena_activa(carpeta):
    ruta = os.path.join(carpeta, 'acceso.json')
    if not os.path.exists(ruta):
        return False
    with open(ruta, encoding='utf-8') as f:
        return bool(json.load(f).get('contrasena'))


def clave_publicacion(carpeta):
    """La clave con la que se cifra lo publicado. Si la contraseña está activa y falta, falla: nunca se rebaja sola."""
    clave = leer_clave(os.path.join(carpeta, 'clave.txt'))
    return derivar(clave, leer_contrasena(carpeta)) if contrasena_activa(carpeta) else clave


def cifrar(clave, datos: bytes) -> bytes:
    iv = os.urandom(12)
    return iv + AESGCM(clave).encrypt(iv, datos, None)


def descifrar(clave, blob: bytes) -> bytes:
    return AESGCM(clave).decrypt(blob[:12], blob[12:], None)
