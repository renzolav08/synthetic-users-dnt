"""
Mide la latencia real de la detección de stakeholders (OE3: objetivo < 10 s).

    python -m app.scripts.medir_latencia [--repeticiones 3]

Llama a DeepSeek de verdad (consume tokens): necesita DEEPSEEK_API_KEY válida
en el entorno o en backend/.env. No toca la base de datos. Imprime, por idea,
el tiempo total, cada llamada al LLM y los tokens de salida, y al final la
mediana y el p90, que son los valores que se reportan en el documento.
"""
import argparse
import asyncio
import os
import statistics
import time

from dotenv import load_dotenv

load_dotenv()
os.environ["DATABASE_URL"] = "ninguna"   # nunca conectar a la base de producción desde aquí

from app import services  # noqa: E402

IDEAS = [
    "Una app que conecte a dueños de bodegas de Trujillo con proveedores mayoristas para hacer pedidos directos sin intermediarios.",
    "Un servicio de lavandería a domicilio para estudiantes universitarios que viven en cuartos alquilados cerca de la UPAO.",
    "Clases de programación por WhatsApp para adolescentes de colegios públicos en La Libertad.",
    "Un marketplace de artesanías de Huanchaco y Moche con envíos a Lima.",
    "Alquiler de bicicletas eléctricas por horas para trabajadores de delivery en Trujillo.",
]


async def main(repeticiones: int):
    original = services.client.chat.completions.create
    llamadas: list[tuple[float, int | None]] = []

    async def cronometrada(**kw):
        t = time.perf_counter()
        r = await original(**kw)
        llamadas.append((time.perf_counter() - t, getattr(r.usage, "completion_tokens", None)))
        return r

    services.client.chat.completions.create = cronometrada
    tiempos = []
    for _ in range(repeticiones):
        for idea in IDEAS:
            llamadas.clear()
            t = time.perf_counter()
            r = await services.detectar_stakeholders(idea, pais_sugerido="Perú", ciudad="Trujillo")
            total = time.perf_counter() - t
            tiempos.append(total)
            detalle = ", ".join(f"{s:.1f}s/{tok} tok" for s, tok in llamadas)
            print(f"{total:5.1f} s  stakeholders={len(r.stakeholders)} sipoc={len(r.sipoc)}  [{detalle}]")

    tiempos.sort()
    p90 = tiempos[max(0, int(round(0.9 * len(tiempos))) - 1)]
    print(f"\nn={len(tiempos)}  mediana={statistics.median(tiempos):.1f} s  p90={p90:.1f} s  "
          f"máx={tiempos[-1]:.1f} s  objetivo OE3 < 10 s: {'CUMPLE' if p90 < 10 else 'NO CUMPLE'} (p90)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repeticiones", type=int, default=1)
    asyncio.run(main(p.parse_args().repeticiones))
