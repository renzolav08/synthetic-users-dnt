"""
Configuración de seguridad leída del entorno (RNF-SEG-03: 0 secretos en el código).

En producción (ENVIRONMENT=production) el servidor NO arranca si falta JWT_SECRET
o si es más corta de 32 bytes. En desarrollo se genera una clave aleatoria por
proceso, de modo que nunca existe una clave fija versionada en el repositorio.
"""
import os
import secrets
import logging

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("seguridad")

ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
ES_PRODUCCION = ENVIRONMENT == "production"


def _leer_jwt_secret() -> str:
    valor = os.getenv("JWT_SECRET", "").strip()
    if valor:
        if len(valor) < 32:
            raise RuntimeError("JWT_SECRET debe tener al menos 32 caracteres (256 bits).")
        return valor
    if ES_PRODUCCION:
        raise RuntimeError(
            "Falta la variable de entorno JWT_SECRET. "
            "Genera una con: python -c \"import secrets;print(secrets.token_urlsafe(48))\""
        )
    logger.warning("JWT_SECRET no configurado: se usa una clave aleatoria de desarrollo.")
    return secrets.token_urlsafe(48)


JWT_SECRET = _leer_jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "synthetic-users-dnt"
TOKEN_HORAS = int(os.getenv("TOKEN_HORAS", "8"))  # RF-SEG-06: vence en 8 h

# RF-SEG-07: 5 intentos fallidos en 15 min bloquean cuenta e IP por 15 min
LOGIN_MAX_INTENTOS = 5
LOGIN_VENTANA_MIN = 15
LOGIN_BLOQUEO_MIN = 15

# RNF-SEG-07: 60 peticiones/min por IP y 10/min por usuario en endpoints LLM
RATE_IP_POR_MIN = int(os.getenv("RATE_IP_POR_MIN", "60"))
RATE_LLM_USUARIO_POR_MIN = int(os.getenv("RATE_LLM_USUARIO_POR_MIN", "10"))

# RF-SEG-11: archivos
MAX_ARCHIVO_BYTES = 10 * 1024 * 1024
MAX_PAGINAS_PDF = 20

# RNF-SEG-09: retención
RETENCION_SESIONES_DIAS = 365
RETENCION_LOGS_DIAS = 90

# RF-SEG-09: versión vigente del aviso de privacidad
VERSION_AVISO_PRIVACIDAD = os.getenv("VERSION_AVISO_PRIVACIDAD", "1.0-2026-12")

# RNF-SEG-06: CORS al dominio exacto
_origenes = os.getenv("FRONTEND_ORIGINS", "").strip()
def _con_esquema(origen: str) -> str:
    # Un dominio sin esquema (p. ej. "app.vercel.app") nunca coincide con el Origin del navegador
    if "://" not in origen:
        local = origen.startswith(("localhost", "127.0.0.1"))
        origen = ("http://" if local else "https://") + origen
    return origen.rstrip("/")


CORS_ORIGENES = [_con_esquema(o.strip()) for o in _origenes.split(",") if o.strip()]
if not ES_PRODUCCION:
    CORS_ORIGENES += ["http://localhost:3000", "http://127.0.0.1:3000"]

# URL pública del frontend, para los enlaces de recuperación de contraseña
FRONTEND_URL = _con_esquema(os.getenv("FRONTEND_URL", "").strip() or "http://localhost:3000")

# Correo (RF-SEG-08) vía Resend
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
CORREO_REMITENTE = os.getenv("CORREO_REMITENTE", "Synthetic Users DNT <onboarding@resend.dev>")

# Google: el id_token que entrega NextAuth se verifica contra Google y su
# audiencia debe ser este client id antes de emitir un token propio.
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
