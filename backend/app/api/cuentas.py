"""
Identidad y acceso, privacidad (Ley N.º 29733) y panel administrativo.

Rutas públicas: /auth/register, /auth/login, /auth/google, /auth/recuperar,
/auth/restablecer y /privacidad/aviso. Todo lo demás exige token.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field, field_validator

from app import db
from app.security import config
from app.security.correo import enviar_correo, html_recuperacion
from app.security.deps import auditar, ip_cliente, requiere, usuario_actual
from app.security.passwords import (
    gastar_tiempo_verificacion, hash_password, validar_politica, verificar_password,
)
from app.security.ratelimit import bloqueo_ip, limitador
from app.security.roles import (
    CUOTA_DEBATES_DIA, ROL_POR_DEFECTO, ROLES_VALIDOS, Permiso, Rol, permisos_de,
)
from app.security.tokens import crear_token

router = APIRouter()

_RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


def _normalizar_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not _RE_EMAIL.match(email):
        raise HTTPException(status_code=400, detail="Correo electrónico inválido.")
    return email


def _respuesta_sesion(usuario: dict) -> dict:
    token, expira = crear_token(usuario)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expira": expira.isoformat(),
        **_perfil(usuario),
    }


def _perfil(usuario: dict) -> dict:
    return {
        "id": usuario["id"],
        "nombre": usuario["nombre"],
        "email": usuario["email"],
        "rol": usuario["rol"],
        "permisos": permisos_de(usuario["rol"]),
        "proveedor": usuario.get("proveedor", "password"),
        "consentimiento_vigente": usuario.get("consentimiento_version") == config.VERSION_AVISO_PRIVACIDAD,
        "version_aviso": config.VERSION_AVISO_PRIVACIDAD,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Registro e inicio de sesión
# ══════════════════════════════════════════════════════════════════════════════

def _validar_nombre(v: str) -> str:
    v = " ".join(v.split())
    if not re.fullmatch(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ' .-]{2,80}", v):
        raise ValueError("El nombre solo puede contener letras, espacios y guiones")
    return v


class RegistroInput(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    nombre: str = Field(min_length=2, max_length=80)
    acepta_privacidad: bool = False
    version_aviso: Optional[str] = None

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, v: str) -> str:
        return _validar_nombre(v)


@router.post("/auth/register")
async def registrar(data: RegistroInput, request: Request):
    email = _normalizar_email(data.email)
    ok, _ = limitador.permitir(f"registro:{ip_cliente(request)}", 5, 3600)
    if not ok:
        raise HTTPException(status_code=429, detail="Demasiados registros desde esta red. Intenta más tarde.")
    if not data.acepta_privacidad:
        raise HTTPException(status_code=400, detail="Debes aceptar el aviso de privacidad para crear una cuenta.")
    motivo = validar_politica(data.password, email, data.nombre)
    if motivo:
        raise HTTPException(status_code=400, detail=motivo)
    if await db.usuario_por_email(email):
        await auditar(request, "registro", "rechazado", detalle="correo ya registrado")
        raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo.")
    usuario = await db.crear_usuario(
        email=email, nombre=data.nombre, hashed_password=hash_password(data.password),
        rol=ROL_POR_DEFECTO, consentimiento_version=config.VERSION_AVISO_PRIVACIDAD,
    )
    await auditar(request, "registro", "ok", user_id=usuario["id"])
    await auditar(request, "consentimiento", "ok", user_id=usuario["id"],
                  detalle=f"version={config.VERSION_AVISO_PRIVACIDAD}")
    return _respuesta_sesion(usuario)


_MENSAJE_LOGIN = "Correo o contraseña incorrectos."


@router.post("/auth/login")
async def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    ip = ip_cliente(request)
    restante = bloqueo_ip.bloqueada(ip)
    if restante:
        await auditar(request, "login_ip_bloqueada", "429")
        raise HTTPException(
            status_code=429,
            detail=f"Demasiados intentos fallidos. Espera {max(1, restante // 60)} min.",
            headers={"Retry-After": str(restante)},
        )

    email = (form_data.username or "").strip().lower()
    usuario = await db.usuario_por_email(email) if _RE_EMAIL.match(email) else None
    ahora = datetime.now(timezone.utc)

    if usuario and usuario.get("bloqueado_hasta"):
        hasta = datetime.fromisoformat(usuario["bloqueado_hasta"])
        if hasta > ahora:
            await auditar(request, "login_cuenta_bloqueada", "429", user_id=usuario["id"])
            minutos = max(1, int((hasta - ahora).total_seconds() // 60) + 1)
            raise HTTPException(
                status_code=429,
                detail=f"La cuenta está bloqueada temporalmente. Intenta en {minutos} min.",
            )

    if not usuario:
        gastar_tiempo_verificacion()
        valido = False
    else:
        valido = verificar_password(form_data.password, usuario.get("hashed_password"))

    if not valido or (usuario and not usuario.get("activo")):
        ip_bloqueada = bloqueo_ip.fallo(
            ip, config.LOGIN_MAX_INTENTOS, config.LOGIN_VENTANA_MIN, config.LOGIN_BLOQUEO_MIN
        )
        if ip_bloqueada:
            await auditar(request, "ip_bloqueada", "bloqueo", detalle="5 fallos en 15 min")
        if usuario:
            await _registrar_fallo_cuenta(request, usuario, ahora)
        await auditar(request, "login", "fallido", user_id=usuario["id"] if usuario else None)
        raise HTTPException(status_code=401, detail=_MENSAJE_LOGIN)

    bloqueo_ip.exito(ip)
    await db.actualizar_usuario(usuario["id"], intentos_fallidos=0, primer_fallo=None, bloqueado_hasta=None)
    await auditar(request, "login", "ok", user_id=usuario["id"])
    return _respuesta_sesion(usuario)


async def _registrar_fallo_cuenta(request: Request, usuario: dict, ahora: datetime):
    primer = usuario.get("primer_fallo")
    intentos = usuario.get("intentos_fallidos") or 0
    ventana = timedelta(minutes=config.LOGIN_VENTANA_MIN)
    if not primer or datetime.fromisoformat(primer) < ahora - ventana:
        primer, intentos = ahora.isoformat(), 0
    intentos += 1
    campos = {"intentos_fallidos": intentos, "primer_fallo": primer}
    if intentos >= config.LOGIN_MAX_INTENTOS:
        campos.update(
            bloqueado_hasta=(ahora + timedelta(minutes=config.LOGIN_BLOQUEO_MIN)).isoformat(),
            intentos_fallidos=0, primer_fallo=None,
        )
        await auditar(request, "cuenta_bloqueada", "bloqueo", user_id=usuario["id"],
                      detalle=f"{config.LOGIN_MAX_INTENTOS} fallos en {config.LOGIN_VENTANA_MIN} min")
    await db.actualizar_usuario(usuario["id"], **campos)


class GoogleInput(BaseModel):
    id_token: str = Field(max_length=4096)


@router.post("/auth/google")
async def login_google(data: GoogleInput, request: Request):
    """
    Canjea el id_token de Google (obtenido por NextAuth) por un token propio.
    El id_token se verifica con Google: firma, vencimiento, audiencia (nuestro
    client id) y correo verificado.
    """
    if not config.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=503, detail="El inicio de sesión con Google no está configurado.")
    try:
        async with httpx.AsyncClient(timeout=8) as cliente:
            r = await cliente.get(
                "https://oauth2.googleapis.com/tokeninfo", params={"id_token": data.id_token}
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="No se pudo verificar la cuenta de Google.")
    info = r.json() if r.status_code == 200 else {}
    if (
        info.get("aud") != config.GOOGLE_CLIENT_ID
        or info.get("iss") not in ("accounts.google.com", "https://accounts.google.com")
        or str(info.get("email_verified")).lower() != "true"
        or not info.get("email")
    ):
        await auditar(request, "login_google", "fallido")
        raise HTTPException(status_code=401, detail="Cuenta de Google no válida.")

    email = info["email"].lower()
    usuario = await db.usuario_por_email(email)
    if not usuario:
        nombre = (info.get("name") or email.split("@")[0])[:80]
        usuario = await db.crear_usuario(
            email=email, nombre=nombre, hashed_password=None, rol=ROL_POR_DEFECTO, proveedor="google",
        )
        await auditar(request, "registro_google", "ok", user_id=usuario["id"])
    if not usuario.get("activo"):
        raise HTTPException(status_code=401, detail="La cuenta está desactivada.")
    await auditar(request, "login_google", "ok", user_id=usuario["id"])
    return _respuesta_sesion(usuario)


@router.post("/auth/logout")
async def logout(request: Request, usuario: dict = Depends(usuario_actual)):
    await db.revocar_token(usuario["_jti"], usuario["_exp"])
    await auditar(request, "logout", "ok", user_id=usuario["id"])
    return {"ok": True}


@router.get("/auth/me")
async def yo(usuario: dict = Depends(usuario_actual)):
    uso = await db.uso_de_hoy(usuario["id"])
    tope = usuario.get("cuota_diaria")
    if tope is None:
        tope = CUOTA_DEBATES_DIA.get(usuario["rol"])
    return {**_perfil(usuario), "uso_hoy": uso, "cuota_debates_dia": tope}


# ── Recuperación de contraseña (RF-SEG-08) ────────────────────────────────────

class RecuperarInput(BaseModel):
    email: str = Field(max_length=254)


@router.post("/auth/recuperar")
async def recuperar(data: RecuperarInput, request: Request):
    respuesta = {"ok": True, "mensaje": "Si el correo está registrado, te enviamos un enlace para restablecer la contraseña."}
    ok, _ = limitador.permitir(f"recuperar:{ip_cliente(request)}", 5, 3600)
    if not ok:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes. Intenta más tarde.")
    email = (data.email or "").strip().lower()
    if not _RE_EMAIL.match(email):
        return respuesta
    usuario = await db.usuario_por_email(email)
    if not usuario or usuario.get("proveedor") != "password" or not usuario.get("activo"):
        return respuesta  # misma respuesta: no revela qué correos existen
    token = secrets.token_urlsafe(32)
    await db.guardar_reset(hashlib.sha256(token.encode()).hexdigest(), usuario["id"], minutos=30)
    enlace = f"{config.FRONTEND_URL}/restablecer?token={token}"
    await enviar_correo(usuario["email"], "Restablece tu contraseña", html_recuperacion(usuario["nombre"], enlace))
    await auditar(request, "recuperacion_solicitada", "ok", user_id=usuario["id"])
    return respuesta


class RestablecerInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(max_length=128)


@router.post("/auth/restablecer")
async def restablecer(data: RestablecerInput, request: Request):
    user_id = await db.consumir_reset(hashlib.sha256(data.token.encode()).hexdigest())
    if not user_id:
        await auditar(request, "restablecer", "fallido", detalle="enlace inválido o vencido")
        raise HTTPException(status_code=400, detail="El enlace no es válido o ya venció. Solicita uno nuevo.")
    usuario = await db.usuario_por_id(user_id)
    motivo = validar_politica(data.password, usuario["email"] if usuario else "")
    if motivo:
        raise HTTPException(status_code=400, detail=motivo)
    await db.actualizar_usuario(
        user_id, hashed_password=hash_password(data.password),
        intentos_fallidos=0, primer_fallo=None, bloqueado_hasta=None,
    )
    await auditar(request, "restablecer", "ok", user_id=user_id)
    return {"ok": True}


# ══════════════════════════════════════════════════════════════════════════════
# Privacidad y derechos ARCO (Ley N.º 29733) — RF-SEG-09 y RF-SEG-10
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/privacidad/aviso")
async def aviso_privacidad():
    return {
        "version": config.VERSION_AVISO_PRIVACIDAD,
        "titular_banco_datos": "Universidad Privada Antenor Orrego — DNT Startups UPAO",
        "finalidad": "Gestionar tu cuenta y permitirte explorar y evaluar ideas de negocio con usuarios sintéticos.",
        "datos_tratados": ["nombre", "correo electrónico", "ideas de negocio y conversaciones",
                           "documentos que subas", "registros de acceso (IP y fecha)"],
        "encargados_y_transferencia": [
            {"proveedor": "DeepSeek", "pais": "China", "uso": "generación de texto"},
            {"proveedor": "OpenAI", "pais": "Estados Unidos", "uso": "embeddings y voz"},
            {"proveedor": "Groq", "pais": "Estados Unidos", "uso": "transcripción de voz"},
            {"proveedor": "Tavily", "pais": "Estados Unidos", "uso": "búsqueda web (sin datos personales)"},
            {"proveedor": "Simli", "pais": "Estados Unidos", "uso": "avatares"},
            {"proveedor": "Render y Vercel", "pais": "Estados Unidos", "uso": "alojamiento"},
        ],
        "retencion": f"Sesiones: {config.RETENCION_SESIONES_DIAS // 30} meses y luego se anonimizan. "
                     f"Registros de seguridad: {config.RETENCION_LOGS_DIAS} días.",
        "derechos": "Acceso, rectificación, cancelación y oposición desde 'Mi cuenta' o escribiendo a la coordinación de DNT Startups UPAO.",
    }


class ConsentimientoInput(BaseModel):
    version: str = Field(max_length=40)
    acepta: bool


@router.post("/privacidad/consentimiento")
async def registrar_consentimiento(data: ConsentimientoInput, request: Request,
                                   usuario: dict = Depends(usuario_actual)):
    if not data.acepta:
        await auditar(request, "consentimiento", "rechazado", user_id=usuario["id"])
        raise HTTPException(status_code=400, detail="Sin consentimiento no es posible usar el sistema.")
    if data.version != config.VERSION_AVISO_PRIVACIDAD:
        raise HTTPException(status_code=409, detail="El aviso cambió. Recarga la página y vuelve a leerlo.")
    await db.actualizar_usuario(
        usuario["id"], consentimiento_version=data.version,
        consentimiento_fecha=datetime.now(timezone.utc).isoformat(),
    )
    await auditar(request, "consentimiento", "ok", user_id=usuario["id"], detalle=f"version={data.version}")
    return {"ok": True, "version": data.version}


@router.get("/cuenta/exportar")
async def exportar_mis_datos(request: Request, usuario: dict = Depends(usuario_actual)):
    datos = await db.exportar_datos_usuario(usuario["id"])
    from app.vector_store import documentos_de_sesiones
    sesiones = await db.sesiones_de_usuario(usuario["id"])
    datos["documentos"] = await documentos_de_sesiones(sesiones)
    datos["generado"] = datetime.now(timezone.utc).isoformat()
    await auditar(request, "arco_acceso_exportar", "ok", user_id=usuario["id"])
    return Response(
        content=json.dumps(datos, ensure_ascii=False, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="mis-datos-synthetic-users.json"'},
    )


class RectificarInput(BaseModel):
    nombre: str = Field(min_length=2, max_length=80)

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, v: str) -> str:
        return _validar_nombre(v)


@router.patch("/cuenta")
async def rectificar(data: RectificarInput, request: Request, usuario: dict = Depends(usuario_actual)):
    await db.actualizar_usuario(usuario["id"], nombre=data.nombre)
    await auditar(request, "arco_rectificacion", "ok", user_id=usuario["id"])
    return {"ok": True, "nombre": data.nombre}


class CambiarPasswordInput(BaseModel):
    actual: str = Field(max_length=128)
    nueva: str = Field(max_length=128)


@router.post("/cuenta/cambiar-password")
async def cambiar_password(data: CambiarPasswordInput, request: Request,
                           usuario: dict = Depends(usuario_actual)):
    if not verificar_password(data.actual, usuario.get("hashed_password")):
        await auditar(request, "cambio_password", "fallido", user_id=usuario["id"])
        raise HTTPException(status_code=400, detail="La contraseña actual no es correcta.")
    motivo = validar_politica(data.nueva, usuario["email"], usuario["nombre"])
    if motivo:
        raise HTTPException(status_code=400, detail=motivo)
    await db.actualizar_usuario(usuario["id"], hashed_password=hash_password(data.nueva))
    await auditar(request, "cambio_password", "ok", user_id=usuario["id"])
    return {"ok": True}


class EliminarCuentaInput(BaseModel):
    confirmacion: str
    password: Optional[str] = None


@router.delete("/cuenta")
async def eliminar_cuenta(data: EliminarCuentaInput, request: Request,
                          usuario: dict = Depends(usuario_actual)):
    if data.confirmacion != "ELIMINAR":
        raise HTTPException(status_code=400, detail="Escribe ELIMINAR para confirmar.")
    if usuario.get("proveedor") == "password" and not verificar_password(
        data.password or "", usuario.get("hashed_password")
    ):
        raise HTTPException(status_code=400, detail="La contraseña no es correcta.")
    if usuario["rol"] == Rol.ADMIN.value:
        admins = [u for u in await db.listar_usuarios() if u["rol"] == Rol.ADMIN.value and u["activo"]]
        if len(admins) <= 1:
            raise HTTPException(status_code=409, detail="No puedes eliminar la única cuenta de administrador.")
    sesiones = await db.sesiones_de_usuario(usuario["id"])
    debates = await db.get_debates_usuario(usuario["id"], limit=10_000)
    from app.vector_store import borrar_vectores_de_sesiones
    vectores = await borrar_vectores_de_sesiones(sesiones + [d["id"] for d in debates])
    await db.eliminar_datos_usuario(usuario["id"])
    await db.revocar_token(usuario["_jti"], usuario["_exp"])
    await auditar(request, "arco_cancelacion", "ok", user_id=usuario["id"],
                  detalle=f"debates={len(debates)} vectores={vectores}")
    return {"ok": True, "debates_eliminados": len(debates), "vectores_eliminados": vectores}


# ══════════════════════════════════════════════════════════════════════════════
# Panel administrativo (RF-SEG-15)
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/admin/usuarios")
async def admin_usuarios(request: Request, usuario: dict = Depends(requiere(Permiso.VINCULAR_DNT))):
    usuarios = await db.listar_usuarios()
    await auditar(request, "admin_listar_usuarios", "ok", user_id=usuario["id"])
    if usuario["rol"] != Rol.ADMIN.value:
        # El coordinador solo ve lo necesario para vincular emprendedores a DNT
        permitidos = {Rol.EMPRENDEDOR_EXTERNO.value, Rol.EMPRENDEDOR_DNT.value}
        usuarios = [
            {k: u[k] for k in ("id", "email", "nombre", "rol", "created_at")}
            for u in usuarios if u["rol"] in permitidos
        ]
    return {"usuarios": usuarios, "roles": sorted(ROLES_VALIDOS)}


class CambioUsuarioInput(BaseModel):
    rol: Optional[str] = None
    activo: Optional[bool] = None
    cuota_diaria: Optional[int] = Field(default=None, ge=0, le=1000)
    desbloquear: Optional[bool] = None


@router.patch("/admin/usuarios/{user_id}")
async def admin_cambiar_usuario(user_id: str, data: CambioUsuarioInput, request: Request,
                                usuario: dict = Depends(requiere(Permiso.VINCULAR_DNT))):
    objetivo = await db.usuario_por_id(user_id)
    if not objetivo:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    es_admin = usuario["rol"] == Rol.ADMIN.value
    cambios: dict = {}

    if data.rol is not None:
        if data.rol not in ROLES_VALIDOS:
            raise HTTPException(status_code=400, detail="Rol inválido.")
        if objetivo["id"] == usuario["id"]:
            raise HTTPException(status_code=400, detail="No puedes cambiar tu propio rol.")
        if not es_admin:
            vinculables = {Rol.EMPRENDEDOR_EXTERNO.value, Rol.EMPRENDEDOR_DNT.value}
            if data.rol not in vinculables or objetivo["rol"] not in vinculables:
                await auditar(request, "acceso_denegado", "403", user_id=usuario["id"],
                              detalle="coordinador intentó asignar un rol no permitido")
                raise HTTPException(status_code=403, detail="Solo puedes vincular o desvincular emprendedores de DNT.")
        cambios["rol"] = data.rol

    if any(v is not None for v in (data.activo, data.cuota_diaria, data.desbloquear)) and not es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede cambiar estado, cuotas o bloqueos.")
    if data.activo is not None:
        if objetivo["id"] == usuario["id"]:
            raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta.")
        cambios["activo"] = 1 if data.activo else 0
    if data.cuota_diaria is not None:
        cambios["cuota_diaria"] = data.cuota_diaria
    if data.desbloquear:
        cambios.update(bloqueado_hasta=None, intentos_fallidos=0, primer_fallo=None)

    if not cambios:
        raise HTTPException(status_code=400, detail="No hay cambios que aplicar.")
    await db.actualizar_usuario(user_id, **cambios)
    detalle = ", ".join(f"{k}={v}" for k, v in cambios.items())
    if "rol" in cambios:
        detalle = f"rol {objetivo['rol']} -> {cambios['rol']}; " + detalle
    await auditar(request, "admin_cambio_usuario", "ok", user_id=usuario["id"],
                  recurso=f"usuario:{user_id}", detalle=detalle)
    return {"ok": True, "usuario": _perfil(await db.usuario_por_id(user_id))}


@router.get("/admin/consumo")
async def admin_consumo(request: Request, usuario: dict = Depends(requiere(Permiso.PANEL_CONSUMO))):
    await auditar(request, "admin_consumo", "ok", user_id=usuario["id"])
    por_usuario = await db.consumo_por_usuario()
    por_sesion = await db.consumo_por_sesion()
    return {
        "por_usuario": por_usuario,
        "por_sesion": por_sesion,
        "total_usd": round(sum(float(u["costo_usd"] or 0) for u in por_usuario), 4),
    }


@router.get("/admin/reportes")
async def admin_reportes(request: Request, usuario: dict = Depends(requiere(Permiso.PANEL_AGREGADO))):
    await auditar(request, "admin_reportes", "ok", user_id=usuario["id"])
    return await db.reporte_agregado([Rol.EMPRENDEDOR_DNT.value])


@router.get("/admin/auditoria")
async def admin_auditoria(request: Request, limit: int = 200, evento: Optional[str] = None,
                          usuario: dict = Depends(requiere(Permiso.VER_AUDITORIA))):
    limit = max(1, min(limit, 1000))
    await auditar(request, "admin_auditoria", "ok", user_id=usuario["id"])
    return {"eventos": await db.leer_auditoria(limit, evento)}


@router.get("/admin/respaldo")
async def admin_respaldo(request: Request, usuario: dict = Depends(requiere(Permiso.RESPALDOS))):
    """Respaldo lógico de las tablas relacionales (JSON comprimido)."""
    datos = await db.volcar_tablas()
    contenido = gzip.compress(json.dumps(
        {"generado": datetime.now(timezone.utc).isoformat(), "tablas": datos},
        ensure_ascii=False, default=str,
    ).encode("utf-8"))
    await auditar(request, "respaldo_descargado", "ok", user_id=usuario["id"],
                  detalle=", ".join(f"{k}={len(v)}" for k, v in datos.items()))
    nombre = f"respaldo-synthetic-users-{datetime.now(timezone.utc):%Y%m%d-%H%M}.json.gz"
    return Response(content=contenido, media_type="application/gzip",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.post("/admin/retencion")
async def admin_retencion(request: Request, usuario: dict = Depends(requiere(Permiso.RESPALDOS))):
    resultado = await db.aplicar_retencion(config.RETENCION_SESIONES_DIAS, config.RETENCION_LOGS_DIAS)
    await auditar(request, "retencion_manual", "ok", user_id=usuario["id"], detalle=str(resultado))
    return resultado
