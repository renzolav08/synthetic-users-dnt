"""
Pruebas de los requisitos completados después de la versión 2.0:
RF-08 (memoria por perfil), RF-11 (síntesis firmada), RF-17 (consenso final
y costo con tarifa de DeepSeek) y RF-19 (encuesta del debate propio).
"""
import asyncio
import uuid

import pytest

from app import db
from app.security.integridad import firmar_sintesis, verificar_sintesis
from tests.conftest import CONTEXTO, PERFIL_MINIMO

SINTESIS = {
    "resumen_problema": "Las bodegas no controlan su inventario",
    "jobs_principales": [{"stakeholder": "Bodegueros", "job_funcional": "reponer", "job_emocional": "calma",
                          "job_social": "confiable"}],
    "fricciones_criticas": ["tiempo"],
    "temores_recurrentes": [],
    "patrones_por_stakeholder": [],
    "oportunidades_detectadas": [],
    "validacion_problema": "parcial",
    "nivel_confianza": 0.52,
    "recomendacion_siguiente_paso": "entrevistar",
    "total_perfiles_entrevistados": 4,
    "total_stakeholders": 2,
    "supuestos_evaluados": [{"supuesto_id": "s1", "enunciado": "x", "tipo": "deseabilidad",
                             "veredicto": "validado", "evidencia": [], "nivel_confianza": 1.0}],
}


def _cuerpo_consenso(insights, session_id=None):
    return {"idea_texto": "Bodegas con inventario inteligente", "contexto": CONTEXTO,
            "argumentos": [], "rondas": [], "session_id": session_id, "insights_exploracion": insights}


@pytest.fixture
def sintesis_firmada(cliente, crear_usuario, llm_simulado, monkeypatch):
    """Usuario con una síntesis generada y firmada por el servidor."""
    import app.api as api

    async def _sintetizar(*a, **k):
        return dict(SINTESIS)

    monkeypatch.setattr(api, "sintetizar_exploracion", _sintetizar)
    usuario, cab = crear_usuario()
    r = cliente.post("/api/sintetizar-exploracion", headers=cab,
                     json={"idea_texto": "Bodegas con inventario inteligente", "conversaciones": []})
    assert r.status_code == 200
    return usuario, cab, r.json()


# ── RF-11: síntesis firmada ───────────────────────────────────────────────────

def test_rf11_la_sintesis_sale_firmada(sintesis_firmada):
    usuario, _, sintesis = sintesis_firmada
    assert sintesis["firma"]
    assert verificar_sintesis(sintesis, usuario["id"])


def test_rf11_sintesis_intacta_se_acepta(cliente, sintesis_firmada):
    _, cab, sintesis = sintesis_firmada
    r = cliente.post("/api/debate/consenso-final", headers=cab, json=_cuerpo_consenso(sintesis))
    assert r.status_code == 200


def test_rf11_confianza_editada_se_rechaza(cliente, sintesis_firmada):
    _, cab, sintesis = sintesis_firmada
    alterada = {**sintesis, "nivel_confianza": 1}
    r = cliente.post("/api/debate/consenso-final", headers=cab, json=_cuerpo_consenso(alterada))
    assert r.status_code == 400


def test_rf11_sintesis_sin_firma_se_rechaza(cliente, sintesis_firmada):
    _, cab, sintesis = sintesis_firmada
    sin_firma = {k: v for k, v in sintesis.items() if k != "firma"}
    r = cliente.post("/api/debate/consenso-final", headers=cab, json=_cuerpo_consenso(sin_firma))
    assert r.status_code == 400


def test_rf11_sintesis_de_otro_usuario_se_rechaza(cliente, crear_usuario, sintesis_firmada):
    _, _, sintesis = sintesis_firmada
    _, cab_otro = crear_usuario()
    r = cliente.post("/api/debate/consenso-final", headers=cab_otro, json=_cuerpo_consenso(sintesis))
    assert r.status_code == 400


def test_rf11_debate_rechaza_sintesis_editada_antes_de_gastar_cuota(cliente, sintesis_firmada):
    usuario, cab, sintesis = sintesis_firmada
    alterada = {**sintesis, "nivel_confianza": 0.95}
    r = cliente.post("/api/evaluar-stream", headers=cab,
                     json={"idea_texto": "Bodegas con inventario inteligente", "insights_exploracion": alterada})
    assert r.status_code == 400
    assert asyncio.run(db.uso_de_hoy(usuario["id"]))["debates"] == 0


def test_rf11_firma_tolera_la_serializacion_del_navegador():
    # El navegador serializa 1.0 como 1: la firma debe seguir siendo válida.
    uid = "usuario-x"
    original = {"nivel_confianza": 1.0, "lista": [{"v": 0.0}], "texto": "ñandú"}
    firmada = {**original, "firma": firmar_sintesis(original, uid)}
    como_navegador = {"nivel_confianza": 1, "lista": [{"v": 0}], "texto": "ñandú", "firma": firmada["firma"]}
    assert verificar_sintesis(como_navegador, uid)


# ── RF-08: memoria por perfil ─────────────────────────────────────────────────

def test_rf08_memoria_por_perfil_registrada_al_usuario(cliente, crear_usuario, llm_simulado):
    usuario, cab = crear_usuario()
    sid = f"expl-{uuid.uuid4().hex}"
    r = cliente.post("/api/explorar/conversar", headers=cab, json={
        "perfil": PERFIL_MINIMO, "idea_texto": "idea", "historial": [], "pregunta": "¿Qué te preocupa?",
        "session_id": sid, "perfil_clave": "estudiantes::0",
    })
    assert r.status_code == 200
    assert asyncio.run(db.dueno_sesion(f"{sid}::estudiantes::0")) == usuario["id"]
    # El borrado ARCO alcanza esa memoria porque figura entre las sesiones del usuario
    assert f"{sid}::estudiantes::0" in asyncio.run(db.sesiones_de_usuario(usuario["id"]))


def test_rf08_memoria_de_otro_usuario_bloqueada(cliente, crear_usuario, llm_simulado):
    _, cab = crear_usuario()
    _, cab_otro = crear_usuario()
    sid = f"expl-{uuid.uuid4().hex}"
    cuerpo = {"perfil": PERFIL_MINIMO, "idea_texto": "idea", "historial": [], "pregunta": "hola",
              "session_id": sid, "perfil_clave": "estudiantes::0"}
    assert cliente.post("/api/explorar/conversar", headers=cab, json=cuerpo).status_code == 200
    assert cliente.post("/api/explorar/conversar", headers=cab_otro, json=cuerpo).status_code == 404


def test_rf08_perfil_clave_invalida(cliente, crear_usuario, llm_simulado):
    _, cab = crear_usuario()
    r = cliente.post("/api/explorar/conversar", headers=cab, json={
        "perfil": PERFIL_MINIMO, "idea_texto": "idea", "historial": [], "pregunta": "hola",
        "session_id": "s-1", "perfil_clave": "../../otra sesion",
    })
    assert r.status_code == 422


# ── RF-17: consenso final guardado y costo ────────────────────────────────────

def _debate_propio(usuario):
    sid = str(uuid.uuid4())
    asyncio.run(db.registrar_sesion(sid, usuario["id"], "debate"))
    asyncio.run(db.save_debate(sid, "idea", CONTEXTO, [], {"recomendacion": "no_viable", "nivel_confianza": 0.3,
                                                            "resumen_ejecutivo": "inicial"}, user_id=usuario["id"]))
    return sid


def test_rf17_consenso_final_reemplaza_al_inicial(cliente, crear_usuario, llm_simulado, monkeypatch):
    import app.api as api

    async def _consenso(*a, **k):
        return {"recomendacion": "condicionalmente_viable", "nivel_confianza": 0.55, "resumen_ejecutivo": "final"}

    monkeypatch.setattr(api, "generar_consenso", _consenso)
    usuario, cab = crear_usuario()
    sid = _debate_propio(usuario)
    r = cliente.post("/api/debate/consenso-final", headers=cab, json=_cuerpo_consenso(None, sid))
    assert r.status_code == 200
    debate = asyncio.run(db.get_debate(sid))
    assert debate["veredicto"] == "condicionalmente_viable"
    assert debate["resumen_ejecutivo"] == "final"


def test_rf17_costo_con_tarifa_de_deepseek():
    # 1 M de tokens de entrada (US$ 0.14) + 1 M de salida (US$ 0.28)
    assert db.costo_estimado_usd(1_000_000, 1_000_000) == pytest.approx(0.42)


# ── RF-19: encuesta del debate propio ────────────────────────────────────────

def test_rf19_encuesta_del_debate_propio(cliente, crear_usuario):
    usuario, cab = crear_usuario()
    sid = _debate_propio(usuario)
    r = cliente.post("/api/encuesta", headers=cab, json={
        "session_id": sid, "utilidad": 5, "calidad_argumentos": 4, "relevancia_contexto": 4,
        "intencion_reuso": 5, "confianza_recomendacion": 3, "comentario": "útil",
    })
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_rf19_encuesta_fuera_de_escala(cliente, crear_usuario):
    usuario, cab = crear_usuario()
    sid = _debate_propio(usuario)
    r = cliente.post("/api/encuesta", headers=cab, json={
        "session_id": sid, "utilidad": 6, "calidad_argumentos": 4, "relevancia_contexto": 4,
        "intencion_reuso": 5, "confianza_recomendacion": 3,
    })
    assert r.status_code == 422


# ── RF-20: subida de documentos ───────────────────────────────────────────────

@pytest.mark.parametrize("chunks,esperado", [(0, 503), (3, 200)])
def test_rf20_documento_solo_informa_exito_si_se_indexo(cliente, crear_usuario, monkeypatch, chunks, esperado):
    import app.api as api

    async def _indexar(*a, **k):
        return chunks

    monkeypatch.setattr(api, "indexar_documento", _indexar)
    _, cab = crear_usuario()
    sid = f"expl-{uuid.uuid4()}"
    r = cliente.post(f"/api/explorar/documento?session_id={sid}", headers=cab,
                     files={"file": ("notas.txt", "Las bodegas reponen stock cada semana.".encode(), "text/plain")})
    assert r.status_code == esperado, r.text
