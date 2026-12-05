"""
Dependencias de FastAPI que aplican los controles en cada endpoint:
autenticación (RF-SEG-03), rol (RF-SEG-04), aislamiento (RF-SEG-05),
consentimiento (RF-SEG-09), límites por minuto (RNF-SEG-07) y cuotas (RF-SEG-16).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import db
from app.security import config
from app.security.ratelimit import limitador
from app.security.roles import (
    CUOTA_DEBATES_DIA, CUOTA_LLAMADAS_DIA, Permiso, Rol, tiene_permiso,
)
from app.security.tokens import decodificar_token

logger = logging.getLogger("seguridad")

_bearer = HTTPBearer(auto_error=False)


def ip_cliente(request: Request) -> str:
    # Render agrega la IP real del cliente al final de X-Forwarded-For;
    # los valores anteriores los puede inventar el cliente, así que se ignoran.
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "desconocida"


def request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


async def auditar(
    request: Request | None, evento: str, resultado: str, user_id: str | None = None,
    recurso: str | None = None, detalle: str | None = None,
):
    """Registra un evento de seguridad (RF-SEG-14). Nunca interrumpe la petición."""
    try:
        await db.registrar_auditoria(
            evento=evento,
            resultado=resultado,
            user_id=user_id,
            ip=ip_cliente(request) if request else None,
            recurso=recurso or (request.url.path if request else None),
            detalle=detalle,
            request_id=request_id(request) if request else None,
        )
    except Exception as e:  # pragma: no cover - la auditoría no debe tumbar la API
        logger.warning("No se pudo registrar auditoría: %s", type(e).__name__)


def _no_autenticado(detalle: str = "Sesión inválida o expirada. Vuelve a iniciar sesión.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detalle,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def usuario_actual(
    request: Request,
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if cred is None or cred.scheme.lower() != "bearer" or not cred.credentials:
        await auditar(request, "acceso_sin_token", "401")
        raise _no_autenticado("Debes iniciar sesión.")
    try:
        payload = decodificar_token(cred.credentials)
    except jwt.PyJWTError:
        await auditar(request, "token_invalido", "401")
        raise _no_autenticado()
    if await db.token_revocado(payload["jti"]):
        await auditar(request, "token_revocado", "401", user_id=payload.get("sub"))
        raise _no_autenticado()
    usuario = await db.usuario_por_id(payload["sub"])
    if not usuario or not usuario.get("activo"):
        await auditar(request, "cuenta_inexistente_o_inactiva", "401", user_id=payload.get("sub"))
        raise _no_autenticado()
    usuario["_jti"] = payload["jti"]
    usuario["_exp"] = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    request.state.user_id = usuario["id"]
    return usuario


def requiere(permiso: Permiso):
    async def _dep(request: Request, usuario: dict = Depends(usuario_actual)) -> dict:
        if not tiene_permiso(usuario["rol"], permiso):
            await auditar(request, "acceso_denegado", "403", user_id=usuario["id"],
                          detalle=f"rol={usuario['rol']} permiso={permiso.value}")
            raise HTTPException(status_code=403, detail="Tu rol no tiene permiso para esta acción.")
        return usuario
    return _dep


def requiere_consentimiento(usuario: dict) -> None:
    if usuario.get("consentimiento_version") != config.VERSION_AVISO_PRIVACIDAD:
        raise HTTPException(
            status_code=428,
            detail={
                "codigo": "consentimiento_requerido",
                "mensaje": "Debes aceptar el aviso de privacidad vigente antes de usar el sistema.",
                "version": config.VERSION_AVISO_PRIVACIDAD,
            },
        )


def _limite_por_minuto(usuario: dict):
    ok, reintentar = limitador.permitir(
        f"llm:{usuario['id']}", config.RATE_LLM_USUARIO_POR_MIN, 60
    )
    if not ok:
        raise HTTPException(
            status_code=429,
            detail=f"Hiciste demasiadas consultas seguidas. Espera {reintentar} s e intenta de nuevo.",
            headers={"Retry-After": str(reintentar)},
        )


async def _cuota_llamadas(usuario: dict):
    tope = usuario.get("cuota_diaria_llm")
    tope = CUOTA_LLAMADAS_DIA.get(usuario["rol"]) if tope is None else tope
    if tope is None:
        return
    uso = await db.uso_de_hoy(usuario["id"])
    if uso["llamadas_llm"] >= tope:
        raise HTTPException(
            status_code=429,
            detail="Alcanzaste el límite diario de consultas de tu cuenta. Vuelve a intentarlo mañana.",
        )


def usuario_llm(permiso: Permiso = Permiso.CREAR_SESION):
    """Para endpoints que llaman al LLM: permiso + consentimiento + límites."""
    async def _dep(request: Request, usuario: dict = Depends(requiere(permiso))) -> dict:
        requiere_consentimiento(usuario)
        try:
            _limite_por_minuto(usuario)
            await _cuota_llamadas(usuario)
        except HTTPException:
            await auditar(request, "limite_excedido", "429", user_id=usuario["id"])
            raise
        await db.sumar_uso(usuario["id"], llamadas_llm=1)
        return usuario
    return _dep


async def consumir_cuota_debate(request: Request, usuario: dict):
    tope = usuario.get("cuota_diaria")
    if tope is None:
        tope = CUOTA_DEBATES_DIA.get(usuario["rol"])
    if tope is None:
        await db.sumar_uso(usuario["id"], debates=1)
        return
    uso = await db.uso_de_hoy(usuario["id"])
    if uso["debates"] >= tope:
        await auditar(request, "cuota_debates_excedida", "429", user_id=usuario["id"],
                      detalle=f"tope={tope}")
        raise HTTPException(
            status_code=429,
            detail=f"Llegaste a tu cuota de {tope} debates por día. Podrás lanzar otro mañana.",
        )
    await db.sumar_uso(usuario["id"], debates=1)


async def exigir_sesion_propia(request: Request, session_id: str | None, usuario: dict, tipo: str):
    """
    RF-SEG-05: el session_id lo genera el cliente; el primer uso lo asocia a su
    dueño y cualquier uso posterior por otra cuenta se rechaza como IDOR.
    """
    if not session_id:
        return
    if len(session_id) > 100:
        raise HTTPException(status_code=400, detail="Identificador de sesión inválido.")
    if not await db.registrar_sesion(session_id, usuario["id"], tipo):
        await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"],
                      detalle=f"session_id ajeno ({tipo})")
        raise HTTPException(status_code=404, detail="Sesión no encontrada.")


async def puede_ver_debate(usuario: dict, debate: dict) -> bool:
    rol = usuario["rol"]
    if debate.get("user_id") == usuario["id"]:
        return True
    if tiene_permiso(rol, Permiso.VER_TODAS):
        return True
    if tiene_permiso(rol, Permiso.VER_DNT) and debate.get("user_id"):
        dueno = await db.usuario_por_id(debate["user_id"])
        if dueno and dueno["rol"] == Rol.EMPRENDEDOR_DNT.value:
            return True
    if tiene_permiso(rol, Permiso.VER_COMPARTIDAS):
        return await db.esta_compartido(debate["id"], usuario["id"])
    return False
