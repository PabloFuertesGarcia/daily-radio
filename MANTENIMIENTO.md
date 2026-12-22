# MANTENIMIENTO · Revisión mensual

Lo ejecuta una tarea programada el día 1 de cada mes (o a mano). Objetivo: que la radio siga sana y
siga sonando a lo que le gusta a Pablo.

## 1 · Revisión automática

```bash
git clone --depth 1 https://github.com/PabloFuertesGarcia/daily-radio
git clone --depth 1 https://github.com/PabloFuertesGarcia/daily-radio-data
cd daily-radio && pip install --break-system-packages -q -r requirements.txt
python3 src/radio.py favoritas --data ../daily-radio-data
python3 src/radio.py mantenimiento --data ../daily-radio-data
python3 -m unittest discover -s tests
```

`mantenimiento` comprueba en YouTube toda la bolsa (marca las caídas), y escribe
`informes/AAAA-MM.md`: sesiones del mes, fallos, reparto real frente al objetivo, artistas más sonados.

## 2 · Revisión con criterio

Lee el informe, `ejecuciones.jsonl` del mes y las issues abiertas del repo de datos. Busca:

- **Fallos repetidos** (mismo error varios días): diagnostícalo y propón el arreglo.
- **Reparto desviado** más de 10 puntos del objetivo en algún género: revisa por qué (¿pocos temas disponibles?).
- **Bolsa agotándose** en algún género (menos de 40 canciones disponibles no sonadas en 30 días): propón
  bajar `no_repetir_dias` o añadir canciones.
- **Favoritas**: si un artista acumula 3 o más, propón añadirlo a `artistas_clave`.
- **Novedades**: ¿alguna novedad ha acabado en favoritas? Ese estilo funciona.

## 3 · Cambios

- **Cambios automáticos permitidos:** marcar estados en `canciones.json`, cerrar issues de favoritas ya procesadas.
- **Todo lo demás se propone, no se aplica.** Pesos, artistas clave, calendario y temas de noticias
  los decide Pablo. Inclúyelo en el aviso.
- Si Pablo aprueba un cambio (en chat o en una issue), aplícalo en `perfil.yaml`, anótalo en
  `DECISIONES.md` con fecha y motivo, y súmalo a `CHANGELOG.md` si afecta al código.

## 4 · Aviso mensual

Un mensaje corto: cuántas sesiones, si hubo fallos, una o dos observaciones y las propuestas
pendientes de aprobar.

## 5 · Cada 3–6 meses: actualizar gustos

Pedir a Pablo un Google Takeout nuevo (YouTube y YouTube Music → listas de reproducción e historial,
de **las dos cuentas** de Google; cuáles son está en DECISIONES.md del repo de datos). Con él:

1. Identificar las canciones nuevas con oEmbed (`src/youtube.py`).
2. Clasificarlas por género (mismo criterio que `canciones.json`; ver ARCHITECTURE.md → Géneros).
3. Añadirlas a la bolsa sin duplicar y actualizar `listas_activas` según qué listas ha tocado.
4. Proponer cambios de pesos si los gustos se han movido.

## Contraseña y clave de acceso

La radio se abre con dos cosas: el enlace personal (`clave.txt`) y una contraseña que elige Pablo.
1. Pablo crea `contrasena.txt` en el repo de datos, desde la web de GitHub: una sola línea, 12 caracteres o más.
   No se la pidas por chat ni la muestres en pantalla, avisos o commits.
2. Con la sesión del día construida: `python3 src/radio.py activar-contrasena --data ../daily-radio-data` y después
   `publicar`. Genera también una clave nueva, así que el enlace anterior deja de abrir las sesiones nuevas.
3. Haz commit y push del repo de datos (`clave.txt`, `ENLACE.md` y `acceso.json`). Pablo abre el enlace nuevo.

- **Cambiar la contraseña:** Pablo edita `contrasena.txt`. La siguiente sesión ya la pide.
- **Si se filtra el enlace:** repite los pasos 2 y 3.
- Si la contraseña está activa y falta el fichero, el cifrado falla a propósito: nunca publiques sin ella.

## Guardar ♡ en YouTube: configurar el acceso de Google

Solo hace falta una vez. Lo hace Pablo con la cuenta donde tiene sus listas.
1. En https://console.cloud.google.com crea un proyecto (por ejemplo, «Radio Gym»). Es gratis y no pide tarjeta.
2. En «APIs y servicios → Biblioteca», activa **YouTube Data API v3**.
3. En «Pantalla de consentimiento de OAuth» (o «Google Auth Platform»), elige el tipo **Externo**, pon un nombre
   y tu correo, y añade tu cuenta como **usuario de prueba**.
4. En «Credenciales → Crear credenciales → ID de cliente de OAuth», elige el tipo **Aplicación web** y pon como
   **origen de JavaScript autorizado** `https://pablofuertesgarcia.github.io`.
5. Copia el ID de cliente (termina en `.apps.googleusercontent.com`) en `perfil.yaml → youtube.client_id`
   y vuelve a generar la sesión (`montar`, `validar`, `cifrar`). No es secreto, pero viaja cifrado igualmente.

Si Google responde **«Acceso bloqueado… 403 access_denied»**: la app está en pruebas y la cuenta no es usuaria
de prueba. Añádela en «Google Auth Platform → Público → Usuarios de prueba» o pulsa «Publicar app» (sigue siendo
solo para ti; Google enseña el aviso de app no verificada). Luego pon `youtube.activo: true` en `perfil.yaml`
(o borra la línea): la siguiente sesión ya trae el botón.

Límites: el permiso dura unos 60 minutos. Como la app no está verificada, Google muestra un aviso la primera vez.
Cada canción guardada consume 50 de las 10.000 unidades diarias gratuitas de la API.

## Mejoras pendientes (backlog)

- Curva de energía por BPM real (ahora se aproxima por género).
- Expresión en inglés del día (`ingles_del_dia` en el perfil; desactivada).
- Idea de la semana sobre hábitos (`idea_de_la_semana`; desactivada).
