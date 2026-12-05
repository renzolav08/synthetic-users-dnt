"""
Contraseñas: hash bcrypt con costo 12 (RNF-SEG-04) y política RF-SEG-02.
"""
from pathlib import Path

import bcrypt

BCRYPT_COSTO = 12

_RUTA_COMUNES = Path(__file__).with_name("contrasenas_comunes.txt")


def _cargar_comunes() -> frozenset[str]:
    try:
        lineas = _RUTA_COMUNES.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return frozenset()
    return frozenset(l.strip().lower() for l in lineas if l.strip() and not l.startswith("#"))


CONTRASENAS_COMUNES = _cargar_comunes()


def hash_password(plano: str) -> str:
    return bcrypt.hashpw(plano.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_COSTO)).decode()


def verificar_password(plano: str, hashed: str | None) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(plano.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# Hash fijo para gastar el mismo tiempo cuando el correo no existe y no revelar
# por tiempo de respuesta qué cuentas están registradas.
_HASH_SEÑUELO = hash_password("señuelo-para-tiempo-constante")


def gastar_tiempo_verificacion():
    verificar_password("x", _HASH_SEÑUELO)


def validar_politica(password: str, email: str = "", nombre: str = "") -> str | None:
    """Devuelve el motivo del rechazo, o None si la contraseña cumple."""
    if len(password) < 8:
        return "La contraseña debe tener al menos 8 caracteres"
    if len(password) > 128:
        return "La contraseña no puede superar los 128 caracteres"
    if any(c.isspace() for c in password):
        return "La contraseña no puede contener espacios"
    if not any(c.isupper() for c in password):
        return "La contraseña debe tener al menos una mayúscula"
    if not any(c.islower() for c in password):
        return "La contraseña debe tener al menos una minúscula"
    if not any(c.isdigit() for c in password):
        return "La contraseña debe tener al menos un número"
    bajo = password.lower()
    if bajo in CONTRASENAS_COMUNES or bajo.rstrip("0123456789!.@#$") in CONTRASENAS_COMUNES:
        return "Esa contraseña es demasiado común; elige otra"
    usuario = email.split("@")[0].lower() if email else ""
    if usuario and len(usuario) >= 4 and usuario in bajo:
        return "La contraseña no puede contener tu correo"
    return None
