from contextlib import asynccontextmanager
import asyncio
import logging
import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.security import config  # valida JWT_SECRET al arrancar
from app.security import middleware as seguridad
from app.api import router
from app.db import aplicar_retencion, init_db

logger = logging.getLogger("app")


async def _retencion_diaria():
    """RNF-SEG-09: anonimiza sesiones de más de 12 meses y borra logs de más de 90 días."""
    while True:
        try:
            resultado = await aplicar_retencion(config.RETENCION_SESIONES_DIAS, config.RETENCION_LOGS_DIAS)
            logger.info("retención aplicada: %s", resultado)
        except Exception as e:
            logger.error("fallo en la retención: %s", type(e).__name__)
        await asyncio.sleep(24 * 3600)


def _iniciar_sentry():
    dsn = os.getenv("SENTRY_DSN", "")
    if not dsn:
        return
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=dsn, environment=config.ENVIRONMENT, traces_sample_rate=0.1,
                        send_default_pii=False)
    except ImportError:
        logger.warning("SENTRY_DSN configurado pero sentry-sdk no está instalado")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _iniciar_sentry()
    from app.vector_store import init_tables
    await init_tables()
    await init_db()
    tarea = asyncio.create_task(_retencion_diaria())
    yield
    tarea.cancel()


app = FastAPI(
    lifespan=lifespan,
    title="Synthetic Users DNT",
    description="Sistema multiagente de usuarios sintéticos basados en LLMs",
    version="2.0.0",
    # La documentación interactiva solo se publica fuera de producción
    docs_url=None if config.ES_PRODUCCION else "/docs",
    redoc_url=None if config.ES_PRODUCCION else "/redoc",
    openapi_url=None if config.ES_PRODUCCION else "/openapi.json",
)

seguridad.instalar(app)

# RNF-SEG-06: CORS solo para los orígenes exactos configurados (sin comodines)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGENES,
    allow_credentials=False,  # el token viaja en la cabecera Authorization, no en cookies
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
    max_age=600,
)


@app.get("/")
def root():
    return {"proyecto": "Synthetic Users DNT", "version": "2.0.0", "estado": "activo"}


@app.get("/health")
def health_check():
    return {"status": "OK"}


app.include_router(router, prefix="/api")
