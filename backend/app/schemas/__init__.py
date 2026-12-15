from pydantic import BaseModel, Field, field_validator
from typing import Optional, Any


class EncuestaInput(BaseModel):
    session_id: str = Field(max_length=100)
    utilidad: int = Field(ge=1, le=5)
    calidad_argumentos: int = Field(ge=1, le=5)
    relevancia_contexto: int = Field(ge=1, le=5)
    intencion_reuso: int = Field(ge=1, le=5)
    confianza_recomendacion: int = Field(ge=1, le=5)
    comentario: Optional[str] = Field(default="", max_length=2000)

# ── Entrada del sistema ───────────────────────────────────────────────────────
# Límites de tamaño en toda entrada que llega al LLM: contienen el costo por
# petición y la superficie de prompt injection (RF-SEG-12, RNF-SEG-15).
MAX_IDEA = 4000
MAX_PREGUNTA = 2000

class IdeaInput(BaseModel):
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    team_id: Optional[str] = Field(default=None, max_length=100)
    insights_exploracion: Optional[dict] = None
    supuestos_evaluados: Optional[list] = Field(default=None, max_length=40)
    pais: Optional[str] = Field(default=None, max_length=60)  # país explícito del emprendedor
    ciudad: Optional[str] = Field(default=None, max_length=80)  # ciudad/distrito explícito del emprendedor
    contexto_extra: Optional[str] = Field(default=None, max_length=MAX_PREGUNTA)  # respuestas a preguntas de contextualización


# ── Contextualización inicial de la idea (ciudad + preguntas de delimitación) ──
class ContextualizacionInput(BaseModel):
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    pais: Optional[str] = Field(default=None, max_length=60)

class PreguntaContexto(BaseModel):
    id: str
    pregunta: str
    placeholder: str  # ejemplo del tipo de respuesta esperada

class ContextualizacionDetectada(BaseModel):
    ciudad_detectada: Optional[str] = None  # si la idea ya menciona una ciudad/distrito claro
    preguntas: list[PreguntaContexto]        # 0-3 preguntas cortas para delimitar la idea


class ReplicaInput(BaseModel):
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    replica_usuario: str = Field(min_length=1, max_length=MAX_PREGUNTA)
    perfiles: list = Field(max_length=12)
    contexto: dict
    argumentos_previos: list = Field(max_length=60)
    session_id: Optional[str] = Field(default=None, max_length=100)

# ── Contexto detectado por el Nodo 1 ─────────────────────────────────────────
class AgenteConfig(BaseModel):
    rol: str
    tipo: str        # "esencial" o "dinamico"
    peso: float
    categoria: str   # "M" o "E"

class ContextoDetectado(BaseModel):
    sector: str
    pais: str
    region: Optional[str] = None
    idioma: str
    usuarios_objetivo: str
    modelo_negocio: str
    riesgos_detectados: list[str]
    agentes: list[AgenteConfig]

    @field_validator('agentes')
    @classmethod
    def max_cinco_agentes(cls, v: list) -> list:
        # Hard cap: el debate nunca puede tener más de 5 agentes
        return v[:5]


# ── SUPUESTOS RIESGOSOS (Testing Business Ideas) ─────────────────────────────

class Supuesto(BaseModel):
    id: str                          # slug único, ej: "adopcion_digital"
    enunciado: str                   # "Creo que los bodegueros prefieren hacer pedidos digitales"
    tipo: str                        # "deseabilidad" | "factibilidad" | "viabilidad" | "adaptabilidad"
    nivel_riesgo: str                # "alto" | "medio" | "bajo"
    por_que_es_riesgoso: str = ""    # explicación de por qué podría estar equivocado
    que_confirmaria: str = ""        # qué evidencia concreta lo validaría
    stakeholders_relevantes: list[str] = []  # qué stakeholders pueden testearlo

class SupuestosDetectados(BaseModel):
    idea_texto: str
    supuestos: list[Supuesto]
    razonamiento: str

class SupuestoEvaluado(BaseModel):
    supuesto_id: str
    enunciado: str
    tipo: str
    veredicto: str                   # "validado" | "parcial" | "refutado" | "sin_datos"
    evidencia: list[str]             # citas textuales de las entrevistas
    nivel_confianza: float


# ── FASE DE EXPLORACIÓN ───────────────────────────────────────────────────────

# Nodo 0 — Stakeholders
class Stakeholder(BaseModel):
    id: str                     # slug único, ej: "padres_familia"
    nombre: str                 # nombre legible, ej: "Padres de familia"
    descripcion: str            # por qué importa este stakeholder
    relevancia: str             # "alta" | "media" | "baja"
    tipo: str                   # "usuario_final" | "decisor" | "influenciador" | "aliado" | "regulador"
    preguntas_clave: list[str] = []  # qué debería preguntarle el emprendedor

class ComponenteSIPOC(BaseModel):
    categoria: str      # "supplier" | "input" | "process" | "output" | "customer"
    elemento: str        # nombre concreto del proveedor, insumo, paso, entregable o cliente
    es_stakeholder: bool  # true si este elemento del mapeo es alguien con quien conversar

class StakeholdersDetectados(BaseModel):
    idea_texto: str
    sector: str
    pais: str
    ciudad: Optional[str] = None  # ciudad/distrito confirmado — todos los perfiles deben usarla
    sipoc: list[ComponenteSIPOC] = []  # mapeo SIPOC del que se derivaron los stakeholders
    stakeholders: list[Stakeholder]
    razonamiento: str           # por qué se eligieron estos stakeholders

# Nodo 1 — Perfiles por stakeholder
class PerfilSintetico(BaseModel):
    stakeholder_id: str
    stakeholder_nombre: str
    nombre: str
    edad: int
    ubicacion: str
    ocupacion: str
    autopercepcion: str
    creencias_centrales: list[str]
    miedo_oculto: str
    job_funcional: str
    job_emocional: str
    job_social: str
    fricciones: list[str]
    temores: list[str]
    resultado_deseado: str
    forma_de_hablar: dict
    variante_descripcion: str   # qué lo hace distinto de otros perfiles del mismo stakeholder

# Nodo 2 — Conversación
class MensajeConversacion(BaseModel):
    rol: str = Field(max_length=20)        # "emprendedor" | "perfil"
    contenido: str = Field(max_length=6000)

class ConversacionInput(BaseModel):
    perfil: PerfilSintetico
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    historial: list[MensajeConversacion] = Field(max_length=80)
    pregunta: str = Field(min_length=1, max_length=MAX_PREGUNTA)
    supuestos_activos: Optional[list] = Field(default=None, max_length=40)
    session_id: Optional[str] = Field(default=None, max_length=100)  # para memoria vectorial y RAG
    perfil_clave: Optional[str] = Field(default=None, max_length=60, pattern=r"^[\w:.\-]+$")  # memoria propia del perfil

class RespuestaConversacion(BaseModel):
    respuesta: str
    insights_jtbd: Optional[dict] = None   # se extrae cada N turnos

# Nodo 3 — Patrones
class PatronesInput(BaseModel):
    stakeholder_id: str = Field(max_length=100)
    stakeholder_nombre: str = Field(max_length=200)
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    insights_por_perfil: list[dict] = Field(max_length=10)         # lista de insights JTBD de cada perfil

class PatronesDetectados(BaseModel):
    stakeholder_id: str
    job_principal: str
    patrones_comunes: list[str]
    divergencias: list[str]
    fricciones_criticas: list[str]
    oportunidad_clave: str
    segmentos_identificados: list[dict]     # sub-grupos dentro del stakeholder


# ── SÍNTESIS DE EXPLORACIÓN ───────────────────────────────────────────────────

class PerfilConversado(BaseModel):
    """Un perfil sintético con su historial de conversación e insights extraídos."""
    nombre: str
    variante_descripcion: str
    ocupacion: str
    historial: list[dict]               # [{rol, contenido}]
    insights_jtbd: Optional[dict] = None

class ConversacionStakeholder(BaseModel):
    """Todas las conversaciones realizadas con los perfiles de un stakeholder."""
    stakeholder_id: str
    stakeholder_nombre: str
    perfiles: list[PerfilConversado]

class SintesisInput(BaseModel):
    """Entrada para el endpoint de síntesis."""
    idea_texto: str = Field(min_length=1, max_length=MAX_IDEA)
    conversaciones: list[ConversacionStakeholder] = Field(max_length=12)
    supuestos: Optional[list] = Field(default=None, max_length=40)   # lista de Supuesto para evaluar contra la evidencia

class JobDetectado(BaseModel):
    stakeholder: str
    job_funcional: str
    job_emocional: str
    job_social: str

class PatronStakeholder(BaseModel):
    stakeholder: str
    patron: str
    evidencia: str                      # cita textual que lo respalda

class SintesisExploracion(BaseModel):
    """Informe de síntesis generado tras la fase de exploración."""
    resumen_problema: str
    jobs_principales: list[dict]
    fricciones_criticas: list[str]
    temores_recurrentes: list[str]
    patrones_por_stakeholder: list[dict]
    oportunidades_detectadas: list[str]
    validacion_problema: str            # "validado" | "parcial" | "no_validado"
    nivel_confianza: float
    recomendacion_siguiente_paso: str
    total_perfiles_entrevistados: int
    total_stakeholders: int
    supuestos_evaluados: Optional[list] = None  # SupuestoEvaluado por supuesto testeado