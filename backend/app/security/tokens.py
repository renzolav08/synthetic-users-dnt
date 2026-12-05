"""
Tokens de sesión firmados con PyJWT (RNF-SEG-11 reemplaza python-jose,
afectado por CVE-2024-33663).
"""
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.security import config


def crear_token(usuario: dict) -> tuple[str, datetime]:
    ahora = datetime.now(timezone.utc)
    expira = ahora + timedelta(hours=config.TOKEN_HORAS)
    payload = {
        "sub": usuario["id"],
        "email": usuario["email"],
        "nombre": usuario["nombre"],
        "rol": usuario["rol"],
        "jti": uuid.uuid4().hex,
        "iat": ahora,
        "nbf": ahora,
        "exp": expira,
        "iss": config.JWT_ISSUER,
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM), expira


def decodificar_token(token: str) -> dict:
    """Lanza jwt.PyJWTError si la firma, el emisor o las fechas no son válidas."""
    return jwt.decode(
        token,
        config.JWT_SECRET,
        algorithms=[config.JWT_ALGORITHM],  # lista cerrada: impide alg=none
        issuer=config.JWT_ISSUER,
        options={"require": ["exp", "iat", "sub", "jti", "iss"]},
    )
