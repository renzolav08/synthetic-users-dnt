"""
Persistencia relacional del sistema.

RNF-SEG-02: en producción todo se guarda en PostgreSQL gestionado (Render), el
mismo motor que ya usa pgvector, y no en un archivo SQLite sobre el disco
efímero del servicio web. SQLite queda solo como respaldo para desarrollo local
y pruebas automatizadas (cuando DATABASE_URL está vacío).

Las consultas se escriben con marcadores "?" y se traducen a "$1, $2…" cuando
el motor es PostgreSQL. Todas son parametrizadas: nunca se concatena entrada
del usuario en el SQL.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite

DB_PATH = os.getenv("DB_PATH", "debates.db")


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def ahora_iso() -> str:
    return ahora().isoformat()


# RF-17: precio de DeepSeek (deepseek-v4-flash) en US$ por millón de tokens (Tabla 21 del informe).
# Se puede ajustar sin tocar el código si el proveedor cambia la tarifa.
PRECIO_ENTRADA_USD_MILLON = float(os.getenv("PRECIO_ENTRADA_USD_MILLON", "0.14"))
PRECIO_SALIDA_USD_MILLON = float(os.getenv("PRECIO_SALIDA_USD_MILLON", "0.28"))


def costo_estimado_usd(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * PRECIO_ENTRADA_USD_MILLON + tokens_out * PRECIO_SALIDA_USD_MILLON) / 1_000_000


def nuevo_id() -> str:
    return str(uuid.uuid4())


# ── Motor ─────────────────────────────────────────────────────────────────────

async def _pg_pool():
    from app.vector_store import _get_pool
    return await _get_pool()


def _usar_postgres() -> bool:
    # Solo una URL postgres:// o postgresql:// activa PostgreSQL; cualquier otro
    # valor (vacío, "ninguna") deja la base local, útil para desarrollo y pruebas.
    return os.getenv("DATABASE_URL", "").strip().startswith(("postgres://", "postgresql://"))


def _a_postgres(sql: str) -> str:
    n = 0

    def rep(_m):
        nonlocal n
        n += 1
        return f"${n}"

    return re.sub(r"\?", rep, sql)


async def ejecutar(sql: str, *args) -> None:
    if _usar_postgres():
        pool = await _pg_pool()
        if pool is not None:
            async with pool.acquire() as conn:
                await conn.execute(_a_postgres(sql), *args)
            return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(sql, args)
        await db.commit()


async def ejecutar_contando(sql: str, *args) -> int:
    """Ejecuta un UPDATE/DELETE y devuelve las filas afectadas."""
    if _usar_postgres():
        pool = await _pg_pool()
        if pool is not None:
            async with pool.acquire() as conn:
                res = await conn.execute(_a_postgres(sql), *args)
            try:
                return int(res.split()[-1])
            except (ValueError, IndexError):
                return 0
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(sql, args)
        await db.commit()
        return cur.rowcount


async def uno(sql: str, *args) -> dict | None:
    if _usar_postgres():
        pool = await _pg_pool()
        if pool is not None:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(_a_postgres(sql), *args)
            return dict(row) if row else None
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(sql, args) as cur:
            row = await cur.fetchone()
    return dict(row) if row else None


async def varios(sql: str, *args) -> list[dict]:
    if _usar_postgres():
        pool = await _pg_pool()
        if pool is not None:
            async with pool.acquire() as conn:
                rows = await conn.fetch(_a_postgres(sql), *args)
            return [dict(r) for r in rows]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(sql, args) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


# ── Esquema ───────────────────────────────────────────────────────────────────

_TABLAS = [
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        nombre TEXT NOT NULL,
        hashed_password TEXT,
        proveedor TEXT NOT NULL DEFAULT 'password',
        rol TEXT NOT NULL DEFAULT 'EMPRENDEDOR_EXTERNO',
        activo INTEGER NOT NULL DEFAULT 1,
        intentos_fallidos INTEGER NOT NULL DEFAULT 0,
        primer_fallo TEXT,
        bloqueado_hasta TEXT,
        consentimiento_version TEXT,
        consentimiento_fecha TEXT,
        cuota_diaria INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS revoked_tokens (
        jti TEXT PRIMARY KEY,
        expira TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS password_resets (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        expira TEXT NOT NULL,
        usado INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS debate_sessions (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        idea_texto TEXT NOT NULL,
        contexto_json TEXT,
        veredicto TEXT,
        confianza REAL,
        resumen_ejecutivo TEXT,
        argumentos_json TEXT,
        arbol_json TEXT,
        tokens_in INTEGER DEFAULT 0,
        tokens_out INTEGER DEFAULT 0,
        costo_usd REAL DEFAULT 0,
        anonimizada INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sesiones_usuario (
        session_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        tipo TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS session_shares (
        session_id TEXT NOT NULL,
        mentor_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (session_id, mentor_id)
    )""",
    """CREATE TABLE IF NOT EXISTS survey_responses (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        user_id TEXT,
        utilidad INTEGER,
        calidad_argumentos INTEGER,
        relevancia_contexto INTEGER,
        intencion_reuso INTEGER,
        confianza_recomendacion INTEGER,
        comentario TEXT,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS uso_diario (
        user_id TEXT NOT NULL,
        dia TEXT NOT NULL,
        debates INTEGER NOT NULL DEFAULT 0,
        llamadas_llm INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, dia)
    )""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY,
        ts TEXT NOT NULL,
        user_id TEXT,
        ip TEXT,
        evento TEXT NOT NULL,
        recurso TEXT,
        resultado TEXT NOT NULL,
        detalle TEXT,
        request_id TEXT
    )""",
]

_INDICES = [
    "CREATE INDEX IF NOT EXISTS ix_debates_user ON debate_sessions(user_id)",
    "CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log(ts)",
    "CREATE INDEX IF NOT EXISTS ix_sesiones_user ON sesiones_usuario(user_id)",
]

# Columnas agregadas en la v2.0 a tablas que podían existir desde la v1.0
_COLUMNAS_V2 = [
    ("debate_sessions", "user_id", "TEXT"),
    ("debate_sessions", "anonimizada", "INTEGER NOT NULL DEFAULT 0"),
    ("survey_responses", "user_id", "TEXT"),
]


async def init_db():
    for ddl in _TABLAS:
        await ejecutar(ddl)
    for tabla, col, tipo in _COLUMNAS_V2:
        try:
            await ejecutar(f"ALTER TABLE {tabla} ADD COLUMN {col} {tipo}")
        except Exception:
            pass  # ya existe
    for idx in _INDICES:
        await ejecutar(idx)
    # La v1.0 tenía una tabla users con el email como clave primaria y sin rol:
    # si se detecta, se migra (las cuentas pasan a EMPRENDEDOR_EXTERNO).
    await _migrar_users_v1()


async def _migrar_users_v1():
    try:
        fila = await uno("SELECT id FROM users LIMIT 1")
        _ = fila
    except Exception:
        # tabla antigua sin columna id
        try:
            antiguos = await varios("SELECT email, nombre, hashed_password, created_at FROM users")
            await ejecutar("ALTER TABLE users RENAME TO users_v1")
            await ejecutar(_TABLAS[0])
            for u in antiguos:
                await ejecutar(
                    "INSERT INTO users (id, email, nombre, hashed_password, created_at) VALUES (?,?,?,?,?)",
                    nuevo_id(), u["email"], u["nombre"], u["hashed_password"], u["created_at"],
                )
            await ejecutar("DROP TABLE users_v1")
        except Exception:
            pass


# ── Usuarios ──────────────────────────────────────────────────────────────────

_CAMPOS_USUARIO = (
    "id, email, nombre, hashed_password, proveedor, rol, activo, intentos_fallidos, "
    "primer_fallo, bloqueado_hasta, consentimiento_version, consentimiento_fecha, "
    "cuota_diaria, created_at"
)


async def crear_usuario(
    email: str, nombre: str, hashed_password: str | None, rol: str,
    proveedor: str = "password", consentimiento_version: str | None = None,
) -> dict:
    uid = nuevo_id()
    fecha = ahora_iso()
    await ejecutar(
        "INSERT INTO users (id, email, nombre, hashed_password, proveedor, rol, "
        "consentimiento_version, consentimiento_fecha, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        uid, email, nombre, hashed_password, proveedor, rol,
        consentimiento_version, fecha if consentimiento_version else None, fecha,
    )
    return await usuario_por_id(uid)


async def usuario_por_email(email: str) -> dict | None:
    return await uno(f"SELECT {_CAMPOS_USUARIO} FROM users WHERE email = ?", email)


async def usuario_por_id(uid: str) -> dict | None:
    return await uno(f"SELECT {_CAMPOS_USUARIO} FROM users WHERE id = ?", uid)


async def listar_usuarios() -> list[dict]:
    return await varios(
        "SELECT id, email, nombre, proveedor, rol, activo, cuota_diaria, "
        "consentimiento_version, bloqueado_hasta, created_at FROM users ORDER BY created_at DESC"
    )


async def actualizar_usuario(uid: str, **campos):
    if not campos:
        return
    permitidos = {
        "nombre", "hashed_password", "rol", "activo", "intentos_fallidos", "primer_fallo",
        "bloqueado_hasta", "consentimiento_version", "consentimiento_fecha", "cuota_diaria",
    }
    sets, vals = [], []
    for k, v in campos.items():
        if k not in permitidos:
            raise ValueError(f"Campo no permitido: {k}")
        sets.append(f"{k} = ?")
        vals.append(v)
    sets.append("updated_at = ?")
    vals.append(ahora_iso())
    vals.append(uid)
    await ejecutar(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", *vals)


# ── Tokens revocados (logout) ─────────────────────────────────────────────────

async def revocar_token(jti: str, expira: datetime):
    await ejecutar(
        "INSERT INTO revoked_tokens (jti, expira) VALUES (?, ?) ON CONFLICT (jti) DO NOTHING",
        jti, expira.isoformat(),
    )


async def token_revocado(jti: str) -> bool:
    return (await uno("SELECT jti FROM revoked_tokens WHERE jti = ?", jti)) is not None


# ── Recuperación de contraseña ────────────────────────────────────────────────

async def guardar_reset(token_hash: str, user_id: str, minutos: int = 30):
    expira = (ahora() + timedelta(minutes=minutos)).isoformat()
    await ejecutar(
        "INSERT INTO password_resets (token_hash, user_id, expira, created_at) VALUES (?,?,?,?)",
        token_hash, user_id, expira, ahora_iso(),
    )


async def consumir_reset(token_hash: str) -> str | None:
    """Devuelve el user_id si el enlace existe, no venció y no se usó; lo marca usado."""
    fila = await uno(
        "SELECT user_id, expira, usado FROM password_resets WHERE token_hash = ?", token_hash
    )
    if not fila or fila["usado"]:
        return None
    if datetime.fromisoformat(fila["expira"]) < ahora():
        return None
    afectadas = await ejecutar_contando(
        "UPDATE password_resets SET usado = 1 WHERE token_hash = ? AND usado = 0", token_hash
    )
    return fila["user_id"] if afectadas else None


# ── Propiedad de sesiones (exploración, RAG, memoria) ─────────────────────────

async def registrar_sesion(session_id: str, user_id: str, tipo: str) -> bool:
    """
    Asocia un session_id a su dueño la primera vez que se usa.
    Devuelve False si el id ya pertenece a otro usuario (intento de IDOR).
    """
    fila = await uno("SELECT user_id FROM sesiones_usuario WHERE session_id = ?", session_id)
    if fila:
        return fila["user_id"] == user_id
    try:
        await ejecutar(
            "INSERT INTO sesiones_usuario (session_id, user_id, tipo, created_at) VALUES (?,?,?,?)",
            session_id, user_id, tipo, ahora_iso(),
        )
        return True
    except Exception:
        fila = await uno("SELECT user_id FROM sesiones_usuario WHERE session_id = ?", session_id)
        return bool(fila and fila["user_id"] == user_id)


async def dueno_sesion(session_id: str) -> str | None:
    fila = await uno("SELECT user_id FROM sesiones_usuario WHERE session_id = ?", session_id)
    return fila["user_id"] if fila else None


async def sesiones_de_usuario(user_id: str) -> list[str]:
    filas = await varios("SELECT session_id FROM sesiones_usuario WHERE user_id = ?", user_id)
    return [f["session_id"] for f in filas]


# ── Debates ───────────────────────────────────────────────────────────────────

async def save_debate(
    session_id: str,
    idea_texto: str,
    contexto: dict,
    argumentos: list,
    arbol: dict,
    tokens_in: int = 0,
    tokens_out: int = 0,
    user_id: str | None = None,
):
    costo = costo_estimado_usd(tokens_in, tokens_out)
    await ejecutar(
        """INSERT INTO debate_sessions
           (id, user_id, idea_texto, contexto_json, veredicto, confianza, resumen_ejecutivo,
            argumentos_json, arbol_json, tokens_in, tokens_out, costo_usd, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT (id) DO UPDATE SET
             contexto_json = excluded.contexto_json, veredicto = excluded.veredicto,
             confianza = excluded.confianza, resumen_ejecutivo = excluded.resumen_ejecutivo,
             argumentos_json = excluded.argumentos_json, arbol_json = excluded.arbol_json,
             tokens_in = excluded.tokens_in, tokens_out = excluded.tokens_out,
             costo_usd = excluded.costo_usd""",
        session_id,
        user_id,
        idea_texto,
        json.dumps(contexto, ensure_ascii=False),
        arbol.get("recomendacion"),
        arbol.get("nivel_confianza"),
        arbol.get("resumen_ejecutivo"),
        json.dumps(argumentos, ensure_ascii=False),
        json.dumps(arbol, ensure_ascii=False),
        tokens_in,
        tokens_out,
        round(costo, 6),
        ahora_iso(),
    )


async def actualizar_consenso(session_id: str, arbol: dict):
    """Reemplaza el consenso inicial por el consenso final (tras las réplicas)."""
    await ejecutar(
        "UPDATE debate_sessions SET veredicto = ?, confianza = ?, resumen_ejecutivo = ?, arbol_json = ? "
        "WHERE id = ? AND anonimizada = 0",
        arbol.get("recomendacion"),
        arbol.get("nivel_confianza"),
        arbol.get("resumen_ejecutivo"),
        json.dumps(arbol, ensure_ascii=False),
        session_id,
    )


_CAMPOS_LISTA = "id, user_id, idea_texto, veredicto, confianza, resumen_ejecutivo, created_at"


async def get_debates_usuario(user_id: str, limit: int = 50) -> list[dict]:
    return await varios(
        f"SELECT {_CAMPOS_LISTA} FROM debate_sessions WHERE user_id = ? "
        "ORDER BY created_at DESC LIMIT ?",
        user_id, limit,
    )


async def get_debates_compartidos(mentor_id: str, limit: int = 50) -> list[dict]:
    return await varios(
        f"SELECT d.id, d.user_id, d.idea_texto, d.veredicto, d.confianza, d.resumen_ejecutivo, "
        "d.created_at FROM debate_sessions d JOIN session_shares s ON s.session_id = d.id "
        "WHERE s.mentor_id = ? ORDER BY d.created_at DESC LIMIT ?",
        mentor_id, limit,
    )


async def get_debates_por_roles(roles: list[str], limit: int = 50) -> list[dict]:
    marcas = ",".join("?" for _ in roles)
    return await varios(
        f"SELECT d.id, d.user_id, d.idea_texto, d.veredicto, d.confianza, d.resumen_ejecutivo, "
        f"d.created_at FROM debate_sessions d JOIN users u ON u.id = d.user_id "
        f"WHERE u.rol IN ({marcas}) ORDER BY d.created_at DESC LIMIT ?",
        *roles, limit,
    )


async def get_debates_todos(limit: int = 50) -> list[dict]:
    return await varios(
        f"SELECT {_CAMPOS_LISTA} FROM debate_sessions ORDER BY created_at DESC LIMIT ?", limit
    )


async def get_debate(session_id: str) -> dict | None:
    d = await uno("SELECT * FROM debate_sessions WHERE id = ?", session_id)
    if not d:
        return None
    for field in ("contexto_json", "argumentos_json", "arbol_json"):
        if d.get(field):
            try:
                d[field] = json.loads(d[field])
            except (TypeError, ValueError):
                pass
    return d


async def eliminar_debate(session_id: str):
    await ejecutar("DELETE FROM survey_responses WHERE session_id = ?", session_id)
    await ejecutar("DELETE FROM session_shares WHERE session_id = ?", session_id)
    await ejecutar("DELETE FROM debate_sessions WHERE id = ?", session_id)


async def compartir_debate(session_id: str, mentor_id: str):
    await ejecutar(
        "INSERT INTO session_shares (session_id, mentor_id, created_at) VALUES (?,?,?) "
        "ON CONFLICT (session_id, mentor_id) DO NOTHING",
        session_id, mentor_id, ahora_iso(),
    )


async def esta_compartido(session_id: str, mentor_id: str) -> bool:
    return (await uno(
        "SELECT session_id FROM session_shares WHERE session_id = ? AND mentor_id = ?",
        session_id, mentor_id,
    )) is not None


# ── Encuestas ─────────────────────────────────────────────────────────────────

async def save_encuesta(
    session_id: str,
    utilidad: int,
    calidad_argumentos: int,
    relevancia_contexto: int,
    intencion_reuso: int,
    confianza_recomendacion: int,
    comentario: str = "",
    user_id: str | None = None,
) -> str:
    enc_id = nuevo_id()
    await ejecutar(
        """INSERT INTO survey_responses
           (id, session_id, user_id, utilidad, calidad_argumentos, relevancia_contexto,
            intencion_reuso, confianza_recomendacion, comentario, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        enc_id, session_id, user_id, utilidad, calidad_argumentos, relevancia_contexto,
        intencion_reuso, confianza_recomendacion, comentario, ahora_iso(),
    )
    return enc_id


# ── Cuotas y consumo ──────────────────────────────────────────────────────────

def _hoy() -> str:
    return ahora().date().isoformat()


async def uso_de_hoy(user_id: str) -> dict:
    fila = await uno(
        "SELECT debates, llamadas_llm FROM uso_diario WHERE user_id = ? AND dia = ?",
        user_id, _hoy(),
    )
    return fila or {"debates": 0, "llamadas_llm": 0}


async def sumar_uso(user_id: str, debates: int = 0, llamadas_llm: int = 0):
    await ejecutar(
        "INSERT INTO uso_diario (user_id, dia, debates, llamadas_llm) VALUES (?,?,?,?) "
        "ON CONFLICT (user_id, dia) DO UPDATE SET "
        "debates = uso_diario.debates + excluded.debates, "
        "llamadas_llm = uso_diario.llamadas_llm + excluded.llamadas_llm",
        user_id, _hoy(), debates, llamadas_llm,
    )


async def consumo_por_usuario() -> list[dict]:
    return await varios(
        "SELECT u.id, u.email, u.rol, "
        "COUNT(d.id) AS debates, COALESCE(SUM(d.tokens_in),0) AS tokens_in, "
        "COALESCE(SUM(d.tokens_out),0) AS tokens_out, COALESCE(SUM(d.costo_usd),0) AS costo_usd "
        "FROM users u LEFT JOIN debate_sessions d ON d.user_id = u.id "
        "GROUP BY u.id, u.email, u.rol ORDER BY costo_usd DESC"
    )


async def consumo_por_sesion(limit: int = 100) -> list[dict]:
    return await varios(
        "SELECT id, user_id, veredicto, tokens_in, tokens_out, costo_usd, created_at "
        "FROM debate_sessions ORDER BY created_at DESC LIMIT ?", limit,
    )


async def reporte_agregado(roles: list[str]) -> dict:
    marcas = ",".join("?" for _ in roles)
    filas = await varios(
        f"SELECT d.veredicto, COUNT(*) AS total, AVG(d.confianza) AS confianza_media "
        f"FROM debate_sessions d JOIN users u ON u.id = d.user_id "
        f"WHERE u.rol IN ({marcas}) GROUP BY d.veredicto",
        *roles,
    )
    encuestas = await uno(
        f"SELECT COUNT(*) AS respuestas, AVG(s.utilidad) AS utilidad, "
        f"AVG(s.calidad_argumentos) AS calidad, AVG(s.relevancia_contexto) AS relevancia, "
        f"AVG(s.intencion_reuso) AS reuso, AVG(s.confianza_recomendacion) AS confianza "
        f"FROM survey_responses s JOIN users u ON u.id = s.user_id WHERE u.rol IN ({marcas})",
        *roles,
    )
    usuarios = await uno(f"SELECT COUNT(*) AS total FROM users WHERE rol IN ({marcas})", *roles)
    return {
        "equipos": (usuarios or {}).get("total", 0),
        "veredictos": filas,
        "encuestas": encuestas or {},
    }


# ── Auditoría ─────────────────────────────────────────────────────────────────

async def registrar_auditoria(
    evento: str, resultado: str, user_id: str | None = None, ip: str | None = None,
    recurso: str | None = None, detalle: str | None = None, request_id: str | None = None,
):
    await ejecutar(
        "INSERT INTO audit_log (id, ts, user_id, ip, evento, recurso, resultado, detalle, request_id) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        nuevo_id(), ahora_iso(), user_id, ip, evento, recurso, resultado, detalle, request_id,
    )


async def leer_auditoria(limit: int = 200, evento: str | None = None) -> list[dict]:
    if evento:
        return await varios(
            "SELECT * FROM audit_log WHERE evento = ? ORDER BY ts DESC LIMIT ?", evento, limit
        )
    return await varios("SELECT * FROM audit_log ORDER BY ts DESC LIMIT ?", limit)


# ── Derechos ARCO ─────────────────────────────────────────────────────────────

async def exportar_datos_usuario(user_id: str) -> dict:
    usuario = await uno(
        "SELECT id, email, nombre, proveedor, rol, consentimiento_version, consentimiento_fecha, "
        "created_at FROM users WHERE id = ?", user_id,
    )
    debates = await varios(
        "SELECT * FROM debate_sessions WHERE user_id = ? ORDER BY created_at", user_id
    )
    for d in debates:
        for field in ("contexto_json", "argumentos_json", "arbol_json"):
            if d.get(field):
                try:
                    d[field] = json.loads(d[field])
                except (TypeError, ValueError):
                    pass
    encuestas = await varios("SELECT * FROM survey_responses WHERE user_id = ?", user_id)
    sesiones = await varios(
        "SELECT session_id, tipo, created_at FROM sesiones_usuario WHERE user_id = ?", user_id
    )
    return {
        "usuario": usuario,
        "debates": debates,
        "encuestas": encuestas,
        "sesiones_exploracion": sesiones,
    }


async def eliminar_datos_usuario(user_id: str):
    """Borra todo lo del titular. Los vectores se borran aparte (vector_store)."""
    ids = [d["id"] for d in await varios("SELECT id FROM debate_sessions WHERE user_id = ?", user_id)]
    for sid in ids:
        await eliminar_debate(sid)
    await ejecutar("DELETE FROM survey_responses WHERE user_id = ?", user_id)
    await ejecutar("DELETE FROM session_shares WHERE mentor_id = ?", user_id)
    await ejecutar("DELETE FROM sesiones_usuario WHERE user_id = ?", user_id)
    await ejecutar("DELETE FROM uso_diario WHERE user_id = ?", user_id)
    await ejecutar("DELETE FROM password_resets WHERE user_id = ?", user_id)
    await ejecutar("DELETE FROM users WHERE id = ?", user_id)


# ── Retención (RNF-SEG-09) ────────────────────────────────────────────────────

async def aplicar_retencion(dias_sesiones: int, dias_logs: int) -> dict:
    limite_ses = (ahora() - timedelta(days=dias_sesiones)).isoformat()
    limite_log = (ahora() - timedelta(days=dias_logs)).isoformat()
    anonimizadas = await ejecutar_contando(
        "UPDATE debate_sessions SET user_id = NULL, idea_texto = '[anonimizada por retención]', "
        "argumentos_json = NULL, contexto_json = NULL, anonimizada = 1 "
        "WHERE created_at < ? AND anonimizada = 0",
        limite_ses,
    )
    logs = await ejecutar_contando("DELETE FROM audit_log WHERE ts < ?", limite_log)
    tokens = await ejecutar_contando("DELETE FROM revoked_tokens WHERE expira < ?", ahora_iso())
    resets = await ejecutar_contando(
        "DELETE FROM password_resets WHERE expira < ?", ahora_iso()
    )
    return {"sesiones_anonimizadas": anonimizadas, "logs_borrados": logs,
            "tokens_purgados": tokens, "resets_purgados": resets}


# ── Respaldo lógico (RNF-SEG-08) ──────────────────────────────────────────────

TABLAS_RESPALDO = [
    "users", "debate_sessions", "sesiones_usuario", "session_shares",
    "survey_responses", "uso_diario", "audit_log",
]


async def volcar_tablas() -> dict[str, list[dict]]:
    return {t: await varios(f"SELECT * FROM {t}") for t in TABLAS_RESPALDO}


async def restaurar_tablas(datos: dict[str, list[dict]]) -> dict[str, int]:
    conteo = {}
    for tabla in TABLAS_RESPALDO:
        filas = datos.get(tabla, [])
        n = 0
        for fila in filas:
            cols = list(fila.keys())
            marcas = ",".join("?" for _ in cols)
            try:
                await ejecutar(
                    f"INSERT INTO {tabla} ({','.join(cols)}) VALUES ({marcas}) ON CONFLICT DO NOTHING",
                    *[fila[c] for c in cols],
                )
                n += 1
            except Exception:
                pass
        conteo[tabla] = n
    return conteo
