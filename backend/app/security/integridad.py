"""
Integridad de la síntesis de la exploración (RF-11).

El nivel de confianza de la exploración pesa en el veredicto del debate. La
síntesis la calcula el servidor, pero viaja por el navegador hasta el debate,
así que el servidor la firma con HMAC-SHA256 al generarla y los endpoints del
debate rechazan una síntesis sin firma o modificada. La firma va ligada al
usuario: no sirve reutilizar la síntesis de otra cuenta.
"""
from __future__ import annotations

import hashlib
import hmac
import json

from app.security import config

CAMPO_FIRMA = "firma"

# Clave derivada: no se usa la JWT_SECRET directamente para otro propósito.
_CLAVE = hmac.new(config.JWT_SECRET.encode(), b"firma-sintesis-exploracion-v1", hashlib.sha256).digest()


def _normalizar(valor):
    """Iguala la serialización de Python y del navegador (1.0 y 1 son lo mismo en JSON)."""
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, dict):
        return {k: _normalizar(v) for k, v in valor.items() if k != CAMPO_FIRMA}
    if isinstance(valor, list):
        return [_normalizar(v) for v in valor]
    return valor


def _canonico(sintesis: dict, user_id: str) -> bytes:
    cuerpo = json.dumps(_normalizar(sintesis), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"{user_id}\n{cuerpo}".encode("utf-8")


def firmar_sintesis(sintesis: dict, user_id: str) -> str:
    return hmac.new(_CLAVE, _canonico(sintesis, user_id), hashlib.sha256).hexdigest()


def verificar_sintesis(sintesis: dict | None, user_id: str) -> bool:
    if not isinstance(sintesis, dict):
        return False
    firma = sintesis.get(CAMPO_FIRMA)
    if not isinstance(firma, str) or not firma:
        return False
    return hmac.compare_digest(firma, firmar_sintesis(sintesis, user_id))
