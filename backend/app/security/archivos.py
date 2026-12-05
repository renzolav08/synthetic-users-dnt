"""
Validación de archivos subidos para RAG (RF-SEG-11): solo PDF o TXT,
con el tipo real verificado por su contenido (no por la extensión ni por el
Content-Type que envía el navegador), máximo 10 MB y 20 páginas.
"""
from __future__ import annotations

import io

from fastapi import HTTPException, UploadFile

from app.security import config


async def leer_limitado(file: UploadFile, max_bytes: int = config.MAX_ARCHIVO_BYTES) -> bytes:
    datos = bytearray()
    while True:
        bloque = await file.read(64 * 1024)
        if not bloque:
            break
        datos.extend(bloque)
        if len(datos) > max_bytes:
            raise HTTPException(status_code=400, detail="El archivo supera el máximo de 10 MB.")
    return bytes(datos)


def _es_texto_plano(datos: bytes) -> bool:
    if b"\x00" in datos[:8192]:
        return False
    try:
        datos.decode("utf-8")
        return True
    except UnicodeDecodeError:
        try:
            datos.decode("latin-1")
            # latin-1 decodifica cualquier cosa: exigir que casi todo sea imprimible
            muestra = datos[:8192]
            imprimibles = sum(1 for b in muestra if b in (9, 10, 13) or 32 <= b < 127 or b >= 160)
            return imprimibles / max(1, len(muestra)) > 0.95
        except UnicodeDecodeError:
            return False


def extraer_texto(nombre: str, datos: bytes) -> str:
    """Devuelve el texto del archivo o lanza 400 si no es un PDF/TXT válido."""
    if not datos:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    nombre_l = (nombre or "").lower()
    es_pdf = datos[:5] == b"%PDF-"

    if nombre_l.endswith(".pdf") or es_pdf:
        if not es_pdf:
            raise HTTPException(status_code=400, detail="El archivo no es un PDF válido.")
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(datos))
            if reader.is_encrypted:
                raise HTTPException(status_code=400, detail="No se aceptan PDF protegidos con contraseña.")
            if len(reader.pages) > config.MAX_PAGINAS_PDF:
                raise HTTPException(
                    status_code=400,
                    detail=f"El PDF supera el máximo de {config.MAX_PAGINAS_PDF} páginas.",
                )
            return "\n".join((p.extract_text() or "") for p in reader.pages)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="No se pudo leer el PDF.")

    if nombre_l.endswith(".txt") or nombre_l.endswith(".md"):
        if not _es_texto_plano(datos):
            raise HTTPException(status_code=400, detail="El archivo no es texto plano válido.")
        try:
            return datos.decode("utf-8")
        except UnicodeDecodeError:
            return datos.decode("latin-1")

    raise HTTPException(status_code=400, detail="Formato no permitido. Sube un PDF o un TXT.")


def nombre_seguro(nombre: str | None) -> str:
    base = (nombre or "documento").replace("\\", "/").split("/")[-1]
    limpio = "".join(c for c in base if c.isalnum() or c in " ._-()")
    return (limpio.strip() or "documento")[:120]
