"""
Entorno aislado para las pruebas de seguridad: SQLite temporal, sin
PostgreSQL ni claves de APIs, y los servicios LLM reemplazados por dobles.
"""
import asyncio
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="su-tests-")
os.environ["DATABASE_URL"] = ""
os.environ["DB_PATH"] = str(Path(_TMP) / "pruebas.db")
os.environ["ENVIRONMENT"] = "development"
os.environ["JWT_SECRET"] = "clave-solo-para-pruebas-automatizadas-0123456789abcdef"
os.environ.setdefault("DEEPSEEK_API_KEY", "sk-prueba")
os.environ.setdefault("TAVILY_API_KEY", "tvly-prueba")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402
from app.security import config  # noqa: E402
from app.security.passwords import hash_password  # noqa: E402
from app.security.ratelimit import bloqueo_ip, limitador  # noqa: E402
from app.security.tokens import crear_token  # noqa: E402

PASSWORD = "Prueba2026Segura"
_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session")
def cliente():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def limpiar_limites():
    limitador.reiniciar()
    bloqueo_ip.reiniciar()
    yield


_contador = {"n": 0}


@pytest.fixture
def crear_usuario():
    """Crea un usuario con el rol pedido y devuelve (usuario, cabeceras con token)."""
    def _crear(rol: str = "EMPRENDEDOR_EXTERNO", consentimiento: bool = True, proveedor="password"):
        _contador["n"] += 1
        email = f"usuario{_contador['n']}-{rol.lower()}@pruebas.pe"
        u = asyncio.run(db.crear_usuario(
            email=email, nombre="Usuario Prueba",
            hashed_password=_HASH if proveedor == "password" else None, rol=rol,
            proveedor=proveedor,
            consentimiento_version=config.VERSION_AVISO_PRIVACIDAD if consentimiento else None,
        ))
        token, _ = crear_token(u)
        return u, {"Authorization": f"Bearer {token}"}
    return _crear


@pytest.fixture
def llm_simulado(monkeypatch):
    """Reemplaza las llamadas al LLM por respuestas fijas (sin red ni costo)."""
    import app.api as api
    from app.schemas import ContextoDetectado

    async def _contexto(*a, **k):
        return ContextoDetectado(**CONTEXTO)

    async def _vacio(*a, **k):
        return {}

    async def _lista(*a, **k):
        return []

    async def _supuestos(*a, **k):
        return {"supuestos": []}

    async def _conversar(*a, **k):
        return {"respuesta": "respuesta simulada", "insights_jtbd": None}

    monkeypatch.setattr(api, "detectar_contexto", _contexto)
    monkeypatch.setattr(api, "buscar_contexto_web", _vacio)
    monkeypatch.setattr(api, "generar_todos_los_perfiles", _lista)
    monkeypatch.setattr(api, "ejecutar_debate", _lista)
    monkeypatch.setattr(api, "generar_consenso", _vacio)
    monkeypatch.setattr(api, "detectar_supuestos", _supuestos)
    monkeypatch.setattr(api, "conversar_con_perfil", _conversar)
    monkeypatch.setattr(api, "generar_contextualizacion", _vacio)

    async def _indexar(*a, **k):
        return 1

    monkeypatch.setattr(api, "indexar_documento", _indexar)
    return CONTEXTO


CONTEXTO = {
    "sector": "educación", "pais": "Perú", "region": "Trujillo", "idioma": "es",
    "usuarios_objetivo": "estudiantes", "modelo_negocio": "suscripción",
    "riesgos_detectados": [], "agentes": [],
}

PERFIL_MINIMO = {
    "stakeholder_id": "estudiantes", "stakeholder_nombre": "Estudiantes", "forma_de_hablar": {},
    "nombre": "Ana", "edad": 30, "ubicacion": "Trujillo", "ocupacion": "docente",
    "variante_descripcion": "x", "autopercepcion": "x", "creencias_centrales": [],
    "miedo_oculto": "x", "job_funcional": "x", "job_emocional": "x", "job_social": "x",
    "fricciones": [], "temores": [], "resultado_deseado": "x",
}
