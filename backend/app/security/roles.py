"""
RBAC de 6 roles (RF-SEG-04), según la Tabla E7 del Anexo E.

El rol viaja dentro del token, pero el back-end siempre lo vuelve a leer de la
base de datos en cada petición: un cambio de rol o una cuenta desactivada surte
efecto de inmediato, sin esperar a que el token venza.
"""
from enum import Enum


class Rol(str, Enum):
    ADMIN = "ADMIN"
    COORDINADOR = "COORDINADOR"
    AUDITOR = "AUDITOR"
    EMPRENDEDOR_DNT = "EMPRENDEDOR_DNT"
    MENTOR = "MENTOR"
    EMPRENDEDOR_EXTERNO = "EMPRENDEDOR_EXTERNO"
    # VISITANTE no tiene cuenta: es quien navega sin token (solo landing y login).


ROLES_VALIDOS = {r.value for r in Rol}
ROL_POR_DEFECTO = Rol.EMPRENDEDOR_EXTERNO.value
ROLES_PRIVILEGIADOS = {Rol.ADMIN.value, Rol.AUDITOR.value}
ROLES_DNT = [Rol.EMPRENDEDOR_DNT.value]


class Permiso(str, Enum):
    CREAR_SESION = "crear_sesion"              # explorar, conversar, debatir, sintetizar
    SUBIR_DOCUMENTOS = "subir_documentos"
    VER_PROPIAS = "ver_propias"
    GESTIONAR_PROPIAS = "gestionar_propias"    # eliminar, exportar, compartir
    VER_TODAS = "ver_todas"
    VER_DNT = "ver_dnt"
    VER_COMPARTIDAS = "ver_compartidas"
    PANEL_CONSUMO = "panel_consumo"
    PANEL_AGREGADO = "panel_agregado"
    GESTIONAR_USUARIOS = "gestionar_usuarios"
    VINCULAR_DNT = "vincular_dnt"
    VER_AUDITORIA = "ver_auditoria"
    RESPALDOS = "respaldos"


P = Permiso
MATRIZ: dict[str, set[Permiso]] = {
    Rol.ADMIN.value: {
        P.CREAR_SESION, P.SUBIR_DOCUMENTOS, P.VER_PROPIAS, P.GESTIONAR_PROPIAS, P.VER_TODAS,
        P.PANEL_CONSUMO, P.PANEL_AGREGADO, P.GESTIONAR_USUARIOS, P.VINCULAR_DNT,
        P.VER_AUDITORIA, P.RESPALDOS,
    },
    Rol.COORDINADOR.value: {
        P.CREAR_SESION, P.SUBIR_DOCUMENTOS, P.VER_PROPIAS, P.GESTIONAR_PROPIAS, P.VER_DNT,
        P.PANEL_AGREGADO, P.VINCULAR_DNT,
    },
    Rol.AUDITOR.value: {
        P.VER_TODAS, P.PANEL_CONSUMO, P.PANEL_AGREGADO, P.VER_AUDITORIA,
    },
    Rol.EMPRENDEDOR_DNT.value: {
        P.CREAR_SESION, P.SUBIR_DOCUMENTOS, P.VER_PROPIAS, P.GESTIONAR_PROPIAS,
    },
    Rol.MENTOR.value: {
        P.VER_COMPARTIDAS,
    },
    Rol.EMPRENDEDOR_EXTERNO.value: {
        P.CREAR_SESION, P.SUBIR_DOCUMENTOS, P.VER_PROPIAS, P.GESTIONAR_PROPIAS,
    },
}

# RF-SEG-16: debates por día; None = sin tope por rol (siguen los límites por minuto)
CUOTA_DEBATES_DIA: dict[str, int | None] = {
    Rol.ADMIN.value: None,
    Rol.COORDINADOR.value: None,
    Rol.AUDITOR.value: 0,
    Rol.EMPRENDEDOR_DNT.value: 10,
    Rol.MENTOR.value: 0,
    Rol.EMPRENDEDOR_EXTERNO.value: 3,
}

# Tope de llamadas al LLM por día (exploración, conversación, síntesis…), para
# contener el gasto en APIs de pago aunque no se lancen debates.
CUOTA_LLAMADAS_DIA: dict[str, int | None] = {
    Rol.ADMIN.value: None,
    Rol.COORDINADOR.value: None,
    Rol.AUDITOR.value: 0,
    Rol.EMPRENDEDOR_DNT.value: 400,
    Rol.MENTOR.value: 0,
    Rol.EMPRENDEDOR_EXTERNO.value: 120,
}


def tiene_permiso(rol: str, permiso: Permiso) -> bool:
    return permiso in MATRIZ.get(rol, set())


def permisos_de(rol: str) -> list[str]:
    return sorted(p.value for p in MATRIZ.get(rol, set()))
