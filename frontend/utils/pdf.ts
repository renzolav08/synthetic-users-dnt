// Exportación del árbol de argumentos a PDF (alcance 11 del informe).
// Abre una vista imprimible y usa "Guardar como PDF" del navegador: no agrega
// dependencias ni envía la idea a ningún servicio externo.

type Punto = { punto?: string } | string

export interface DatosArbolPDF {
  idea: string
  recomendacion: string
  nivel_confianza: number
  resumen_ejecutivo?: string
  acuerdos?: Punto[]
  divergencias?: Punto[]
  fortalezas_idea?: string[]
  debilidades_idea?: string[]
  condiciones?: string[]
  argumentos?: { agente_rol?: string; posicion?: string; argumento?: string }[]
}

const ETIQUETA: Record<string, string> = {
  viable: 'Viable',
  condicionalmente_viable: 'Condicionalmente viable',
  no_viable: 'No viable',
}

function esc(t: unknown): string {
  return String(t ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}

function lista(titulo: string, items?: Punto[]): string {
  if (!items?.length) return ''
  const li = items.map(i => `<li>${esc(typeof i === 'string' ? i : i.punto)}</li>`).join('')
  return `<h2>${esc(titulo)}</h2><ul>${li}</ul>`
}

export function exportarArbolPDF(d: DatosArbolPDF) {
  const ventana = window.open('', '_blank', 'width=900,height=1000')
  if (!ventana) {
    alert('El navegador bloqueó la ventana de impresión. Permite las ventanas emergentes para este sitio.')
    return
  }
  const fecha = new Date().toLocaleString('es-PE', { dateStyle: 'long', timeStyle: 'short' })
  const argumentos = (d.argumentos ?? []).map(a =>
    `<tr><td>${esc(a.agente_rol)}</td><td>${esc(a.posicion)}</td><td>${esc(a.argumento)}</td></tr>`).join('')

  ventana.document.write(`<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Árbol de argumentos — Synthetic Users DNT</title>
<style>
  body { font-family: Calibri, Arial, sans-serif; color: #111; margin: 32px; line-height: 1.45; }
  h1 { font-size: 20px; margin: 0 0 4px; } h2 { font-size: 15px; margin: 20px 0 6px; border-bottom: 1px solid #ccc; }
  .meta { color: #555; font-size: 12px; } .veredicto { border: 2px solid #333; border-radius: 8px; padding: 12px; margin: 16px 0; }
  .veredicto strong { font-size: 18px; } table { width: 100%; border-collapse: collapse; font-size: 12px; }
  td, th { border: 1px solid #ccc; padding: 6px; vertical-align: top; text-align: left; } th { background: #f0f0f0; }
  .aviso { font-size: 11px; color: #555; margin-top: 24px; border-top: 1px solid #ccc; padding-top: 8px; }
  @media print { body { margin: 12mm; } }
</style></head><body>
<h1>Árbol de argumentos</h1>
<p class="meta">Synthetic Users DNT · ${esc(fecha)}</p>
<h2>Idea evaluada</h2><p>${esc(d.idea)}</p>
<div class="veredicto"><strong>${esc(ETIQUETA[d.recomendacion] ?? d.recomendacion)}</strong>
 · confianza ${esc(Math.round((d.nivel_confianza ?? 0) * 100))} %
 ${d.resumen_ejecutivo ? `<p>${esc(d.resumen_ejecutivo)}</p>` : ''}</div>
${lista('Acuerdos', d.acuerdos)}${lista('Divergencias', d.divergencias)}
${lista('Fortalezas', d.fortalezas_idea)}${lista('Debilidades', d.debilidades_idea)}
${lista('Condiciones', d.condiciones)}
${argumentos ? `<h2>Argumentos del debate</h2><table><tr><th>Agente</th><th>Postura</th><th>Argumento</th></tr>${argumentos}</table>` : ''}
<p class="aviso">Contenido generado por inteligencia artificial a partir de usuarios sintéticos. Es una simulación
que no reemplaza la validación con usuarios reales.</p>
</body></html>`)
  ventana.document.close()
  ventana.focus()
  // Pequeña espera para que el navegador maquete antes de abrir el diálogo de impresión
  setTimeout(() => ventana.print(), 300)
}
