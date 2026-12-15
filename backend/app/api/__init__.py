"""
API del sistema. Salvo /health y las rutas públicas de app.api.cuentas, todos
los endpoints exigen un token válido (RF-SEG-03), comprueban el permiso del rol
(RF-SEG-04) y, si llaman al LLM, el consentimiento vigente y los límites de uso.
"""
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional
import asyncio
import base64
import csv
import io
import json
import logging
import os
import uuid

from app.schemas import (
    IdeaInput, ContextoDetectado, ConversacionInput, PatronesInput, SintesisInput,
    EncuestaInput, ReplicaInput, ContextualizacionInput, MAX_IDEA, MAX_PREGUNTA,
)
from app.services import (
    detectar_contexto,
    generar_contextualizacion,
    generar_replica_agentes,
    buscar_contexto_web,
    generar_todos_los_perfiles,
    ejecutar_debate,
    generar_consenso,
    detectar_stakeholders,
    generar_perfiles_stakeholder,
    conversar_con_perfil,
    detectar_patrones,
    sintetizar_exploracion,
    detectar_supuestos,
    get_session_tokens,
    generar_audio_tts,
)
from app import db
from app.rag import indexar_documento, buscar_en_documentos, listar_documentos
from app.services.debate_graph import debate_graph
from app.security import config
from app.security.archivos import extraer_texto, leer_limitado, nombre_seguro
from app.security.deps import (
    auditar, consumir_cuota_debate, exigir_sesion_propia, puede_ver_debate,
    requiere, requiere_consentimiento, usuario_actual, usuario_llm,
)
from app.security.integridad import CAMPO_FIRMA, firmar_sintesis, verificar_sintesis
from app.security.llm_guard import delimitar, detectar_inyeccion, neutralizar
from app.security.ratelimit import limitador
from app.security.roles import Permiso, Rol, tiene_permiso
from app.api.cuentas import router as router_cuentas

router = APIRouter()
router.include_router(router_cuentas)

logger = logging.getLogger("api")

USUARIO_LLM = Depends(usuario_llm())


def _sse(evento: dict) -> str:
    return f"data: {json.dumps(evento, ensure_ascii=False)}\n\n"


async def _vigilar_inyeccion(request: Request, usuario: dict, *textos: Optional[str]):
    """Registra los intentos de prompt injection (no bloquea: el texto se neutraliza)."""
    hallazgos = [p for t in textos for p in detectar_inyeccion(t)]
    if hallazgos:
        await auditar(request, "posible_prompt_injection", "neutralizado",
                      user_id=usuario["id"], detalle=f"{len(hallazgos)} patrón(es)")


async def _insights_verificados(request: Request, usuario: dict, insights: Optional[dict]) -> Optional[dict]:
    """
    RF-11: la síntesis de la exploración pesa en el veredicto, así que solo se
    acepta la que firmó el servidor para este usuario (sin cambios en el navegador).
    """
    if not insights:
        return None
    if not verificar_sintesis(insights, usuario["id"]):
        await auditar(request, "sintesis_no_verificada", "400", user_id=usuario["id"])
        raise HTTPException(
            status_code=400,
            detail="La síntesis de la exploración no es válida o fue modificada. Vuelve a generarla desde la síntesis.",
        )
    return {k: v for k, v in insights.items() if k != CAMPO_FIRMA}


def _limpia_idea(idea: IdeaInput) -> IdeaInput:
    return idea.model_copy(update={
        "idea_texto": neutralizar(idea.idea_texto, MAX_IDEA),
        "contexto_extra": neutralizar(idea.contexto_extra) if idea.contexto_extra else idea.contexto_extra,
    })


@router.get("/health")
async def health():
    return {"status": "ok"}


# ══════════════════════════════════════════════════════════════════════════════
# Voz
# ══════════════════════════════════════════════════════════════════════════════

async def usuario_voz(request: Request, usuario: dict = Depends(requiere(Permiso.CREAR_SESION))) -> dict:
    """La voz se usa muchas veces por sesión: límite por minuto propio y sin cuota diaria."""
    requiere_consentimiento(usuario)
    ok, reintentar = limitador.permitir(f"voz:{usuario['id']}", 40, 60)
    if not ok:
        await auditar(request, "limite_excedido", "429", user_id=usuario["id"], detalle="voz")
        raise HTTPException(status_code=429, detail=f"Demasiadas solicitudes de voz. Espera {reintentar} s.",
                            headers={"Retry-After": str(reintentar)})
    return usuario


@router.post("/transcribir")
async def endpoint_transcribir(file: UploadFile = File(...), usuario: dict = Depends(usuario_voz)):
    """Transcribe audio usando Groq Whisper."""
    from groq import AsyncGroq
    audio_bytes = await leer_limitado(file, 10 * 1024 * 1024)
    if len(audio_bytes) < 200:
        return {"texto": ""}
    tipo = (file.content_type or "audio/webm").split(";")[0]
    if not tipo.startswith("audio/") and tipo != "video/webm":
        raise HTTPException(status_code=400, detail="El archivo no es audio.")

    groq_client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))
    try:
        response = await asyncio.wait_for(
            groq_client.audio.transcriptions.create(
                model="whisper-large-v3-turbo",
                file=(nombre_seguro(file.filename or "audio.webm"), audio_bytes, tipo),
                language="es",
                prompt="Transcripción exacta en español. El usuario habla directamente al micrófono sobre ideas de negocio.",
                temperature=0.0,
            ),
            timeout=45.0,
        )
        return {"texto": response.text}
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="La transcripción tardó demasiado.")
    except Exception as e:
        logger.error("Error de transcripción: %s", type(e).__name__)
        raise HTTPException(status_code=502, detail="No se pudo transcribir el audio. Intenta de nuevo.")


class TTSInput(BaseModel):
    texto: str = Field(default="", max_length=3000)
    genero: str = Field(default="masculino", max_length=20)


@router.post("/tts")
async def endpoint_tts(body: TTSInput, usuario: dict = Depends(usuario_voz)):
    """Convierte texto a PCM16 mono 16 kHz para Simli."""
    if not body.texto:
        return {"audio_base64": "", "sample_rate": 16000}
    voz = {"femenino": "shimmer", "masculino": "onyx"}.get(body.genero, "alloy")
    pcm, wav = await generar_audio_tts(body.texto, voz)
    return {
        "audio_base64": base64.b64encode(pcm).decode(),
        "wav_base64": base64.b64encode(wav).decode(),
        "sample_rate": 16000,
        "format": "pcm16",
    }


class SimliSesionInput(BaseModel):
    faceId: str = Field(pattern=r"^[0-9a-fA-F-]{8,64}$")
    maxSessionLength: int = Field(default=600, ge=30, le=1800)
    maxIdleTime: int = Field(default=120, ge=10, le=600)


@router.post("/simli/sesion")
async def simli_sesion(body: SimliSesionInput, usuario: dict = Depends(usuario_voz)):
    """
    H11: la clave de Simli ya no viaja al navegador. El back-end pide a Simli
    un token de sesión temporal y los servidores ICE; solo eso llega al cliente.
    """
    import httpx
    clave = os.getenv("SIMLI_API_KEY", "")
    if not clave:
        raise HTTPException(status_code=503, detail="Avatares no configurados.")
    cabeceras = {"Content-Type": "application/json", "x-simli-api-key": clave}
    try:
        async with httpx.AsyncClient(timeout=10) as cliente:
            r = await cliente.post(
                "https://api.simli.ai/compose/token",
                headers=cabeceras,
                json={"faceId": body.faceId, "handleSilence": True,
                      "maxSessionLength": body.maxSessionLength, "maxIdleTime": body.maxIdleTime},
            )
            if r.status_code >= 300:
                raise ValueError(f"Simli token {r.status_code}")
            token = r.json().get("session_token")
            if not token:
                raise ValueError("Simli sin token")
            ice = [{"urls": ["stun:stun.l.google.com:19302"]}]
            try:
                ri = await cliente.get("https://api.simli.ai/compose/ice", headers=cabeceras)
                if ri.status_code < 300 and ri.json():
                    ice = ri.json()
            except Exception:
                pass
        return {"session_token": token, "ice_servers": ice}
    except Exception as e:
        logger.error("No se pudo crear sesión Simli: %s", type(e).__name__)
        raise HTTPException(status_code=502, detail="No se pudo iniciar el avatar.")


# ══════════════════════════════════════════════════════════════════════════════
# Pipeline del debate
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/analizar-contexto", response_model=ContextoDetectado)
async def analizar_contexto(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodo 1: detecta el contexto de la idea."""
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    return await detectar_contexto(_limpia_idea(idea).idea_texto)


@router.post("/buscar-contexto-web")
async def buscar_web(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodo 2: enriquece el contexto con búsqueda web real."""
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    contexto = await detectar_contexto(_limpia_idea(idea).idea_texto)
    datos_web = await buscar_contexto_web(contexto)
    return {"contexto": contexto, "datos_web": datos_web}


@router.post("/generar-perfiles")
async def generar_perfiles(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodos 1+2+3: detecta contexto, busca web y genera perfiles."""
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    contexto = await detectar_contexto(_limpia_idea(idea).idea_texto)
    datos_web = await buscar_contexto_web(contexto)
    perfiles = await generar_todos_los_perfiles(contexto, datos_web)
    return {"contexto": contexto, "datos_web": datos_web, "perfiles": perfiles,
            "total_agentes": len(perfiles)}


@router.post("/debate")
async def debate_completo(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodos 1+2+3+4: pipeline hasta el debate adversarial (sin streaming)."""
    insights = await _insights_verificados(request, usuario, idea.insights_exploracion)
    await consumir_cuota_debate(request, usuario)
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    idea = _limpia_idea(idea).model_copy(update={"insights_exploracion": insights})
    contexto = await detectar_contexto(idea.idea_texto)
    datos_web = await buscar_contexto_web(contexto)
    perfiles = await generar_todos_los_perfiles(contexto, datos_web)
    argumentos = await ejecutar_debate(perfiles, idea.idea_texto, contexto, idea.insights_exploracion)
    return {"contexto": contexto, "perfiles": perfiles, "debate": argumentos,
            "total_agentes": len(argumentos)}


@router.post("/evaluar")
async def evaluar_idea(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Pipeline COMPLETO sin streaming — Nodos 1 a 5."""
    insights = await _insights_verificados(request, usuario, idea.insights_exploracion)
    await consumir_cuota_debate(request, usuario)
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    idea = _limpia_idea(idea).model_copy(update={"insights_exploracion": insights})
    contexto = await detectar_contexto(idea.idea_texto)
    datos_web = await buscar_contexto_web(contexto)
    perfiles = await generar_todos_los_perfiles(contexto, datos_web)
    argumentos = await ejecutar_debate(perfiles, idea.idea_texto, contexto, idea.insights_exploracion)
    consenso = await generar_consenso(argumentos, idea.idea_texto, contexto)
    return {"idea": idea.idea_texto, "contexto": contexto, "debate": argumentos,
            "arbol_argumentos": consenso, "total_agentes": len(argumentos)}


@router.post("/evaluar-stream")
async def evaluar_stream(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """
    Pipeline completo con streaming SSE usando LangGraph StateGraph:
      detectar_contexto → buscar_web → generar_perfiles
        → debate_agente_0 … debate_agente_N → generar_consenso
    """
    insights = await _insights_verificados(request, usuario, idea.insights_exploracion)
    await consumir_cuota_debate(request, usuario)
    await _vigilar_inyeccion(request, usuario, idea.idea_texto, idea.contexto_extra)
    idea_original = idea.idea_texto
    idea = _limpia_idea(idea).model_copy(update={"insights_exploracion": insights})
    session_id = str(uuid.uuid4())
    await db.registrar_sesion(session_id, usuario["id"], "debate")
    user_id = usuario["id"]

    async def generar():
        yield _sse({"tipo": "session_id", "session_id": session_id})
        state_input = {
            "idea_texto": idea.idea_texto,
            "pais": idea.pais,
            "ciudad": idea.ciudad,
            "session_id": session_id,
            "insights_exploracion": idea.insights_exploracion,
            "argumentos": [],
        }
        argumentos_acumulados = []
        contexto_final = None
        try:
            async for chunk in debate_graph.astream(state_input):
                for _node_name, node_output in chunk.items():
                    fase = node_output.get("fase_actual", "")
                    if fase == "contexto":
                        contexto_final = node_output["contexto"]
                        yield _sse({"tipo": "contexto", "data": contexto_final})
                    elif fase == "datos_web":
                        yield _sse({"tipo": "datos_web", "data": node_output["datos_web"]})
                    elif fase == "perfiles_listos":
                        yield _sse({"tipo": "perfiles_listos", "total": len(node_output.get("perfiles") or [])})
                    elif fase.startswith("argumento_") and not fase.endswith("_skip"):
                        for arg in node_output.get("argumentos") or []:
                            argumentos_acumulados.append(arg)
                            yield _sse({"tipo": "argumento", "data": arg})
                    elif fase == "consenso":
                        consenso = node_output["consenso"]
                        yield _sse({"tipo": "consenso", "data": consenso})
                        try:
                            tokens = get_session_tokens(session_id)
                            await db.save_debate(
                                session_id=session_id,
                                idea_texto=idea_original,
                                contexto=contexto_final or {},
                                argumentos=argumentos_acumulados,
                                arbol=consenso,
                                tokens_in=tokens["tokens_in"],
                                tokens_out=tokens["tokens_out"],
                                user_id=user_id,
                            )
                        except Exception as e:
                            logger.error("No se pudo guardar el debate: %s", type(e).__name__)
        except Exception as e:
            logger.error("Fallo en el grafo del debate: %s", type(e).__name__, exc_info=e)
            yield _sse({"tipo": "error", "mensaje": "El debate se interrumpió por un error interno. Intenta de nuevo."})
        yield _sse({"tipo": "fin"})

    return StreamingResponse(generar(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ══════════════════════════════════════════════════════════════════════════════
# Supuestos riesgosos — Testing Business Ideas
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/supuestos")
async def endpoint_detectar_supuestos(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Extrae los supuestos riesgosos implícitos en la idea (deseabilidad, factibilidad, viabilidad, adaptabilidad)."""
    await _vigilar_inyeccion(request, usuario, idea.idea_texto)
    return await detectar_supuestos(_limpia_idea(idea).idea_texto)


# ══════════════════════════════════════════════════════════════════════════════
# Fase de exploración
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/idea/contextualizar")
async def endpoint_contextualizar_idea(body: ContextualizacionInput, request: Request,
                                       usuario: dict = USUARIO_LLM):
    """Ciudad detectada y hasta 3 preguntas para delimitar la idea."""
    await _vigilar_inyeccion(request, usuario, body.idea_texto)
    return await generar_contextualizacion(neutralizar(body.idea_texto, MAX_IDEA), pais=body.pais)


@router.post("/explorar/stakeholders")
async def endpoint_detectar_stakeholders(idea: IdeaInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodo 0 — stakeholders derivados del mapeo SIPOC."""
    await _vigilar_inyeccion(request, usuario, idea.idea_texto, idea.contexto_extra)
    idea = _limpia_idea(idea)
    return await detectar_stakeholders(
        idea.idea_texto, pais_sugerido=idea.pais, ciudad=idea.ciudad, contexto_extra=idea.contexto_extra,
    )


class StakeholderEntrada(BaseModel):
    id: str = Field(max_length=100)
    nombre: str = Field(max_length=200)
    descripcion: str = Field(default="", max_length=1000)
    tipo: str = Field(default="", max_length=60)
    relevancia: str = Field(default="", max_length=60)
    preguntas_clave: list[str] = Field(default_factory=list, max_length=10)

    model_config = {"extra": "allow"}


class PerfilesStakeholderInput(BaseModel):
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    stakeholder: StakeholderEntrada
    sector: str = Field(max_length=200)
    pais: str = Field(max_length=60)
    cantidad: int = Field(default=4, ge=1, le=5)
    ciudad: Optional[str] = Field(default=None, max_length=80)


async def _perfiles_de_stakeholder(body: PerfilesStakeholderInput):
    from app.schemas import Stakeholder
    stakeholder = Stakeholder(**body.stakeholder.model_dump())

    class _Ctx:
        sector = body.sector
        pais = body.pais
        region = body.ciudad
        usuarios_objetivo = stakeholder.nombre
        modelo_negocio = ""

    datos_web = await buscar_contexto_web(_Ctx())
    perfiles = await generar_perfiles_stakeholder(
        stakeholder=stakeholder,
        idea_texto=neutralizar(body.idea_texto, MAX_IDEA),
        sector=body.sector,
        pais=body.pais,
        datos_web=datos_web,
        cantidad=body.cantidad,
        ciudad=body.ciudad,
    )
    return stakeholder, datos_web, perfiles


@router.post("/explorar/perfiles-stakeholder")
async def endpoint_perfiles_stakeholder(body: PerfilesStakeholderInput, request: Request,
                                        usuario: dict = USUARIO_LLM):
    """Nodo 1 — perfiles Innogyzer distintos para un stakeholder."""
    await _vigilar_inyeccion(request, usuario, body.idea_texto)
    stakeholder, _datos_web, perfiles = await _perfiles_de_stakeholder(body)
    return {"stakeholder": stakeholder, "perfiles": perfiles, "total": len(perfiles)}


@router.post("/explorar/pipeline-stakeholder")
async def endpoint_pipeline_stakeholder(body: PerfilesStakeholderInput, request: Request,
                                        usuario: dict = USUARIO_LLM):
    """Detección → perfiles, listos para conversar."""
    await _vigilar_inyeccion(request, usuario, body.idea_texto)
    stakeholder, datos_web, perfiles = await _perfiles_de_stakeholder(body)
    return {"stakeholder": stakeholder, "datos_web": datos_web, "perfiles": perfiles,
            "total_perfiles": len(perfiles), "preguntas_sugeridas": stakeholder.preguntas_clave}


@router.post("/explorar/conversar")
async def endpoint_conversar(conv: ConversacionInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodo 2 — conversación con un perfil sintético (con memoria y RAG del propio usuario)."""
    session_id = conv.session_id
    await exigir_sesion_propia(request, session_id, usuario, "exploracion")
    # RF-08: memoria vectorial propia de cada perfil dentro de la exploración, para
    # que un perfil no "recuerde" lo que se habló con otro. Se registra a nombre del
    # usuario, así el borrado de la cuenta (ARCO) también elimina esos vectores.
    memoria_id = session_id
    if session_id and conv.perfil_clave:
        memoria_id = f"{session_id}::{conv.perfil_clave}"[:100]
        await exigir_sesion_propia(request, memoria_id, usuario, "memoria")
    await _vigilar_inyeccion(request, usuario, conv.pregunta)

    pregunta = neutralizar(conv.pregunta, MAX_PREGUNTA)
    if session_id:
        fragmentos = await buscar_en_documentos(session_id, pregunta, n=3)
        if fragmentos:
            contexto_rag = "\n".join(f'[Doc: {f["nombre"]}] {f["texto"]}' for f in fragmentos)
            pregunta = f"{pregunta}\n\n{delimitar(contexto_rag, 'documentos subidos por el emprendedor')}"

    return await conversar_con_perfil(
        perfil=conv.perfil.model_dump(),
        idea_texto=neutralizar(conv.idea_texto, MAX_IDEA),
        historial=[m.model_dump() for m in conv.historial],
        pregunta=pregunta,
        supuestos_activos=conv.supuestos_activos,
        session_id=memoria_id,
    )


@router.post("/explorar/documento")
async def subir_documento(
    session_id: str,
    request: Request,
    file: UploadFile = File(...),
    usuario: dict = Depends(usuario_llm(Permiso.SUBIR_DOCUMENTOS)),
):
    """Sube un PDF o TXT (validado) y lo indexa para RAG en la sesión del usuario."""
    await exigir_sesion_propia(request, session_id, usuario, "exploracion")
    datos = await leer_limitado(file)
    nombre = nombre_seguro(file.filename)
    texto = extraer_texto(nombre, datos)
    if not texto.strip():
        raise HTTPException(status_code=400, detail="El documento está vacío o no se pudo extraer texto.")
    await _vigilar_inyeccion(request, usuario, texto[:20000])
    chunks = await indexar_documento(session_id, nombre, texto)
    if not chunks:
        # Sin almacén vectorial o sin embeddings: no se informa éxito si nada quedó indexado
        raise HTTPException(status_code=503, detail="No se pudo indexar el documento en este momento. Intenta de nuevo más tarde.")
    await auditar(request, "documento_subido", "ok", user_id=usuario["id"],
                  detalle=f"{len(datos)} bytes, {chunks} fragmentos")
    return {"ok": True, "chunks_indexados": chunks, "nombre": nombre}


@router.get("/explorar/documentos")
async def listar_docs(session_id: str, request: Request,
                      usuario: dict = Depends(requiere(Permiso.SUBIR_DOCUMENTOS))):
    """Lista los documentos indexados en una sesión propia."""
    await exigir_sesion_propia(request, session_id, usuario, "exploracion")
    return {"documentos": await listar_documentos(session_id)}


@router.post("/explorar/patrones")
async def endpoint_detectar_patrones(body: PatronesInput, request: Request, usuario: dict = USUARIO_LLM):
    """Nodo 3 — patrones comunes por stakeholder."""
    return await detectar_patrones(
        stakeholder_id=body.stakeholder_id,
        stakeholder_nombre=body.stakeholder_nombre,
        idea_texto=neutralizar(body.idea_texto, MAX_IDEA),
        insights_por_perfil=body.insights_por_perfil,
    )


@router.post("/sintetizar-exploracion")
async def endpoint_sintetizar_exploracion(body: SintesisInput, request: Request, usuario: dict = USUARIO_LLM):
    """Informe de síntesis (JTBD, patrones, validación del problema y siguiente paso)."""
    await _vigilar_inyeccion(request, usuario, body.idea_texto)
    body = body.model_copy(update={"idea_texto": neutralizar(body.idea_texto, MAX_IDEA)})
    sintesis = await sintetizar_exploracion(body)
    datos = sintesis.model_dump() if hasattr(sintesis, "model_dump") else dict(sintesis)
    # RF-11: firma para que el debate use la confianza calculada aquí, no una editada
    datos[CAMPO_FIRMA] = firmar_sintesis(datos, usuario["id"])
    return datos


# ══════════════════════════════════════════════════════════════════════════════
# Historial — aislado por usuario (RF-SEG-05)
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/historial")
async def endpoint_historial(request: Request, limit: int = 50, alcance: str = "propias",
                             usuario: dict = Depends(usuario_actual)):
    """
    alcance=propias (por defecto) | compartidas (mentor) | dnt (coordinador) | todas (admin/auditor)
    """
    limit = max(1, min(limit, 200))
    rol = usuario["rol"]
    if alcance == "propias" and tiene_permiso(rol, Permiso.VER_PROPIAS):
        debates = await db.get_debates_usuario(usuario["id"], limit)
    elif alcance == "compartidas" and tiene_permiso(rol, Permiso.VER_COMPARTIDAS):
        debates = await db.get_debates_compartidos(usuario["id"], limit)
    elif alcance == "dnt" and tiene_permiso(rol, Permiso.VER_DNT):
        debates = await db.get_debates_por_roles([Rol.EMPRENDEDOR_DNT.value], limit)
    elif alcance == "todas" and tiene_permiso(rol, Permiso.VER_TODAS):
        debates = await db.get_debates_todos(limit)
        await auditar(request, "historial_global", "ok", user_id=usuario["id"])
    elif alcance == "propias" and tiene_permiso(rol, Permiso.VER_COMPARTIDAS):
        debates = await db.get_debates_compartidos(usuario["id"], limit)
    else:
        await auditar(request, "acceso_denegado", "403", user_id=usuario["id"], detalle=f"historial alcance={alcance}")
        raise HTTPException(status_code=403, detail="Tu rol no puede ver ese historial.")
    return {"debates": debates, "total": len(debates), "alcance": alcance}


async def _debate_visible(session_id: str, request: Request, usuario: dict) -> dict:
    debate = await db.get_debate(session_id)
    if not debate or not await puede_ver_debate(usuario, debate):
        if debate:
            await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"], recurso=f"debate:{session_id}")
        raise HTTPException(status_code=404, detail="Debate no encontrado.")
    return debate


@router.get("/historial/{session_id}")
async def endpoint_debate_detalle(session_id: str, request: Request, usuario: dict = Depends(usuario_actual)):
    """Debate completo (argumentos, árbol y tokens) si el usuario puede verlo."""
    debate = await _debate_visible(session_id, request, usuario)
    if debate.get("user_id") != usuario["id"]:
        await auditar(request, "lectura_debate_ajeno", "ok", user_id=usuario["id"], recurso=f"debate:{session_id}")
    return debate


async def _debate_propio(session_id: str, request: Request, usuario: dict) -> dict:
    debate = await db.get_debate(session_id)
    es_admin = usuario["rol"] == Rol.ADMIN.value
    if not debate or (debate.get("user_id") != usuario["id"] and not es_admin):
        if debate:
            await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"], recurso=f"debate:{session_id}")
        raise HTTPException(status_code=404, detail="Debate no encontrado.")
    return debate


@router.delete("/historial/{session_id}")
async def endpoint_eliminar_debate(session_id: str, request: Request,
                                   usuario: dict = Depends(requiere(Permiso.GESTIONAR_PROPIAS))):
    await _debate_propio(session_id, request, usuario)
    from app.vector_store import borrar_vectores_de_sesiones
    await borrar_vectores_de_sesiones([session_id])
    await db.eliminar_debate(session_id)
    await auditar(request, "debate_eliminado", "ok", user_id=usuario["id"], recurso=f"debate:{session_id}")
    return {"ok": True}


@router.get("/historial/{session_id}/exportar")
async def endpoint_exportar_debate(session_id: str, request: Request, formato: str = "json",
                                   usuario: dict = Depends(requiere(Permiso.GESTIONAR_PROPIAS))):
    debate = await _debate_propio(session_id, request, usuario)
    await auditar(request, "debate_exportado", "ok", user_id=usuario["id"], recurso=f"debate:{session_id}")
    if formato == "csv":
        salida = io.StringIO()
        w = csv.writer(salida)
        w.writerow(["agente", "rol", "postura", "argumento"])
        for a in debate.get("argumentos_json") or []:
            w.writerow([_csv_seguro(a.get("agente_nombre", "")), _csv_seguro(a.get("agente_rol", "")),
                        _csv_seguro(a.get("posicion", "")), _csv_seguro(a.get("argumento", ""))])
        return Response(content=salida.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="debate-{session_id[:8]}.csv"'})
    return Response(content=json.dumps(debate, ensure_ascii=False, indent=2, default=str),
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="debate-{session_id[:8]}.json"'})


def _csv_seguro(valor) -> str:
    """Evita inyección de fórmulas al abrir el CSV en Excel."""
    v = str(valor or "")
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


class CompartirInput(BaseModel):
    email_mentor: str = Field(max_length=254)


@router.post("/historial/{session_id}/compartir")
async def endpoint_compartir(session_id: str, data: CompartirInput, request: Request,
                             usuario: dict = Depends(requiere(Permiso.GESTIONAR_PROPIAS))):
    """El dueño comparte un debate con una cuenta MENTOR (la única forma en que un mentor lo ve)."""
    await _debate_propio(session_id, request, usuario)
    mentor = await db.usuario_por_email(data.email_mentor.strip().lower())
    if not mentor or mentor["rol"] != Rol.MENTOR.value:
        raise HTTPException(status_code=404, detail="No existe un mentor con ese correo.")
    await db.compartir_debate(session_id, mentor["id"])
    await auditar(request, "debate_compartido", "ok", user_id=usuario["id"],
                  recurso=f"debate:{session_id}", detalle=f"mentor={mentor['id']}")
    return {"ok": True}


# ══════════════════════════════════════════════════════════════════════════════
# Encuesta de satisfacción post-debate
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/encuesta")
async def endpoint_encuesta(body: EncuestaInput, request: Request,
                            usuario: dict = Depends(requiere(Permiso.CREAR_SESION))):
    """Guarda la encuesta (5 dimensiones Likert 1-5) de un debate propio."""
    if await db.dueno_sesion(body.session_id) != usuario["id"]:
        await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"], recurso="encuesta")
        raise HTTPException(status_code=404, detail="Debate no encontrado.")
    enc_id = await db.save_encuesta(
        session_id=body.session_id,
        utilidad=body.utilidad,
        calidad_argumentos=body.calidad_argumentos,
        relevancia_contexto=body.relevancia_contexto,
        intencion_reuso=body.intencion_reuso,
        confianza_recomendacion=body.confianza_recomendacion,
        comentario=body.comentario or "",
        user_id=usuario["id"],
    )
    return {"ok": True, "encuesta_id": enc_id}


@router.get("/admin/tokens/{session_id}")
async def endpoint_tokens(session_id: str, usuario: dict = Depends(requiere(Permiso.PANEL_CONSUMO))):
    """Consumo de tokens de una sesión de debate."""
    tokens = get_session_tokens(session_id)
    costo = db.costo_estimado_usd(tokens["tokens_in"], tokens["tokens_out"])
    return {**tokens, "costo_estimado_usd": round(costo, 6)}


# ══════════════════════════════════════════════════════════════════════════════
# Debate interactivo — réplica del usuario
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/debate/replica")
async def endpoint_replica(body: ReplicaInput, request: Request, usuario: dict = USUARIO_LLM):
    """SSE: cada agente responde a la réplica del emprendedor."""
    if body.session_id and await db.dueno_sesion(body.session_id) not in (None, usuario["id"]):
        await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"], recurso="replica")
        raise HTTPException(status_code=404, detail="Sesión no encontrada.")
    await _vigilar_inyeccion(request, usuario, body.replica_usuario)
    replica = neutralizar(body.replica_usuario, MAX_PREGUNTA)
    idea_texto = neutralizar(body.idea_texto, MAX_IDEA)

    async def generar():
        try:
            ctx = ContextoDetectado(**body.contexto)
            for perfil in body.perfiles:
                try:
                    resultados = await generar_replica_agentes(
                        perfiles=[perfil],
                        idea_texto=idea_texto,
                        contexto=ctx,
                        replica_usuario=replica,
                        argumentos_previos=body.argumentos_previos,
                        session_id=body.session_id,
                    )
                    if resultados:
                        yield _sse({"tipo": "replica_agente", "data": resultados[0]})
                except Exception as e:
                    logger.error("Réplica de agente falló: %s", type(e).__name__)
                    yield _sse({"tipo": "replica_agente", "data": {
                        "agente_rol": perfil.get("rol", "Agente") if isinstance(perfil, dict) else "Agente",
                        "argumento": "[Este agente no pudo responder; intenta otra réplica.]",
                        "posicion": "neutral",
                        "agente_peso": perfil.get("peso", 0.2) if isinstance(perfil, dict) else 0.2,
                    }})
        except Exception as e:
            logger.error("Réplica falló: %s", type(e).__name__)
            yield _sse({"tipo": "error", "mensaje": "No se pudo procesar la réplica."})
        yield _sse({"tipo": "fin_replica"})

    return StreamingResponse(generar(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ConsensoFinalInput(BaseModel):
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    contexto: dict
    argumentos: list = Field(default_factory=list, max_length=60)
    rondas: list = Field(default_factory=list, max_length=20)
    session_id: Optional[str] = Field(default=None, max_length=100)
    insights_exploracion: Optional[dict] = None


@router.post("/debate/consenso-final")
async def endpoint_consenso_final(body: ConsensoFinalInput, request: Request, usuario: dict = USUARIO_LLM):
    """Consenso final con los argumentos iniciales y todas las rondas de réplica."""
    dueno = await db.dueno_sesion(body.session_id) if body.session_id else None
    if body.session_id and dueno not in (None, usuario["id"]):
        await auditar(request, "idor_bloqueado", "404", user_id=usuario["id"], recurso="consenso-final")
        raise HTTPException(status_code=404, detail="Sesión no encontrada.")
    insights = await _insights_verificados(request, usuario, body.insights_exploracion)
    ctx = ContextoDetectado(**body.contexto)
    todos_argumentos = list(body.argumentos)
    for ronda in body.rondas:
        if isinstance(ronda, dict):
            todos_argumentos.extend(ronda.get("respuestas", []))
    consenso = await generar_consenso(
        todos_argumentos, neutralizar(body.idea_texto, MAX_IDEA), ctx, body.session_id,
        insights_exploracion=insights,
    )
    # RF-17: el historial guarda el consenso final (con las réplicas), no solo el inicial
    if body.session_id and dueno == usuario["id"] and isinstance(consenso, dict) and consenso:
        try:
            await db.actualizar_consenso(body.session_id, consenso)
        except Exception as e:
            logger.error("No se pudo guardar el consenso final: %s", type(e).__name__)
    return consenso
