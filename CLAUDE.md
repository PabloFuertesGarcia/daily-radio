# Onda Corta · notas para Claude

- Ejecución diaria: sigue **RUNBOOK.md** al pie de la letra. Mantenimiento mensual: **MANTENIMIENTO.md**.
- Antes de cambiar comportamiento, lee **ARCHITECTURE.md** y `DECISIONES.md` del repo privado `daily-radio-data`.
- Este repo es **público**: aquí solo va la web, el código y la documentación. Nada personal
  (gustos detallados, listas, historial, cuentas, favoritas): eso va en `daily-radio-data`.
- Lo publicado va **cifrado** (`sesion.enc`, `audio/*.bin`). Nunca subas `sesion.json` ni MP3 legibles.
  La clave está en `daily-radio-data/clave.txt` y no se copia a ningún otro sitio.
- La contraseña (`contrasena.txt` del repo de datos) no se pide por chat ni se muestra nunca.
- La clave de la voz de Google (`gemini.txt` del repo de datos) tampoco se muestra ni se copia aquí.
- La sesión se sube solo con `python3 src/radio.py publicar`, que deja en el historial público únicamente la de hoy.
  Los cambios de código van en commits aparte, sin `sesion.enc` ni `audio/`.
- Tras cambiar código: `python3 -m unittest discover -s tests` y apunta el cambio en CHANGELOG.md.
- Commits con `-c user.name="Radio Gym" -c user.email="noreply@anthropic.com"`; push con `-c push.negotiate=true`.
