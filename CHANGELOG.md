# Cambios

## 1.27.0 · 2027-01-01
- `radio.py lanzamientos`: lee el RSS de los canales oficiales de sellos y artistas (`novedades.canales`) y lista lo publicado, con fecha y visitas.
- `novedades` exige la fecha de publicación, descarta lo viejo y completa los huecos libres con lanzamientos de los sellos.
- Arreglado: un hueco de novedad sin novedad se rellenaba con la biblioteca y conservaba la etiqueta «Novedad». Ahora dice «De tu música».
- Cada novedad va a un hueco que admite su género. Antes se colocaban por orden.
- `descanso_artista_dias`: un artista no vuelve hasta pasados esos días. También vale para las reservas de «Otra».
- `seleccionar` dice si cada canción es nueva o ya es suya, para presentarla bien. Tests nuevos.

## 1.26.2 · 2026-12-28
- RUNBOOK: los documentos de X se leen hasta el final aunque la herramienta los corte, y si hay dos con el mismo nombre vale el último.

## 1.26.1 · 2026-12-28
- RUNBOOK: lo publicado en X llega entero en documentos de Drive (`noticias.drive_x`); el correo queda de reserva.

## 1.26.0 · 2026-12-28
- Las descripciones de los vídeos se leen enteras: se cortaban en 1.500 letras y se perdía más de la mitad.
- `radio.py inventario`: avisa si algo recibido no consta en `fuentes.md` como contado, en breve o fuera con su motivo.
- Bloques de hasta 330 s (antes, 240), y más plazo para que la voz de Google los lea.
- RUNBOOK: inventario, repaso final y otra vía para abrir los foros. Nuevo test `test_inventario`.

## 1.25.0 · 2026-12-26
- La canción entra justo donde el locutor empieza a presentarla: se transcribe ese trozo de la lectura (`voz.oir_inicio`, faster-whisper
  base) y se busca la frase. El cálculo por letras se equivocaba en 2–4 s cuando casi no hay pausa entre párrafos; queda de reserva.
- Nueva dependencia: `faster-whisper`. Nuevo test `test_encajar_lo_que_se_oye`.

## 1.24.1 · 2026-12-26
- RUNBOOK: resúmenes de X que llegan por correo (`noticias.correo_x`), como fuente de las voces y del feed.

## 1.24.0 · 2026-12-26
- `voces` enseña la descripción de cada vídeo, que viene en el RSS y antes se tiraba. No viaja en la sesión.
- Si el RSS falla, insiste unos dos minutos, y un fallo ya no borra los vídeos leídos antes ese mismo día.
- RUNBOOK: el tema del que hablen las voces entra siempre, encaje o no con las noticias. Búsquedas propias por voz (`buscar`, `dias`).
- Tests: descripción en `test_rss_de_youtube` y nuevo `test_un_fallo_no_borra_lo_leido`.

## 1.23.0 · 2026-12-26
- Indicativo al abrir la sesión (`perfil.yaml → voz.indicativo`, un audio del repositorio de datos). Se iguala a la fuerza de la voz y la
  sintonía, más corta, entra por debajo de su eco. Si falta o falla, abre la sintonía de siempre. Nuevo test `test_indicativo`.

## 1.22.0 · 2026-12-26
- Secciones habladas sobre una canción: una línea `[canción]` en el guion marca dónde entra la música, hasta 75 s antes de que calle la
  voz. La validación avisa si se pasa. «Anterior» y recargar durante la sección vuelven al bloque.
- `fijas/FECHA.json`: canciones elegidas a mano que suenan tras un bloque concreto (`seleccion.poner_fijas`).
- Buzón: «Escríbele a Telmo» en el panel de la web y comando `radio.py buzon`. `registrar` da los mensajes por contestados.
- ARCHITECTURE: la tarea sale todos los días (ponía L-V).
- Tests nuevos: `test_seccion_sobre_una_cancion`, `test_cancion_fija_tras_su_bloque` y `test_buzon`.

## 1.21.1 · 2026-12-26
- RUNBOOK: los foros se miran al principio y entrando por sus portadas, no por el buscador, que casi nunca devuelve los hilos
  del día. Si alguno se queda sin leer, se apunta en `registrar`.

## 1.21.0 · 2026-12-24
- `voces` distingue «no ha subido nada» de «no se ha podido leer el canal»: si el RSS de YouTube falla, lo dice con un AVISO
  (el 24-12 dio «0 vídeos» por un fallo y se perdió el vídeo de una voz). `youtube.ultimos_videos` devuelve `None` en ese caso.
  Nuevo test `test_rss_que_no_responde`.
- RUNBOOK: repetir `voces` si avisa, contar de qué va el vídeo nuevo de una voz, párrafo de «feed» en el bloque 1, Threads como
  último recurso y bloques más largos.

## 1.20.0 · 2026-12-23
- Fallos de YouTube: una canción que falla al precargarse ya no se vuelve a pedir en bucle (se pedía varias veces por segundo).
- Si se corta una canción que ya sonaba, se retoma por donde iba (dos intentos) y se deja de precargar. Tras tres canciones
  seguidas con fallo, se pasa a las noticias en vez de ir saltando.
- El panel de la lista muestra el último fallo con su código. Se añaden `origin` y la política de `Referer` que pide YouTube.

## 1.19.0 · 2026-12-22
- RUNBOOK: avisos útiles en «Tu día» (se configuran en el repositorio de datos).
- Interruptor «Solo noticias, por hoy»: se salta las canciones y corta cada bloque justo antes de presentar la suya (`pie`). Al día
  siguiente vuelve la música.
- La sesión puede salir todos los días; textos de la web y README al día.

## 1.18.0 · 2026-12-22
- Solape de radio: la canción entra por debajo (28 % de volumen) mientras el locutor la presenta y sube en 1,5 s cuando calla. El
  segundo de entrada lo calcula `voz.momento_de_la_cancion` a partir del último párrafo del guion y viaja en `sesion.json` (`pie`).
- El bloque que va antes de una canción acaba con la voz, sin cortinilla, y su fondo se retira al entrar la canción.
- Durante el solape, pausa detiene las dos cosas y «Otra» cambia la canción sin cortar la voz.
- Nuevo test `test_momento_de_la_cancion`.

## 1.17.0 · 2026-12-22
- El fondo `noche` es otro: pocas notas cortas que se pierden en un eco de oído a oído, sobre un acorde lejano. Dura 80 s, se
  aparta mientras se habla y tiene su propia entrada, cortinilla y cierre, más flojos. `etereo` no cambia.
- Volumen final: subida fija hasta -14 LUFS con limitador, en vez de `loudnorm`, que subía las partes flojas y dejaba la música de
  la entrada casi tan alta como la voz. Nuevo test `test_volumen_final`.

## 1.16.0 · 2026-12-22
- Entre dos bloques de noticias seguidos suena un dial de radio de 1,5 s (`musica.dial`), en lugar de un corte.
- Fondo nuevo opcional, `voz.fondo: noche`: dura 128 s en vez de 32, cambia de color muy despacio y se aparta mientras se habla.
  Si no se indica nada, sigue el de siempre (`etereo`).
- Nuevo test `test_fondo_y_dial`.

## 1.15.0 · 2026-12-22
- La voz de Google variaba de un bloque a otro: ahora se igualan el color y el volumen de cada tramo a una lectura de referencia
  (`voz.gemini.referencia`; `voz.referencia()` la calcula). El tono no se toca.
- Dos modelos de Gemini en cadena (`voz.gemini.modelos`), siempre el mismo para toda la sesión. Espera más larga al reintentar.
- Nuevo test `test_igualar_la_voz`.

## 1.14.1 · 2026-12-22
- Arreglado: la web se quedaba en blanco hasta bajar todos los audios (unos 10 MB; 11 segundos con 8 Mbps). Ahora se abre al
  momento y los audios bajan por detrás, primero el que toca. Si uno falla, lo dice y se reintenta con el botón grande.
- Al recargar, el navegador puede reutilizar los audios ya bajados.

## 1.14.0 · 2026-12-22
- La radio se llama **Onda Corta** (antes, Radio Gym) y la presenta un personaje. La dirección no cambia.
- Voz principal: Gemini TTS. Si falla, entra Supertonic, y si no, Piper, siempre la misma voz en todos los bloques.
- Supertonic: se recortan los silencios de los bordes de cada trozo (dejaban pausas de más de un segundo), los trozos son de
  tamaño parecido y se repiten los que salen con prisa o con otro tono.
- RUNBOOK: ver la lista de canciones antes de cerrar los guiones, para que el locutor las presente.
- Tests nuevos: `test_cosido_de_trozos`, `test_gemini` y la cadena de reservas.

## 1.13.1 · 2026-12-22
- RUNBOOK: Forocoches como fuente de foros, junto a Menéame y Hacker News. Reddit fuera (bloqueado).

## 1.13.0 · 2026-12-22
- Voz nueva: Supertonic 3 con una mezcla de sus voces (`perfil.yaml → voz.mezcla`). Funciona sin tarjeta gráfica.
- La voz anterior (Piper davefx) queda de reserva y entra sola, en todos los bloques, si la principal falla.
- Los bloques ya leídos se guardan un día en `.cache/leidos`: si `construir` se corta, al repetirlo sigue donde estaba.
- Nuevo test `TestVozReserva`.

## 1.12.0 · 2026-12-22
- Contraseña además del enlace: lo publicado se puede cifrar con una clave derivada de las dos cosas (PBKDF2). La web la
  pide una vez por navegador y no la guarda. Se activa con `radio.py activar-contrasena`. Nuevo test `TestContrasena`.
- Arreglado: un fallo de red al abrir la radio borraba la clave guardada.

## 1.11.0 · 2026-12-22
- Nuevo comando `publicar`: sube la sesión de hoy y quita las anteriores del historial público, sin tocar el del código.
  Usa `--force-with-lease`, así que no pisa cambios ajenos. Nuevo test `TestPublicar`.

## 1.10.0 · 2026-12-22
- Bloque de apertura opcional «Tu día» (bloque 0, `dia.txt`): el tiempo, la agenda y el correo. Si falta el guion, la
  sesión sale sin él. El guion no se guarda en ningún repositorio. Nuevo test `test_tu_dia`.
- RUNBOOK: leer hilos de foros para el tema principal de cada bloque, y pasos de «Tu día» con sus reglas.
- «Para ver luego»: como mucho 2 vídeos por voz, y más reintentos porque el RSS de YouTube falla a menudo (503).

## 1.9.0 · 2026-12-21
- **Tus voces:** `perfil.yaml → voces` guarda los creadores que sigue Pablo, con su tema, su bloque, su X y su
  canal de YouTube. El nuevo comando `radio.py voces`, que forma parte de `construir` y no es crítico,
  lee el RSS público de sus canales (`youtube.ultimos_videos`) y guarda los vídeos de los últimos días en
  `.build/voces.json`.
- `montar` añade `para_ver` a `sesion.json`, y la web lo muestra en el panel como «Para ver luego» con el enlace.
- RUNBOOK, paso 1.4: revisar qué han dicho sus voces y añadir una frase atribuida cuando encaje.
  Nuevo test `TestVoces`.

## 1.8.1 · 2026-12-20
- El fondo de las noticias pasa a ser un pad etéreo y sostenido (`VERSION = etereo-1`), a petición de Pablo y en la
  línea de los sonidos de arranque de consola de los 2000, pero original. Es un acorde abierto que no cambia
  (re, la, mi, si), con voces desafinadas por síntesis aditiva y brillo que respira, destellos cristalinos agudos,
  un grave que se hincha y una reverberación de 7,5 s. La sintonía se abre desde el silencio, pasando de apagada
  a brillante.

## 1.8.0 · 2026-12-20
- Música de fondo de las noticias nueva (`src/musica.py`, `VERSION = ambiente-1`): ambiente etéreo sin notas ni
  ritmo. Aire en bandas que respiran despacio, zumbido grave de parciales puros y reverberación larga. Las
  cortinillas pasan a ser soplos de aire. El fondo es un bucle de 32 s sin costura gracias a ruido periódico,
  frecuencias enteras por bucle y reverberación circular. Tiene menos energía entre 600 y 4000 Hz para no tapar
  la voz.
- `preparar` regenera la música si cambia `musica.VERSION`, aunque haya una copia en la caché.
- Temporizador: nueva opción de 0:30.

## 1.7.0 · 2026-12-20
- Temporizador de descanso al estilo del reloj de Android: anillo que se vacía, botón grande de play/pausa/parar,
  pausa con la cifra parpadeando, «+0:30», reinicio y, al acabar, cuenta en negativo con el anillo latiendo y tres
  dobles pitidos programados con el reloj de audio. Guarda su estado (también en pausa) si se recarga la página.
- Adelantar y retroceder dentro de la canción: barra deslizable con tiempos, botones de −10 s y +10 s y los
  mismos controles en la pantalla de bloqueo (Media Session: seekbackward, seekforward, seekto).
- Tipografía Outfit en lugar de Syne y Atkinson; índigo algo más oscuro. El botón de play del reproductor pasa a
  ser blanco y el amarillo queda para el temporizador.

## 1.6.0 · 2026-12-20
- Diseño minimalista para no distraer: fuera el dial, el vídeo y la portada. El centro de la pantalla es un
  **cronómetro de descanso** (1:00, 1:30, 2:00 o 3:00; se toca al acabar la serie). Al llegar a cero pita y vibra,
  y sigue contando en positivo. El pitido va programado con el reloj de audio para sonar con la pantalla apagada.
  La duración elegida y el descanso en curso sobreviven a una recarga.
- Reproductor fijo abajo (título, Otra, ♡ y mandos). La lista de la sesión, las favoritas, YouTube y «mantener la
  pantalla encendida» pasan a un panel que se abre desde la cabecera o tocando la canción.
- Los reproductores de YouTube siguen funcionando, pero fuera de la vista.

## 1.5.1 · 2026-12-20
- `perfil.yaml → youtube.activo: false` oculta «Guardar ♡ en YouTube» sin borrar el ID de cliente. Pausado hasta
  que Google deje entrar (error 403 access_denied: app en pruebas sin la cuenta como usuario de prueba).
- RUNBOOK: `construir` también prepara las reservas de «Otra».

## 1.5.0 · 2026-12-20
- Botón «Otra»: cambia la canción que suena por otra del mismo estilo sin pasar al bloque siguiente. Cada canción
  trae 3 reservas (`seleccion.reservas`, mismas reglas de pesos e historial, sin repetir artistas, verificadas en
  YouTube) que añade `seleccionar`; el subcomando `reservas` las añade a un plan ya hecho. Si un vídeo falla y no
  hay `alt`, se usa una reserva antes de saltar. Nuevo test `TestReservas`.
- Precarga entre canciones: dos reproductores de YouTube que se turnan. La siguiente canción queda cargada mientras
  suena la actual y el paso entre canciones es un fundido cruzado de 2,5 s.

## 1.4.0 · 2026-12-20
- El ♡ guarda la canción en una lista de YouTube (YouTube Data API, `playlistItems.insert`). El inicio de sesión
  se hace en el navegador con Google Identity Services y el permiso solo vive en la pestaña. Las ♡ hechas
  sin conexión quedan en una cola local (`radiogym-yt-pendientes`). Se elige o crea la lista desde la web.
- `radio.py montar` añade `youtube.client_id` (desde `perfil.yaml`) dentro de `sesion.json`, que se publica cifrado.
  Nuevo test `TestConfigWeb`.
- La caja «Guardar ♡ en YouTube» aparece aunque aún no haya favoritas, para conectar antes de entrenar.

## 1.3.2 · 2026-12-19
- RUNBOOK: paso de «la conversación» (posturas del debate público en las 1–2 noticias más debatidas).

## 1.3.1 · 2026-12-19
- Precarga: mientras suena un bloque de noticias, la canción siguiente se carga pausada y en silencio
  para que arranque al instante.

## 1.3.0 · 2026-12-19
- Acceso privado: la sesión y los audios se publican cifrados (AES-256-GCM, `src/cifrado.py`,
  subcomando `cifrar`, incluido en `construir`). La web pide el enlace personal (`#k=CLAVE`) y descifra
  con WebCrypto; sin clave muestra un candado.
- `.gitignore` y una prueba impiden publicar `sesion.json` o MP3 sin cifrar.

## 1.2.0 · 2026-12-19
- Estilo de voz configurable en `perfil.yaml → voz` (velocidad, expresividad, tono, procesado de radio).
- Música de los bloques según contexto (`contexto_bloques`): sintonía solo si las noticias abren la
  sesión; tras una canción la voz entra directa; cortinilla, cierre o nada a la salida.

## 1.1.0 · 2026-12-19
- Web rediseñada: dial de la sesión (barras por energía, aguja de progreso, tocar para saltar), barra de
  tiempo, anterior/pausa/siguiente grandes, «Después: …», lista plegable, pantalla final con resumen.
- Fundidos: entrada de 3 s y salida de 5 s en canciones; canción → noticias se solapan 2,5 s;
  el final del bloque de noticias enlaza con la canción.
- Instalable en la pantalla de inicio (manifest + iconos). Vibración al marcar ♡.
- Paleta «madrugada en Madrid» (índigo y sol) y tipografías Syne + Atkinson Hyperlegible.

## 1.0.0 · 2026-12-19
- Tareas programadas: diaria L-V a las 05:45 (Madrid) y revisión mensual el día 1 a las 10:41.
- Sistema estructurado: código en `src/`, datos en repo privado, RUNBOOK y MANTENIMIENTO.
- Selección de canciones por plantilla, pesos por género, historial (30 días sin repetir), artistas
  clave, listas activas y favoritas. Determinista por fecha.
- Verificación de vídeos con oEmbed y sustitución automática de los caídos.
- Favoritas: botón en la web → issue en el repo privado → `radio.py favoritas`.
- Diccionario de pronunciación para la voz.
- Modos: gimnasio (L-X-V), camino (M-J), nada (fin de semana).
- Pruebas automáticas (`tests/`).

## 0.3 · 2026-12-19
- Música de fondo nueva estilo house melódico; volumen igualado a -14 LUFS; retomar sesión; botón ♡.

## 0.1 · 2026-12-19
- Primer prototipo: reproductor web con YouTube + bloques de noticias con voz davefx.
