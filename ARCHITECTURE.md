# Arquitectura

## Flujo diario

```
05:45  Tarea programada, todos los días (Claude, sesión nueva cada día; lista hacia las 06:15)
  │  clona daily-radio (público) + daily-radio-data (privado)
  │  lee RUNBOOK.md, perfil.yaml, DECISIONES.md
  │
  ├─ [criterio]  busca y redacta noticias   → data/noticias/FECHA/bloque-N.txt + fuentes.md
  ├─ [criterio]  busca novedades musicales  → data/novedades/FECHA.json
  │
  └─ [código]    radio.py construir
        preparar      voces de reserva: Supertonic 3 y davefx (HF) + música de fondo (determinista; `voz.fondo`: etereo o noche) → .cache/
        favoritas     issues "Favoritas" del repo privado → favoritas.json (y las cierra)
        novedades     exige fecha, completa huecos con lanzamientos.py (RSS de sellos), verifica en YouTube (oEmbed) → canciones.json
        seleccionar   plantilla + pesos + historial + favoritas → .build/plan.json
                      verifica cada vídeo y sustituye los caídos
                      + 3 reservas por canción para el botón «Otra» (mismo género, verificadas)
        noticias      guiones → voz → base musical → -14 LUFS → audio/noticias-N.mp3
        montar        → sesion.json
        validar       formato, audios, volumen, duración
        cifrar        sesion.json + mp3 → sesion.enc + audio/*.bin (AES-256-GCM); borra lo legible
  │
  ├─ registrar      historial.json + ejecuciones.jsonl
  ├─ git push       público (web) y privado (datos)
  └─ aviso          mensaje a Pablo (notificación)

GitHub Pages sirve la web ~1 min después del push.
```

## Por qué así

- **Sin memoria de chat.** Todo lo decidido vive en ficheros versionados. Una sesión nueva lee y ejecuta.
- **Dos repositorios.** El público solo puede tener lo que se publica en la web y el código. Lo
  personal (gustos, listas, historial, favoritas) va en el privado. GitHub Pages gratis exige repo público.
- **Código para lo repetible, criterio para lo que no.** La selección de canciones es determinista
  (semilla = fecha): el mismo día con los mismos datos da la misma sesión, y se puede probar.
- **Validar antes de publicar.** Si algo falla, la web sigue con la sesión anterior; nunca queda rota.
- **Degradación ordenada.** Sin noticias → solo música. Sin YouTube → no se publica y se avisa.

## Privacidad de la web

GitHub Pages gratis exige repo público y no tiene login. Por eso lo publicado va cifrado:

- Clave AES-256 aleatoria en `daily-radio-data/clave.txt`. La tarea cifra con ella (`src/cifrado.py`).
- Cada archivo: 12 bytes de IV + texto cifrado con etiqueta GCM (formato de WebCrypto).
- Pablo entra con `https://pablofuertesgarcia.github.io/daily-radio/#k=CLAVE`. El fragmento `#…` no
  se envía al servidor; la página guarda la clave en `localStorage` y la quita de la barra de direcciones.
- **Contraseña** (si `acceso.json` la tiene activa): la clave que cifra es PBKDF2-SHA256(contraseña, sal = clave del
  enlace, 600.000 vueltas), igual en `cifrado.derivar` y en `derivar` de la web. Ni el enlace solo ni la contraseña sola
  abren nada. El navegador guarda la clave derivada, no la contraseña.
- Sin clave: pantalla de candado. Clave incorrecta: vuelve a pedirla. Un fallo de red no borra nada.
- Lo que sí es visible: el código, la documentación y el tamaño/fecha de los archivos.
- Rotar la clave: ver MANTENIMIENTO.md.

- **Guardar en YouTube:** si la sesión trae `youtube.client_id`, la web carga Google Identity Services y,
  cuando Pablo conecta, guarda cada ♡ en la lista que haya elegido (YouTube Data API). El permiso solo
  vive en memoria; la cola de pendientes y la lista elegida se guardan en `localStorage`.

## Datos (repo privado `daily-radio-data`)

| Fichero | Quién lo escribe | Contenido |
|---|---|---|
| `perfil.yaml` | Pablo / Claude cuando Pablo lo pide | Calendario, pesos por género, artistas clave, plantillas, temas de noticias |
| `DECISIONES.md` | Claude al cambiar algo | Qué se decidió, cuándo y por qué |
| `canciones.json` | análisis inicial + `novedades` + `mantenimiento` | Bolsa: id, título, artistas, género, listas, fecha, estado en YouTube |
| `historial.json` | `registrar` | Qué sonó cada día (para no repetir en 30 días y para el informe) |
| `favoritas.json` | `favoritas` | Canciones y artistas marcados con ♡ |
| `pronunciacion.yaml` | cualquiera | Correcciones de pronunciación para las voces de reserva |
| `personaje.md` | Pablo | Quién presenta la radio y cómo habla |
| `gemini.txt` | Pablo | Clave gratuita de Google AI Studio para la voz principal |
| `clave.txt` | se crea una vez | Clave AES-256 (base64url) con la que se cifra lo publicado |
| `ENLACE.md` | se crea una vez | Enlace personal de Pablo con la clave |
| `fijas/` | tarea diaria | Canciones elegidas a mano para una sección o una petición (solo los días que hay) |
| `indicativo/` | Claude con Pablo | Indicativo que abre la sesión, su lectura original y los guiones que lo montan |
| `buzon.json` | `registrar` | Números de las issues «Buzón» ya contestadas |
| `noticias/` | tarea diaria | Guiones y fuentes de cada día + `GUIA.md` |
| `novedades/` | tarea diaria | Novedades propuestas cada día |
| `ejecuciones.jsonl` | `registrar` | Una línea por ejecución: estado y nota |
| `informes/` | `mantenimiento` | Informe mensual |

## Formato de `sesion.json` (antes de cifrar)

```json
{"fecha": "2026-12-21", "modo": "gimnasio", "titulo": "Sesión del lunes 21 de diciembre",
 "items": [
   {"tipo": "noticias", "pie": 41.2, "src": "audio/noticias-1.mp3", "titulo": "Lo esencial"},
   {"tipo": "cancion", "id": "<11 caracteres>", "alt": "<id de reserva>", "titulo": "…", "artista": "…", "nota": "Calentamiento",
    "reservas": [{"id": "…", "titulo": "…", "artista": "…"}]}
 ],
 "youtube": {"client_id": "…apps.googleusercontent.com"},
 "para_ver": [{"voz": "…", "id": "<vídeo>", "titulo": "…", "fecha": "AAAA-MM-DD"}]}
```

`pie` (opcional) es el segundo del bloque en que empieza a sonar la canción siguiente por debajo de la voz. Lo normal es el último
párrafo del guion, y el segundo exacto se encuentra transcribiendo la lectura (`voz.oir_inicio`); con una línea `[canción]` puede ser una sección entera (`voz.separar_marca`, 75 s como mucho). Mientras la voz habla
sobre la canción, «anterior» y la recarga vuelven al bloque (`punto()` en la web), para no perder la sección.

**Inventario:** `radio.py inventario` comprueba, antes de gastar voz, que todo lo recibido (vídeos, correos de X) consta en
`fuentes.md` como contado, en breve o fuera con su motivo.

**Buzón:** la web abre una issue «Buzón FECHA» ya escrita en el repositorio privado, como las favoritas. `radio.py buzon` enseña las
que faltan por contestar (solo las del dueño del repositorio) y `registrar` las apunta y las cierra si la sesión se publicó.

La web reproduce en orden; si un vídeo falla prueba `alt`, luego una reserva, y si no, salta. «Otra» cambia la
canción que suena por la siguiente reserva de su hueco (el cambio se recuerda en `localStorage` si se recarga).

Pantalla: cronómetro de descanso en el centro, reproductor fijo abajo y un panel (`<dialog>`) con la lista, las
favoritas y los ajustes. Los reproductores de YouTube están fuera de la vista (`.videos`).

Reproducción: hay **dos reproductores de YouTube** que se turnan. Mientras uno suena, el otro carga la canción
siguiente pausada y en silencio (a los 8 s de empezar la actual, o al empezar un bloque de noticias). En el paso
canción → canción entra la precargada y la anterior se apaga en 2,5 s (fundido cruzado). Con la pantalla
apagada el navegador frena los temporizadores; entonces el cambio lo dispara el fin del vídeo y la siguiente
arranca igualmente desde la precarga. Si falta `titulo`, lo lee de YouTube al sonar.

## Géneros

Claves usadas en `canciones.json` y `perfil.yaml`: `tech_house`, `melodico`, `afro`, `techno`, `dnb`, `funk`,
`trance`, `lofi`, `reggaeton`, `rap_es`, `pop_es`, `hiphop`, `folk_indie`, `sin_clasificar`.
La clasificación inicial se hizo por artista (diccionario manual de ~300 artistas) y, si no, por la
lista donde estaba la canción.

## Dependencias externas y riesgos

| Dependencia | Si cambia o falla |
|---|---|
| YouTube (reproductor incrustado y oEmbed) | Vídeos caídos se sustituyen solos; si YouTube bloquea incrustar en general, habría que cambiar de reproductor |
| GitHub Pages | Alojamiento de la web; alternativa: cualquier hosting estático |
| Google (Gemini TTS, voz principal) | Entra sola la voz de reserva (Supertonic y, si no, davefx) |
| Hugging Face (voces de reserva) | Sin voz → sesión solo con música; la huella sha256 evita usar un modelo alterado |
| Tareas programadas de Claude | Sin ellas, se puede ejecutar a mano con el RUNBOOK |
| Dominios permitidos del espacio de trabajo | Si se quitan, la tarea avisa de qué dominio falta |
