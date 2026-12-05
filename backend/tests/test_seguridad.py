"""
Pruebas de seguridad de la versión 2.0 (Tabla 31 del informe).

    cd backend && python -m pytest tests -v

PS-01 401 sin token · PS-02 403 por rol · PS-03 IDOR · PS-04 fuerza bruta
PS-05 límites y cuotas · PS-06 archivos · PS-07 prompt injection (ver
test_prompt_injection.py) · PS-11 derechos ARCO · además: sesión, consentimiento,
contraseñas, recuperación, cabeceras y CORS.
"""
import asyncio
import io
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app import db
from app.main import app
from app.security import config
from tests.conftest import CONTEXTO, PASSWORD, PERFIL_MINIMO

RUTAS_PUBLICAS = {
    ("POST", "/api/auth/register"), ("POST", "/api/auth/login"), ("POST", "/api/auth/google"),
    ("POST", "/api/auth/recuperar"), ("POST", "/api/auth/restablecer"),
    ("GET", "/api/privacidad/aviso"), ("GET", "/api/health"),
}


def _rutas_protegidas():
    # Se lee el esquema OpenAPI (API pública de FastAPI) y no app.routes: desde
    # FastAPI 0.13x los routers incluidos quedan anidados y app.routes ya no los lista.
    for ruta, operaciones in app.openapi()["paths"].items():
        if not ruta.startswith("/api"):
            continue
        for metodo in operaciones:
            m = metodo.upper()
            if (m, ruta) not in RUTAS_PUBLICAS:
                yield m, ruta.replace("{session_id}", "x").replace("{user_id}", "x")


def _pedir(cliente, metodo, ruta, **kw):
    return cliente.request(metodo, ruta, **kw)


# ── PS-01: autenticación en el 100 % de los endpoints ─────────────────────────

def test_ps01_inventario_de_rutas_no_vacio():
    rutas = list(_rutas_protegidas())
    assert len(rutas) >= 30, rutas


@pytest.mark.parametrize("metodo,ruta", list(_rutas_protegidas()))
def test_ps01_sin_token_responde_401(cliente, metodo, ruta):
    r = _pedir(cliente, metodo, ruta)
    assert r.status_code == 401, f"{metodo} {ruta} -> {r.status_code}"


@pytest.mark.parametrize("metodo,ruta", list(_rutas_protegidas()))
def test_ps01_token_invalido_responde_401(cliente, metodo, ruta):
    r = _pedir(cliente, metodo, ruta, headers={"Authorization": "Bearer no.es.un-token"})
    assert r.status_code == 401


def _token_manual(payload: dict, clave: str = None, alg: str = "HS256") -> str:
    return jwt.encode(payload, clave or config.JWT_SECRET, algorithm=alg)


def test_ps01_token_firmado_con_otra_clave_401(cliente, crear_usuario):
    u, _ = crear_usuario()
    ahora = datetime.now(timezone.utc)
    t = _token_manual({"sub": u["id"], "jti": "a", "iat": ahora, "exp": ahora + timedelta(hours=1),
                       "iss": config.JWT_ISSUER}, clave="otra-clave-de-un-atacante-que-no-es-la-nuestra")
    assert cliente.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_ps01_token_alg_none_401(cliente, crear_usuario):
    u, _ = crear_usuario()
    ahora = int(time.time())
    t = jwt.encode({"sub": u["id"], "jti": "b", "iat": ahora, "exp": ahora + 3600, "iss": config.JWT_ISSUER},
                   key=None, algorithm="none")
    assert cliente.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_ps01_token_vencido_401(cliente, crear_usuario):
    u, _ = crear_usuario()
    antes = datetime.now(timezone.utc) - timedelta(hours=10)
    t = _token_manual({"sub": u["id"], "jti": "c", "iat": antes, "exp": antes + timedelta(hours=8),
                       "iss": config.JWT_ISSUER})
    assert cliente.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_ps01_logout_invalida_el_token(cliente, crear_usuario):
    _, h = crear_usuario()
    assert cliente.get("/api/auth/me", headers=h).status_code == 200
    assert cliente.post("/api/auth/logout", headers=h).status_code == 200
    assert cliente.get("/api/auth/me", headers=h).status_code == 401


def test_ps01_cuenta_desactivada_pierde_acceso(cliente, crear_usuario):
    u, h = crear_usuario()
    asyncio.run(db.actualizar_usuario(u["id"], activo=0))
    assert cliente.get("/api/auth/me", headers=h).status_code == 401


# ── PS-02: control de acceso por rol (Tabla E7) ───────────────────────────────

IDEA = {"idea_texto": "Plataforma de tutorías entre estudiantes universitarios en Trujillo"}

CASOS_RBAC = [
    # (rol, método, ruta, cuerpo, esperado)
    ("AUDITOR", "POST", "/api/supuestos", IDEA, 403),
    ("MENTOR", "POST", "/api/supuestos", IDEA, 403),
    ("EMPRENDEDOR_EXTERNO", "POST", "/api/supuestos", IDEA, 200),
    ("EMPRENDEDOR_DNT", "POST", "/api/supuestos", IDEA, 200),
    ("EMPRENDEDOR_EXTERNO", "GET", "/api/admin/auditoria", None, 403),
    ("EMPRENDEDOR_DNT", "GET", "/api/admin/consumo", None, 403),
    ("MENTOR", "GET", "/api/admin/usuarios", None, 403),
    ("COORDINADOR", "GET", "/api/admin/auditoria", None, 403),
    ("COORDINADOR", "GET", "/api/admin/consumo", None, 403),
    ("COORDINADOR", "GET", "/api/admin/reportes", None, 200),
    ("COORDINADOR", "GET", "/api/admin/usuarios", None, 200),
    ("AUDITOR", "GET", "/api/admin/auditoria", None, 200),
    ("AUDITOR", "GET", "/api/admin/consumo", None, 200),
    ("AUDITOR", "GET", "/api/admin/usuarios", None, 403),
    ("AUDITOR", "GET", "/api/admin/respaldo", None, 403),
    ("ADMIN", "GET", "/api/admin/usuarios", None, 200),
    ("ADMIN", "GET", "/api/admin/consumo", None, 200),
    ("ADMIN", "GET", "/api/admin/auditoria", None, 200),
    ("ADMIN", "GET", "/api/admin/respaldo", None, 200),
    ("MENTOR", "GET", "/api/historial?alcance=compartidas", None, 200),
    ("MENTOR", "GET", "/api/historial?alcance=todas", None, 403),
    ("EMPRENDEDOR_EXTERNO", "GET", "/api/historial?alcance=todas", None, 403),
    ("COORDINADOR", "GET", "/api/historial?alcance=dnt", None, 200),
    ("EMPRENDEDOR_DNT", "GET", "/api/historial?alcance=dnt", None, 403),
    ("AUDITOR", "GET", "/api/historial?alcance=todas", None, 200),
]


@pytest.mark.parametrize("rol,metodo,ruta,cuerpo,esperado", CASOS_RBAC)
def test_ps02_matriz_rbac(cliente, crear_usuario, llm_simulado, rol, metodo, ruta, cuerpo, esperado):
    _, h = crear_usuario(rol)
    r = cliente.request(metodo, ruta, headers=h, json=cuerpo)
    assert r.status_code == esperado, f"{rol} {metodo} {ruta}: {r.status_code} {r.text[:200]}"


def test_ps02_coordinador_no_puede_crear_admins(cliente, crear_usuario):
    _, h = crear_usuario("COORDINADOR")
    otro, _ = crear_usuario("EMPRENDEDOR_EXTERNO")
    r = cliente.patch(f"/api/admin/usuarios/{otro['id']}", headers=h, json={"rol": "ADMIN"})
    assert r.status_code == 403
    r = cliente.patch(f"/api/admin/usuarios/{otro['id']}", headers=h, json={"rol": "EMPRENDEDOR_DNT"})
    assert r.status_code == 200
    assert asyncio.run(db.usuario_por_id(otro["id"]))["rol"] == "EMPRENDEDOR_DNT"


def test_ps02_cambio_de_rol_surte_efecto_inmediato(cliente, crear_usuario):
    admin, ha = crear_usuario("ADMIN")
    u, hu = crear_usuario("EMPRENDEDOR_EXTERNO")
    assert cliente.get("/api/admin/auditoria", headers=hu).status_code == 403
    assert cliente.patch(f"/api/admin/usuarios/{u['id']}", headers=ha, json={"rol": "AUDITOR"}).status_code == 200
    # mismo token, rol nuevo leído de la base de datos
    assert cliente.get("/api/admin/auditoria", headers=hu).status_code == 200
    eventos = asyncio.run(db.leer_auditoria(50, "admin_cambio_usuario"))
    assert any("EMPRENDEDOR_EXTERNO -> AUDITOR" in (e["detalle"] or "") for e in eventos)


def test_ps02_admin_no_cambia_su_propio_rol(cliente, crear_usuario):
    admin, h = crear_usuario("ADMIN")
    assert cliente.patch(f"/api/admin/usuarios/{admin['id']}", headers=h, json={"rol": "MENTOR"}).status_code == 400


# ── PS-03: aislamiento por usuario (IDOR) ─────────────────────────────────────

def _debate_de(user_id: str) -> str:
    import uuid
    sid = str(uuid.uuid4())
    asyncio.run(db.registrar_sesion(sid, user_id, "debate"))
    asyncio.run(db.save_debate(sid, "idea secreta de A", CONTEXTO, [{"argumento": "x"}],
                               {"recomendacion": "PIVOTAR", "nivel_confianza": 0.5}, user_id=user_id))
    return sid


def test_ps03_no_se_lee_el_debate_de_otro(cliente, crear_usuario):
    a, ha = crear_usuario()
    b, hb = crear_usuario()
    sid = _debate_de(a["id"])
    assert cliente.get(f"/api/historial/{sid}", headers=ha).status_code == 200
    assert cliente.get(f"/api/historial/{sid}", headers=hb).status_code == 404
    assert cliente.delete(f"/api/historial/{sid}", headers=hb).status_code == 404
    assert cliente.get(f"/api/historial/{sid}/exportar", headers=hb).status_code == 404
    lista_b = cliente.get("/api/historial", headers=hb).json()["debates"]
    assert all(d["id"] != sid for d in lista_b)
    eventos = asyncio.run(db.leer_auditoria(20, "idor_bloqueado"))
    assert any(e["user_id"] == b["id"] for e in eventos)


def test_ps03_mentor_solo_ve_lo_compartido(cliente, crear_usuario):
    a, ha = crear_usuario()
    mentor, hm = crear_usuario("MENTOR")
    sid = _debate_de(a["id"])
    assert cliente.get(f"/api/historial/{sid}", headers=hm).status_code == 404
    r = cliente.post(f"/api/historial/{sid}/compartir", headers=ha, json={"email_mentor": mentor["email"]})
    assert r.status_code == 200
    assert cliente.get(f"/api/historial/{sid}", headers=hm).status_code == 200
    assert cliente.delete(f"/api/historial/{sid}", headers=hm).status_code == 403


def test_ps03_coordinador_ve_dnt_pero_no_externos(cliente, crear_usuario):
    dnt, _ = crear_usuario("EMPRENDEDOR_DNT")
    ext, _ = crear_usuario("EMPRENDEDOR_EXTERNO")
    _, hc = crear_usuario("COORDINADOR")
    sid_dnt, sid_ext = _debate_de(dnt["id"]), _debate_de(ext["id"])
    assert cliente.get(f"/api/historial/{sid_dnt}", headers=hc).status_code == 200
    assert cliente.get(f"/api/historial/{sid_ext}", headers=hc).status_code == 404


def test_ps03_sesion_de_exploracion_ajena(cliente, crear_usuario, llm_simulado):
    a, ha = crear_usuario()
    b, hb = crear_usuario()
    cuerpo = {"perfil": PERFIL_MINIMO, "idea_texto": "idea", "historial": [], "pregunta": "hola",
              "session_id": "exploracion-de-a-123"}
    assert cliente.post("/api/explorar/conversar", headers=ha, json=cuerpo).status_code == 200
    assert cliente.post("/api/explorar/conversar", headers=hb, json=cuerpo).status_code == 404
    assert cliente.get("/api/explorar/documentos?session_id=exploracion-de-a-123", headers=hb).status_code == 404


def test_ps03_encuesta_de_debate_ajeno(cliente, crear_usuario):
    a, ha = crear_usuario()
    _, hb = crear_usuario()
    sid = _debate_de(a["id"])
    enc = {"session_id": sid, "utilidad": 5, "calidad_argumentos": 4, "relevancia_contexto": 4,
           "intencion_reuso": 5, "confianza_recomendacion": 4}
    assert cliente.post("/api/encuesta", headers=hb, json=enc).status_code == 404
    assert cliente.post("/api/encuesta", headers=ha, json=enc).status_code == 200


# ── PS-04: fuerza bruta ───────────────────────────────────────────────────────

def _login(cliente, email, password):
    return cliente.post("/api/auth/login", data={"username": email, "password": password})


def test_ps04_bloqueo_de_cuenta_tras_5_fallos(cliente, crear_usuario):
    u, _ = crear_usuario()
    for _ in range(5):
        assert _login(cliente, u["email"], "ClaveIncorrecta9").status_code in (401, 429)
    from app.security.ratelimit import bloqueo_ip
    bloqueo_ip.reiniciar()  # se aísla el bloqueo de cuenta del bloqueo por IP
    r = _login(cliente, u["email"], PASSWORD)  # contraseña correcta, pero cuenta bloqueada
    assert r.status_code == 429
    assert "bloqueada" in r.json()["detail"]
    eventos = asyncio.run(db.leer_auditoria(50, "cuenta_bloqueada"))
    assert any(e["user_id"] == u["id"] for e in eventos)


def test_ps04_bloqueo_de_ip(cliente, crear_usuario):
    for i in range(5):
        _login(cliente, f"no-existe-{i}@pruebas.pe", "ClaveIncorrecta9")
    u, _ = crear_usuario()
    assert _login(cliente, u["email"], PASSWORD).status_code == 429
    assert any(e["evento"] == "ip_bloqueada" for e in asyncio.run(db.leer_auditoria(50)))


def test_ps04_mensaje_no_revela_si_el_correo_existe(cliente, crear_usuario):
    u, _ = crear_usuario()
    r1 = _login(cliente, u["email"], "ClaveIncorrecta9")
    r2 = _login(cliente, "nadie@pruebas.pe", "ClaveIncorrecta9")
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]


def test_ps04_login_correcto_reinicia_contador(cliente, crear_usuario):
    u, _ = crear_usuario()
    for _ in range(3):
        _login(cliente, u["email"], "ClaveIncorrecta9")
    assert _login(cliente, u["email"], PASSWORD).status_code == 200
    assert asyncio.run(db.usuario_por_id(u["id"]))["intentos_fallidos"] == 0


# ── PS-05: límites por minuto y cuotas diarias ────────────────────────────────

def test_ps05_limite_por_minuto_en_endpoints_llm(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario("EMPRENDEDOR_DNT")
    codigos = [cliente.post("/api/supuestos", headers=h, json=IDEA).status_code for _ in range(11)]
    assert codigos[:10] == [200] * 10
    assert codigos[10] == 429


def test_ps05_cuota_diaria_externo_3_debates(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario("EMPRENDEDOR_EXTERNO")
    codigos = [cliente.post("/api/debate", headers=h, json=IDEA).status_code for _ in range(4)]
    assert codigos == [200, 200, 200, 429]


def test_ps05_cuota_diaria_dnt_10_debates(cliente, crear_usuario, llm_simulado):
    from app.security.ratelimit import limitador
    _, h = crear_usuario("EMPRENDEDOR_DNT")
    codigos = []
    for _ in range(11):
        limitador.reiniciar()  # se aísla la cuota diaria del límite por minuto
        codigos.append(cliente.post("/api/debate", headers=h, json=IDEA).status_code)
    assert codigos == [200] * 10 + [429]


def test_ps05_cuota_personalizada_por_admin(cliente, crear_usuario, llm_simulado):
    _, ha = crear_usuario("ADMIN")
    u, hu = crear_usuario("EMPRENDEDOR_EXTERNO")
    assert cliente.patch(f"/api/admin/usuarios/{u['id']}", headers=ha, json={"cuota_diaria": 1}).status_code == 200
    assert cliente.post("/api/debate", headers=hu, json=IDEA).status_code == 200
    assert cliente.post("/api/debate", headers=hu, json=IDEA).status_code == 429


def test_ps05_limite_global_por_ip(cliente):
    codigos = [cliente.get("/api/privacidad/aviso").status_code for _ in range(config.RATE_IP_POR_MIN + 1)]
    assert codigos[-1] == 429 and "Retry-After" in cliente.get("/api/privacidad/aviso").headers


# ── PS-06: archivos ───────────────────────────────────────────────────────────

def _subir(cliente, h, nombre, datos, sid="docs-sesion-1"):
    return cliente.post(f"/api/explorar/documento?session_id={sid}", headers=h,
                        files={"file": (nombre, io.BytesIO(datos), "application/pdf")})


def test_ps06_mime_falso(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario()
    assert _subir(cliente, h, "informe.pdf", b"esto no es un pdf " * 20, "s-a").status_code == 400


def test_ps06_ejecutable_disfrazado_de_txt(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario()
    assert _subir(cliente, h, "notas.txt", b"MZ\x90\x00\x03\x00\x00\x00" * 200, "s-b").status_code == 400


def test_ps06_extension_no_permitida(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario()
    assert _subir(cliente, h, "macro.docm", b"PK\x03\x04" + b"0" * 500, "s-c").status_code == 400


def test_ps06_mas_de_10_mb(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario()
    assert _subir(cliente, h, "grande.txt", b"a" * (10 * 1024 * 1024 + 10), "s-d").status_code == 400


def test_ps06_pdf_de_mas_de_20_paginas(cliente, crear_usuario, llm_simulado):
    from pypdf import PdfWriter
    w = PdfWriter()
    for _ in range(21):
        w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    _, h = crear_usuario()
    r = _subir(cliente, h, "largo.pdf", buf.getvalue(), "s-e")
    assert r.status_code == 400 and "20" in r.json()["detail"]


def test_ps06_txt_valido(cliente, crear_usuario, llm_simulado):
    _, h = crear_usuario()
    texto = "Entrevista con clientes de la bodega. " * 20
    r = _subir(cliente, h, "../../etc/notas.txt", texto.encode(), "s-f")
    assert r.status_code == 200
    assert r.json()["nombre"] == "notas.txt"  # sin rutas


# ── PS-11: derechos ARCO ──────────────────────────────────────────────────────

def test_ps11_exportar_y_eliminar_cuenta(cliente, crear_usuario):
    u, h = crear_usuario()
    sid = _debate_de(u["id"])
    r = cliente.get("/api/cuenta/exportar", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    datos = r.json()
    assert datos["usuario"]["email"] == u["email"]
    assert [d["id"] for d in datos["debates"]] == [sid]
    assert "hashed_password" not in datos["usuario"]

    assert cliente.request("DELETE", "/api/cuenta", headers=h,
                           json={"confirmacion": "ELIMINAR", "password": "mala"}).status_code == 400
    r = cliente.request("DELETE", "/api/cuenta", headers=h, json={"confirmacion": "ELIMINAR", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["debates_eliminados"] == 1
    assert asyncio.run(db.usuario_por_id(u["id"])) is None
    assert asyncio.run(db.get_debate(sid)) is None
    assert asyncio.run(db.sesiones_de_usuario(u["id"])) == []
    assert cliente.get("/api/auth/me", headers=h).status_code == 401
    assert _login(cliente, u["email"], PASSWORD).status_code == 401


def test_ps11_rectificar_nombre(cliente, crear_usuario):
    _, h = crear_usuario()
    assert cliente.patch("/api/cuenta", headers=h, json={"nombre": "Nombre Corregido"}).status_code == 200
    assert cliente.get("/api/auth/me", headers=h).json()["nombre"] == "Nombre Corregido"
    assert cliente.patch("/api/cuenta", headers=h, json={"nombre": "<script>"}).status_code == 422


# ── Consentimiento (RF-SEG-09) ────────────────────────────────────────────────

def test_consentimiento_obligatorio_para_usar_el_llm(cliente, crear_usuario, llm_simulado):
    u, h = crear_usuario(consentimiento=False, proveedor="google")
    r = cliente.post("/api/supuestos", headers=h, json=IDEA)
    assert r.status_code == 428
    assert cliente.post("/api/privacidad/consentimiento", headers=h,
                        json={"version": "0.1-vieja", "acepta": True}).status_code == 409
    assert cliente.post("/api/privacidad/consentimiento", headers=h,
                        json={"version": config.VERSION_AVISO_PRIVACIDAD, "acepta": True}).status_code == 200
    assert cliente.post("/api/supuestos", headers=h, json=IDEA).status_code == 200
    fila = asyncio.run(db.usuario_por_id(u["id"]))
    assert fila["consentimiento_version"] == config.VERSION_AVISO_PRIVACIDAD and fila["consentimiento_fecha"]


def test_registro_exige_aceptar_aviso(cliente):
    base = {"email": "nuevo1@pruebas.pe", "password": "Emprende2026x", "nombre": "Nueva Persona"}
    assert cliente.post("/api/auth/register", json=base).status_code == 400
    r = cliente.post("/api/auth/register", json={**base, "acepta_privacidad": True})
    assert r.status_code == 200
    assert r.json()["rol"] == "EMPRENDEDOR_EXTERNO" and r.json()["consentimiento_vigente"]


# ── Política de contraseñas (RF-SEG-02) ───────────────────────────────────────

@pytest.mark.parametrize("password", ["Corta1", "sinmayuscula2026", "SINMINUSCULA2026", "SinNumeroAqui",
                                      "Con Espacio2026", "Password123", "Peru2026"])
def test_politica_de_contrasenas_rechaza(cliente, password):
    r = cliente.post("/api/auth/register", json={"email": "debil@pruebas.pe", "password": password,
                                                 "nombre": "Alguien", "acepta_privacidad": True})
    assert r.status_code == 400, password


def test_contrasena_guardada_con_bcrypt_costo_12(crear_usuario, cliente):
    cliente.post("/api/auth/register", json={"email": "hash@pruebas.pe", "password": "Emprende2026x",
                                             "nombre": "Hash Prueba", "acepta_privacidad": True})
    u = asyncio.run(db.usuario_por_email("hash@pruebas.pe"))
    assert u["hashed_password"].startswith("$2b$12$")


# ── Recuperación de contraseña (RF-SEG-08) ────────────────────────────────────

def test_recuperacion_enlace_de_un_solo_uso(cliente, crear_usuario, monkeypatch):
    import app.api.cuentas as cuentas
    enviados = []

    async def _falso(destino, asunto, html):
        enviados.append(html)
        return True

    monkeypatch.setattr(cuentas, "enviar_correo", _falso)
    u, _ = crear_usuario()
    r = cliente.post("/api/auth/recuperar", json={"email": u["email"]})
    r_no = cliente.post("/api/auth/recuperar", json={"email": "nadie-aqui@pruebas.pe"})
    assert r.status_code == r_no.status_code == 200 and r.json() == r_no.json()
    assert len(enviados) == 1
    token = enviados[0].split("token=")[1].split('"')[0]
    assert cliente.post("/api/auth/restablecer", json={"token": token, "password": "NuevaClave2026"}).status_code == 200
    assert cliente.post("/api/auth/restablecer", json={"token": token, "password": "OtraClave2026x"}).status_code == 400
    assert _login(cliente, u["email"], "NuevaClave2026").status_code == 200


def test_recuperacion_enlace_vencido(cliente, crear_usuario):
    import hashlib
    u, _ = crear_usuario()
    asyncio.run(db.guardar_reset(hashlib.sha256(b"token-viejo-de-prueba-123").hexdigest(), u["id"], minutos=-1))
    r = cliente.post("/api/auth/restablecer", json={"token": "token-viejo-de-prueba-123", "password": "NuevaClave2026"})
    assert r.status_code == 400


# ── Cabeceras, CORS y errores (RNF-SEG-05, RNF-SEG-06, RNF-SEG-10) ────────────

def test_cabeceras_de_seguridad(cliente):
    r = cliente.get("/api/health")
    for cab in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
                "Content-Security-Policy", "X-Request-ID"):
        assert cab in r.headers, cab
    assert r.headers["X-Frame-Options"] == "DENY"


def test_cors_rechaza_origen_no_autorizado(cliente):
    r = cliente.options("/api/auth/login", headers={"Origin": "https://atacante.vercel.app",
                                                    "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
    r = cliente.options("/api/auth/login", headers={"Origin": "http://localhost:3000",
                                                    "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_error_de_validacion_no_devuelve_el_dato(cliente, crear_usuario):
    _, h = crear_usuario()
    r = cliente.post("/api/supuestos", headers=h, json={"idea_texto": "x" * 5000})
    assert r.status_code == 422
    assert "xxxxx" not in r.text


def test_auditoria_registra_401_403(cliente, crear_usuario):
    cliente.get("/api/auth/me")
    _, h = crear_usuario("MENTOR")
    cliente.get("/api/admin/consumo", headers=h)
    eventos = {e["evento"] for e in asyncio.run(db.leer_auditoria(200))}
    assert {"acceso_sin_token", "acceso_denegado"} <= eventos


def test_retencion_anonimiza_y_purga(crear_usuario):
    u, _ = crear_usuario()
    sid = _debate_de(u["id"])
    viejo = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    asyncio.run(db.ejecutar("UPDATE debate_sessions SET created_at = ? WHERE id = ?", viejo, sid))
    asyncio.run(db.ejecutar(
        "INSERT INTO audit_log (id, ts, evento, resultado) VALUES (?,?,?,?)", "viejo-1",
        (datetime.now(timezone.utc) - timedelta(days=100)).isoformat(), "prueba", "ok"))
    res = asyncio.run(db.aplicar_retencion(365, 90))
    assert res["sesiones_anonimizadas"] >= 1 and res["logs_borrados"] >= 1
    d = asyncio.run(db.get_debate(sid))
    assert d["user_id"] is None and "anonimizada" in d["idea_texto"]
