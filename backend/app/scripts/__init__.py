"""Scripts de operación (cuentas privilegiadas, respaldos, pruebas de prompt injection)."""
import sys

# La consola de Windows usa cp1252 y los mensajes llevan emojis/tildes.
for _flujo in (sys.stdout, sys.stderr):
    try:
        _flujo.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
