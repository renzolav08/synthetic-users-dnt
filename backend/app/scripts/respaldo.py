"""
Respaldo y restauración lógicos de la base de datos (RNF-SEG-08).

    python -m app.scripts.respaldo exportar  [--salida respaldos/]
    python -m app.scripts.respaldo restaurar  ARCHIVO.json.gz
    python -m app.scripts.respaldo probar     (exporta, restaura en una SQLite temporal y compara)

El respaldo diario automático corre en GitHub Actions
(.github/workflows/respaldo.yml) con pg_dump; este script cubre el respaldo
lógico desde la aplicación y la prueba de restauración.
"""
import argparse
import asyncio
import gzip
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app import db


async def exportar(carpeta: str) -> Path:
    from app.vector_store import init_tables
    await init_tables()
    await db.init_db()
    datos = await db.volcar_tablas()
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    ruta = Path(carpeta) / f"respaldo-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json.gz"
    with gzip.open(ruta, "wt", encoding="utf-8") as f:
        json.dump({"generado": datetime.now(timezone.utc).isoformat(), "tablas": datos},
                  f, ensure_ascii=False, default=str)
    print(f"Respaldo: {ruta} ({', '.join(f'{k}={len(v)}' for k, v in datos.items())})")
    return ruta


async def restaurar(archivo: str) -> dict:
    with gzip.open(archivo, "rt", encoding="utf-8") as f:
        contenido = json.load(f)
    await db.init_db()
    conteo = await db.restaurar_tablas(contenido["tablas"])
    print(f"Restaurado: {conteo}")
    return conteo


async def probar():
    """Prueba de restauración: el respaldo se carga en una base vacía y se comparan los conteos."""
    tmp = tempfile.mkdtemp()
    ruta = await exportar(tmp)
    with gzip.open(ruta, "rt", encoding="utf-8") as f:
        originales = {k: len(v) for k, v in json.load(f)["tablas"].items()}
    os.environ["DATABASE_URL"] = ""
    db.DB_PATH = str(Path(tmp) / "restauracion.db")
    inicio = datetime.now(timezone.utc)
    await restaurar(str(ruta))
    restaurados = {t: len(await db.varios(f"SELECT * FROM {t}")) for t in db.TABLAS_RESPALDO}
    segundos = (datetime.now(timezone.utc) - inicio).total_seconds()
    ok = originales == restaurados
    print(f"Prueba de restauración {'EXITOSA' if ok else 'FALLIDA'} en {segundos:.1f} s")
    print(f"  originales:  {originales}\n  restaurados: {restaurados}")
    sys.exit(0 if ok else 1)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="accion", required=True)
    e = sub.add_parser("exportar")
    e.add_argument("--salida", default="respaldos")
    r = sub.add_parser("restaurar")
    r.add_argument("archivo")
    sub.add_parser("probar")
    a = p.parse_args()
    if a.accion == "exportar":
        asyncio.run(exportar(a.salida))
    elif a.accion == "restaurar":
        asyncio.run(restaurar(a.archivo))
    else:
        asyncio.run(probar())


if __name__ == "__main__":
    main()
