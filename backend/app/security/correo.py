"""Envío de correos transaccionales con Resend (recuperación de contraseña)."""
import html as _html
import logging

import httpx

from app.security import config

logger = logging.getLogger("seguridad.correo")


async def enviar_correo(destino: str, asunto: str, html: str) -> bool:
    if not config.RESEND_API_KEY:
        if not config.ES_PRODUCCION:
            # Solo en desarrollo: deja el contenido en consola para poder probar el flujo.
            logger.warning("RESEND_API_KEY vacío; correo NO enviado (modo desarrollo). Contenido: %s", html)
        else:
            logger.error("RESEND_API_KEY no configurado: no se pudo enviar el correo")
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as cliente:
            r = await cliente.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
                json={"from": config.CORREO_REMITENTE, "to": [destino],
                      "subject": asunto, "html": html},
            )
        if r.status_code >= 300:
            logger.error("Resend respondió %s", r.status_code)
            return False
        return True
    except httpx.HTTPError as e:
        logger.error("Error enviando correo: %s", type(e).__name__)
        return False


def html_recuperacion(nombre: str, enlace: str) -> str:
    nombre = _html.escape(nombre)
    enlace = _html.escape(enlace, quote=True)
    return f"""
<div style="font-family:Arial,sans-serif;max-width:520px">
  <h2>Restablecer tu contraseña</h2>
  <p>Hola {nombre}:</p>
  <p>Recibimos una solicitud para restablecer la contraseña de tu cuenta en
  Synthetic Users DNT. El enlace vence en 30 minutos y solo se puede usar una vez.</p>
  <p><a href="{enlace}" style="background:#4f46e5;color:#fff;padding:10px 16px;
  border-radius:6px;text-decoration:none">Crear una nueva contraseña</a></p>
  <p style="color:#666;font-size:13px">Si no fuiste tú, ignora este correo: tu contraseña
  no cambiará.</p>
</div>"""
