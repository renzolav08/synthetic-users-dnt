"""
Middleware transversal:
- request_id por petición y logs JSON sin datos personales (RNF-SEG-10)
- límite de 60 peticiones/min por IP (RNF-SEG-07)
- cabeceras de seguridad HTTP (RNF-SEG-05)
- errores genéricos hacia el cliente: el detalle solo queda en el log (S3)
"""
from __future__ import annotations

import json
import logging
import sys
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.security import config
from app.security.ratelimit import limitador


class _FormatoJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "nivel": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for campo in ("request_id", "user_id", "ruta", "metodo", "estado", "ms"):
            if hasattr(record, campo):
                datos[campo] = getattr(record, campo)
        return json.dumps(datos, ensure_ascii=False)


def configurar_logs():
    raiz = logging.getLogger()
    if any(isinstance(h.formatter, _FormatoJSON) for h in raiz.handlers):
        return
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(_FormatoJSON())
    raiz.handlers = [h]
    raiz.setLevel(logging.INFO)


log_http = logging.getLogger("http")

CABECERAS_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
    # La API solo devuelve JSON/SSE: no necesita cargar nada.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}
if config.ES_PRODUCCION:
    CABECERAS_SEGURIDAD["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

RUTAS_SIN_LIMITE = {"/health", "/api/health", "/"}


def instalar(app: FastAPI):
    configurar_logs()

    @app.middleware("http")
    async def seguridad(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        if len(rid) > 64 or not rid.replace("-", "").isalnum():
            rid = uuid.uuid4().hex[:16]
        request.state.request_id = rid
        inicio = time.perf_counter()

        if request.method != "OPTIONS" and request.url.path not in RUTAS_SIN_LIMITE:
            from app.security.deps import ip_cliente
            ok, reintentar = limitador.permitir(
                f"ip:{ip_cliente(request)}", config.RATE_IP_POR_MIN, 60
            )
            if not ok:
                resp = JSONResponse(
                    status_code=429,
                    content={"detail": f"Demasiadas peticiones. Espera {reintentar} s.",
                             "request_id": rid},
                    headers={"Retry-After": str(reintentar)},
                )
                _poner_cabeceras(resp, rid)
                return resp

        respuesta = await call_next(request)
        _poner_cabeceras(respuesta, rid, swagger=request.url.path in ("/docs", "/redoc"))
        log_http.info(
            "peticion",
            extra={
                "request_id": rid,
                "user_id": getattr(request.state, "user_id", None),
                "ruta": request.url.path,  # sin query string: puede llevar datos
                "metodo": request.method,
                "estado": respuesta.status_code,
                "ms": round((time.perf_counter() - inicio) * 1000, 1),
            },
        )
        return respuesta

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "request_id": getattr(request.state, "request_id", None)},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validacion_error(request: Request, exc: RequestValidationError):
        # No se devuelve el valor recibido (podría contener datos personales)
        errores = [
            {"campo": ".".join(str(p) for p in e.get("loc", [])[1:]), "error": e.get("msg")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": "Datos de entrada inválidos.", "errores": errores,
                     "request_id": getattr(request.state, "request_id", None)},
        )

    @app.exception_handler(Exception)
    async def error_interno(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", None)
        logging.getLogger("app").error(
            "error no controlado: %s", type(exc).__name__, exc_info=exc,
            extra={"request_id": rid, "ruta": request.url.path},
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Ocurrió un error interno. Intenta de nuevo en unos minutos.",
                     "request_id": rid},
        )


def _poner_cabeceras(respuesta, rid: str, swagger: bool = False):
    for k, v in CABECERAS_SEGURIDAD.items():
        if k == "Cache-Control" and "cache-control" in respuesta.headers:
            continue
        if swagger and k == "Content-Security-Policy":
            continue  # Swagger UI (solo en desarrollo) carga JS y CSS desde un CDN
        respuesta.headers.setdefault(k, v)
    respuesta.headers["X-Request-ID"] = rid
