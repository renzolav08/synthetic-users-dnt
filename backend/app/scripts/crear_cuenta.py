"""
Crea cuentas privilegiadas (ADMIN, AUDITOR, COORDINADOR, MENTOR).

Estas cuentas no se pueden crear por autorregistro (Tabla E4): las crea el
custodio desde la consola del servidor, con la contraseña escrita en el
momento y nunca guardada en el repositorio.

Uso (desde backend/):
    python -m app.scripts.crear_cuenta --email admin@upao.edu.pe --nombre "Nombre" --rol ADMIN
"""
import argparse
import asyncio
import getpass
import sys

from app import db
from app.security import config
from app.security.passwords import hash_password, validar_politica
from app.security.roles import ROLES_VALIDOS


async def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--email", required=True)
    p.add_argument("--nombre", required=True)
    p.add_argument("--rol", required=True, choices=sorted(ROLES_VALIDOS))
    p.add_argument("--cambiar-rol", action="store_true",
                   help="si la cuenta ya existe, solo cambia su rol")
    args = p.parse_args()

    from app.vector_store import init_tables
    await init_tables()
    await db.init_db()
    email = args.email.strip().lower()
    existente = await db.usuario_por_email(email)
    if existente:
        if not args.cambiar_rol:
            sys.exit("La cuenta ya existe. Usa --cambiar-rol para cambiar solo su rol.")
        await db.actualizar_usuario(existente["id"], rol=args.rol)
        await db.registrar_auditoria("cambio_rol_consola", "ok", user_id=existente["id"],
                                     detalle=f"{existente['rol']} -> {args.rol}")
        print(f"Rol actualizado: {email} ahora es {args.rol}")
        return

    pw = getpass.getpass("Contraseña: ")
    if pw != getpass.getpass("Repite la contraseña: "):
        sys.exit("Las contraseñas no coinciden.")
    motivo = validar_politica(pw, email, args.nombre)
    if motivo:
        sys.exit(motivo)
    u = await db.crear_usuario(email, args.nombre, hash_password(pw), args.rol,
                               consentimiento_version=config.VERSION_AVISO_PRIVACIDAD)
    await db.registrar_auditoria("cuenta_privilegiada_creada", "ok", user_id=u["id"], detalle=f"rol={args.rol}")
    print(f"Cuenta creada: {email} ({args.rol})")


if __name__ == "__main__":
    asyncio.run(main())
