# Onda Corta

Una radio personal para el gimnasio: tu música (house, tech house, afro house, melódico…) con
bloques cortos de noticias narrados entre canciones. Se genera sola cada mañana y se escucha en
**https://pablofuertesgarcia.github.io/daily-radio/**

## Cómo se usa

0. **Acceso privado:** entra la primera vez con tu enlace personal (está en `ENLACE.md` del repo privado).
   El navegador guarda la clave y desde entonces la web se abre sola. Sin ella, solo se ve un candado.
1. Abre la web en el móvil (Brave) y pulsa **Empezar sesión**. Suena todo seguido: noticias → 2–3 canciones → noticias…
2. **♡** en una canción para marcarla. Al final, **Enviar favoritas a la radio**: abre GitHub con una
   issue preparada en el repositorio privado. Al enviarla, la radio da más peso a esos artistas.
3. Si se corta al bloquear el móvil, marca **Mantener la pantalla encendida**.
4. Si cierras la página, al volver aparece **Continuar** donde lo dejaste.

Calendario por defecto: sesión completa lunes, miércoles y viernes; noticias + una novedad martes y
jueves; nada el fin de semana. Se cambia en `perfil.yaml` (repositorio de datos).

## Piezas

| Pieza | Dónde | Qué es |
|---|---|---|
| Web | `index.html`, `sesion.json`, `audio/` (este repo) | Reproductor estático en GitHub Pages |
| Código | `src/` (este repo) | Selección de canciones, voz, música, validación |
| Datos | repo privado `daily-radio-data` | Perfil, bolsa de canciones, historial, noticias, decisiones |
| Tarea diaria | tarea programada de Claude, L-V 05:45 (lista hacia las 06:15) | Sigue `RUNBOOK.md` |
| Revisión mensual | tarea programada de Claude, día 1 a las 10:41 | Sigue `MANTENIMIENTO.md` |

Más detalle en [ARCHITECTURE.md](ARCHITECTURE.md). Cambios en [CHANGELOG.md](CHANGELOG.md).

## Ejecutar a mano

```bash
git clone https://github.com/PabloFuertesGarcia/daily-radio
git clone https://github.com/PabloFuertesGarcia/daily-radio-data
cd daily-radio && pip install -r requirements.txt
python3 src/radio.py construir --data ../daily-radio-data --fecha 2026-12-21   # tras escribir noticias y novedades
python3 -m unittest discover -s tests
```

Requisitos: Python 3.11+, ffmpeg, y acceso de red a `huggingface.co`, `*.hf.co` y `www.youtube.com`.

## Privacidad

La web y este repositorio son públicos, pero lo que se publica cada día va **cifrado con AES-256-GCM**
(`sesion.enc`, `audio/*.bin`). La página lo descifra en el navegador con la clave del enlace personal.
El código es público; los datos no se pueden leer sin la clave, que vive en el repo privado.

## Contenido y derechos

- Las canciones suenan desde el reproductor oficial de YouTube; aquí no se copia ni se aloja música.
- La música de fondo de las noticias es original, generada por código (`src/musica.py`).
- La voz principal es Gemini TTS (Google), sintética. De reserva: Supertonic 3 (pesos abiertos, licencia OpenRAIL) y `davefx` de Piper. Las noticias se redactan con palabras propias y
  cada día se guardan sus fuentes.
