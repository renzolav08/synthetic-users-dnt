'use client'

// Historial (RF-18 y RF-27).
// - Los debates se leen del servidor (GET /historial), así que aparecen en cualquier
//   navegador y respetan el rol: propias, compartidas (MENTOR), equipos DNT
//   (COORDINADOR) y todas (ADMIN/AUDITOR).
// - Las exploraciones sin debate y las conversaciones completas se guardan en este
//   navegador (snapshot local) y se pueden retomar.

import { useEffect, useMemo, useState } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/contexts/AuthContext'
import { useExplorarStore } from '@/store/useExplorarStore'
import { useHistorialStore, type EntradaHistorial } from '@/store/useHistorialStore'
import { apiJson, apiFetch, postJson, descargar, ApiError } from '@/utils/api'
import { exportarArbolPDF } from '@/utils/pdf'

const COLOR_VEREDICTO: Record<string, string> = {
  viable: 'bg-green-900/60 border-green-700 text-green-300',
  no_viable: 'bg-red-900/60 border-red-700 text-red-300',
  condicionalmente_viable: 'bg-yellow-900/60 border-yellow-700 text-yellow-300',
  validado: 'bg-green-900/60 border-green-700 text-green-300',
  no_validado: 'bg-red-900/60 border-red-700 text-red-300',
  parcial: 'bg-yellow-900/60 border-yellow-700 text-yellow-300',
}
const LABEL_VEREDICTO: Record<string, string> = {
  viable: '✓ Viable',
  no_viable: '✗ No viable',
  condicionalmente_viable: '◐ Condicional',
  validado: '✓ Validado',
  no_validado: '✗ No validado',
  parcial: '◐ Parcial',
}
const VEREDICTOS_EXPLORACION = new Set(['validado', 'no_validado', 'parcial'])

type Alcance = 'propias' | 'compartidas' | 'dnt' | 'todas'
type Pestana = Alcance | 'navegador'

const PESTANAS: { id: Pestana; label: string; permiso: string }[] = [
  { id: 'propias', label: 'Mis debates', permiso: 'ver_propias' },
  { id: 'compartidas', label: 'Compartidos conmigo', permiso: 'ver_compartidas' },
  { id: 'dnt', label: 'Equipos DNT', permiso: 'ver_dnt' },
  { id: 'todas', label: 'Todos', permiso: 'ver_todas' },
  { id: 'navegador', label: 'Exploraciones en este navegador', permiso: 'ver_propias' },
]

type DebateResumen = {
  id: string
  user_id: string | null
  idea_texto: string
  veredicto: string | null
  confianza: number | null
  resumen_ejecutivo: string | null
  created_at: string
}

type ItemArbol = string | { punto?: string }
type ArbolGuardado = {
  recomendacion?: string
  nivel_confianza?: number
  resumen_ejecutivo?: string
  acuerdos?: ItemArbol[]
  divergencias?: ItemArbol[]
  fortalezas_idea?: string[]
  debilidades_idea?: string[]
  condiciones?: string[]
}
type CampoLista = 'acuerdos' | 'divergencias' | 'fortalezas_idea' | 'debilidades_idea' | 'condiciones'

type DebateDetalle = DebateResumen & {
  arbol_json?: ArbolGuardado | null
  argumentos_json?: { agente_rol?: string; posicion?: string; argumento?: string }[] | null
}

function formatFecha(iso: string) {
  try {
    return new Date(iso).toLocaleDateString('es-PE', {
      day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
    })
  } catch { return iso }
}

function Veredicto({ valor, confianza }: { valor: string | null; confianza: number | null }) {
  const v = valor ?? ''
  return (
    <div className="flex flex-col items-end gap-1">
      <span className={`text-xs border px-2.5 py-1 rounded-full font-medium ${COLOR_VEREDICTO[v] || 'bg-gray-800 border-gray-700 text-gray-300'}`}>
        {LABEL_VEREDICTO[v] || v || 'Sin veredicto'}
      </span>
      {confianza != null && <span className="text-xs text-gray-500">{(confianza * 100).toFixed(0)}% confianza</span>}
    </div>
  )
}

export default function HistorialPage() {
  const router = useRouter()
  const { user, puede } = useAuth()
  const { idea: ideaActiva, stakeholders, historialPor, restaurarDesdeSnapshot, reset: resetExplorar, setIdea } = useExplorarStore()
  const { entradas, limpiar } = useHistorialStore()

  const pestanas = useMemo(() => PESTANAS.filter(p => puede(p.permiso)), [puede])
  const [pestanaElegida, setPestana] = useState<Pestana | null>(null)
  // Pestaña activa: la elegida, o la primera que permite el rol
  const pestana: Pestana | null = pestanaElegida ?? pestanas[0]?.id ?? null
  const [resultado, setResultado] = useState<{ alcance: Alcance; debates: DebateResumen[]; error: string | null } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const [detalle, setDetalle] = useState<DebateDetalle | null>(null)

  useEffect(() => {
    if (!pestana || pestana === 'navegador') return
    const alcance = pestana
    let vigente = true
    apiJson<{ debates: DebateResumen[] }>(`/historial?alcance=${alcance}&limit=100`)
      .then(data => { if (vigente) setResultado({ alcance, debates: data.debates ?? [], error: null }) })
      .catch(e => {
        if (vigente) setResultado({ alcance, debates: [], error: e instanceof ApiError ? e.message : 'No se pudo cargar el historial.' })
      })
    return () => { vigente = false }
  }, [pestana])

  // Escape cierra el detalle (accesibilidad de teclado)
  useEffect(() => {
    if (!detalle) return
    const alTeclear = (e: KeyboardEvent) => { if (e.key === 'Escape') setDetalle(null) }
    window.addEventListener('keydown', alTeclear)
    return () => window.removeEventListener('keydown', alTeclear)
  }, [detalle])

  const resultadoVigente =resultado && resultado.alcance === pestana ? resultado : null
  const cargando = !!pestana && pestana !== 'navegador' && !resultadoVigente
  const debates = resultadoVigente?.debates ?? []

  const snapshotPorId = useMemo(() => {
    const m = new Map<string, EntradaHistorial>()
    entradas.forEach(e => m.set(e.session_id, e))
    return m
  }, [entradas])

  const mensajesEnSesion = Object.values(historialPor).reduce((s, h) => s + h.length, 0)
  const sesionActiva = !!ideaActiva && stakeholders.length > 0
  const exploracionesLocales = entradas.filter(e => VEREDICTOS_EXPLORACION.has(e.recomendacion) || !!e.exploracion)

  function verExploracion(entrada: EntradaHistorial) {
    if (entrada.exploracion?.stakeholders?.length) {
      restaurarDesdeSnapshot(entrada.idea_texto, entrada.exploracion)
      router.push('/explorar')
      return
    }
    if (ideaActiva === entrada.idea_texto) { router.push('/explorar'); return }
    const ok = window.confirm('Esta sesión no tiene conversaciones guardadas en este navegador.\n¿Iniciar una nueva exploración con esta idea?')
    if (ok) {
      resetExplorar()
      setIdea(entrada.idea_texto, '', '')
      router.push('/explorar')
    }
  }

  async function abrirDetalle(id: string) {
    setError(null)
    try {
      setDetalle(await apiJson<DebateDetalle>(`/historial/${encodeURIComponent(id)}`))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo abrir el debate.')
    }
  }

  async function eliminar(d: DebateResumen) {
    if (!window.confirm('¿Eliminar este debate del servidor? Se borrarán también su encuesta y los accesos compartidos. No se puede deshacer.')) return
    try {
      await apiFetch(`/historial/${encodeURIComponent(d.id)}`, { method: 'DELETE' })
      setResultado(r => (r ? { ...r, debates: r.debates.filter(x => x.id !== d.id) } : r))
      setAviso('Debate eliminado.')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo eliminar el debate.')
    }
  }

  async function compartir(d: DebateResumen) {
    const email = window.prompt('Correo de la cuenta MENTOR con la que quieres compartir este debate:')
    if (!email?.trim()) return
    try {
      await postJson(`/historial/${encodeURIComponent(d.id)}/compartir`, { email_mentor: email.trim() })
      setAviso(`Debate compartido con ${email.trim()}.`)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo compartir el debate.')
    }
  }

  function pdfDe(d: DebateDetalle) {
    const a = d.arbol_json ?? {}
    exportarArbolPDF({
      idea: d.idea_texto,
      recomendacion: a.recomendacion ?? d.veredicto ?? '',
      nivel_confianza: a.nivel_confianza ?? d.confianza ?? 0,
      resumen_ejecutivo: a.resumen_ejecutivo ?? d.resumen_ejecutivo ?? '',
      acuerdos: a.acuerdos, divergencias: a.divergencias, fortalezas_idea: a.fortalezas_idea,
      debilidades_idea: a.debilidades_idea, condiciones: a.condiciones,
      argumentos: d.argumentos_json ?? [],
    })
  }

  const esPropio = (d: DebateResumen) => !!user && d.user_id === user.id
  const gestiona = puede('gestionar_propias')

  return (
    <main className="min-h-screen bg-gray-950 text-white">
      <div className="border-b border-gray-800 bg-gray-900/80 backdrop-blur sticky top-0 z-10">
        <div className="max-w-4xl mx-auto pl-12 md:pl-4 pr-4 py-3 flex items-center justify-between">
          <button onClick={() => router.push('/app')} className="text-gray-400 hover:text-white text-sm transition">← Inicio</button>
          <h1 className="text-sm font-semibold text-white">Historial</h1>
          <div className="w-16" />
        </div>
      </div>

      <div className="max-w-4xl mx-auto px-4 py-6">
        {sesionActiva && (
          <div className="mb-6 bg-blue-950/50 border border-blue-700 rounded-xl p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="w-2 h-2 rounded-full bg-blue-400 animate-pulse" />
                  <p className="text-blue-300 text-xs font-semibold uppercase tracking-wider">Exploración en progreso</p>
                </div>
                <p className="text-white text-sm leading-relaxed">{ideaActiva.length > 120 ? ideaActiva.slice(0, 120) + '…' : ideaActiva}</p>
                <p className="text-gray-500 text-xs mt-1.5">
                  {stakeholders.length} segmento{stakeholders.length !== 1 ? 's' : ''} · {mensajesEnSesion} mensaje{mensajesEnSesion !== 1 ? 's' : ''} registrados
                </p>
              </div>
              <button onClick={() => router.push('/explorar')} className="flex-shrink-0 bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold px-4 py-2 rounded-xl transition">
                Retomar →
              </button>
            </div>
          </div>
        )}

        {pestanas.length > 1 && (
          <div className="flex gap-1 border-b border-gray-800 mb-5 overflow-x-auto" role="tablist">
            {pestanas.map(p => (
              <button
                key={p.id}
                role="tab"
                aria-selected={pestana === p.id}
                onClick={() => { setPestana(p.id); setAviso(null); setError(null) }}
                className={`px-3 py-2 text-sm whitespace-nowrap transition border-b-2 -mb-px ${
                  pestana === p.id ? 'border-blue-500 text-blue-300' : 'border-transparent text-gray-500 hover:text-gray-300'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        )}

        {aviso && <p className="mb-4 text-sm text-green-400" role="status">{aviso}</p>}
        {(error || resultadoVigente?.error) && <p className="mb-4 text-sm text-red-400" role="alert">{error || resultadoVigente?.error}</p>}

        {!pestanas.length && (
          <p className="text-center text-gray-400 text-sm py-20">Tu rol no tiene acceso al historial.</p>
        )}

        {/* ── Debates guardados en el servidor ── */}
        {pestana && pestana !== 'navegador' && (
          cargando ? (
            <p className="text-center text-gray-500 text-sm py-16">Cargando historial…</p>
          ) : debates.length === 0 ? (
            <div className="text-center py-16">
              <p className="text-gray-400 text-sm">
                {pestana === 'compartidas' ? 'Aún no te han compartido debates.' : 'Aún no hay debates guardados.'}
              </p>
              {pestana === 'propias' && puede('crear_sesion') && (
                <button onClick={() => router.push('/app')} className="mt-4 bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold px-6 py-2.5 rounded-xl transition">
                  Evaluar una idea →
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              {debates.map(d => {
                const local = snapshotPorId.get(d.id)
                return (
                  <div key={d.id} className="bg-gray-900 border border-gray-800 hover:border-gray-700 rounded-xl p-5 transition">
                    <div className="flex items-start gap-4">
                      <div className="flex-1 min-w-0">
                        <p className="text-gray-200 text-sm leading-relaxed">
                          {d.idea_texto.length > 140 ? d.idea_texto.slice(0, 140) + '…' : d.idea_texto}
                        </p>
                        {d.resumen_ejecutivo && <p className="text-gray-500 text-xs mt-1.5 line-clamp-2 leading-relaxed">{d.resumen_ejecutivo}</p>}
                        <p className="text-gray-600 text-xs mt-2">
                          {formatFecha(d.created_at)}{!esPropio(d) && ' · de otro emprendedor'}
                        </p>
                        <div className="flex flex-wrap gap-x-4 gap-y-1 mt-3 text-xs">
                          <button onClick={() => abrirDetalle(d.id)} className="text-blue-400 hover:text-blue-300">Ver árbol</button>
                          {esPropio(d) && gestiona && (
                            <>
                              <button onClick={() => descargar(`/historial/${encodeURIComponent(d.id)}/exportar?formato=csv`, 'debate.csv')} className="text-gray-400 hover:text-white">↓ CSV</button>
                              <button onClick={() => descargar(`/historial/${encodeURIComponent(d.id)}/exportar?formato=json`, 'debate.json')} className="text-gray-400 hover:text-white">↓ JSON</button>
                              <button onClick={() => compartir(d)} className="text-gray-400 hover:text-white">Compartir con mentor</button>
                              <button onClick={() => eliminar(d)} className="text-gray-500 hover:text-red-400">Eliminar</button>
                            </>
                          )}
                          {local?.exploracion?.stakeholders?.length ? (
                            <button onClick={() => verExploracion(local)} className="text-purple-400 hover:text-purple-300">💬 Ver exploración</button>
                          ) : null}
                        </div>
                      </div>
                      <Veredicto valor={d.veredicto} confianza={d.confianza} />
                    </div>
                  </div>
                )
              })}
            </div>
          )
        )}

        {/* ── Exploraciones guardadas en este navegador ── */}
        {pestana === 'navegador' && (
          exploracionesLocales.length === 0 ? (
            <p className="text-center text-gray-400 text-sm py-16">No hay exploraciones guardadas en este navegador.</p>
          ) : (
            <>
              <div className="flex items-center justify-between mb-3">
                <p className="text-xs text-gray-500">Las conversaciones completas se guardan solo en este navegador.</p>
                <button onClick={() => { if (window.confirm('¿Borrar las exploraciones guardadas en este navegador? Los debates del servidor no se tocan.')) limpiar() }}
                  className="text-xs text-gray-500 hover:text-red-400 transition">
                  Limpiar
                </button>
              </div>
              <div className="space-y-3">
                {exploracionesLocales.map(d => (
                  <div key={d.session_id} className="bg-gray-900 border border-gray-800 hover:border-gray-700 rounded-xl p-5 transition">
                    <div className="flex items-start gap-4">
                      <div className="flex-1 min-w-0">
                        <span className={`text-xs px-2 py-0.5 rounded-full ${VEREDICTOS_EXPLORACION.has(d.recomendacion) ? 'bg-purple-950/50 text-purple-400 border border-purple-800' : 'bg-blue-950/50 text-blue-400 border border-blue-800'}`}>
                          {VEREDICTOS_EXPLORACION.has(d.recomendacion) ? 'Exploración' : 'Debate completo'}
                        </span>
                        <p className="text-gray-200 text-sm leading-relaxed mt-1.5">{d.idea_texto.length > 100 ? d.idea_texto.slice(0, 100) + '…' : d.idea_texto}</p>
                        {d.resumen_ejecutivo && <p className="text-gray-500 text-xs mt-1.5 line-clamp-2 leading-relaxed">{d.resumen_ejecutivo}</p>}
                        <p className="text-gray-600 text-xs mt-2">{formatFecha(d.fecha)}</p>
                        <button onClick={() => verExploracion(d)} className="text-xs text-purple-400 hover:text-purple-300 transition mt-2">
                          {d.exploracion?.stakeholders?.length ? '💬 Ver exploración' : '← Re-explorar idea'}
                        </button>
                      </div>
                      <Veredicto valor={d.recomendacion} confianza={d.nivel_confianza} />
                    </div>
                  </div>
                ))}
              </div>
            </>
          )
        )}
      </div>

      {/* ── Detalle del debate ── */}
      {detalle && (
        <div className="fixed inset-0 z-50 bg-black/70 overflow-y-auto flex items-start justify-center p-4" onClick={() => setDetalle(null)}>
          <div className="w-full max-w-2xl bg-gray-900 border border-gray-700 rounded-2xl p-6 space-y-4 mt-8" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-xs text-gray-500">{formatFecha(detalle.created_at)}</p>
                <p className="text-sm text-gray-200 mt-1 leading-relaxed">{detalle.idea_texto}</p>
              </div>
              <Veredicto valor={detalle.arbol_json?.recomendacion ?? detalle.veredicto} confianza={detalle.arbol_json?.nivel_confianza ?? detalle.confianza} />
            </div>
            {(detalle.arbol_json?.resumen_ejecutivo ?? detalle.resumen_ejecutivo) && (
              <p className="text-sm text-gray-300 leading-relaxed border-t border-gray-800 pt-3">{detalle.arbol_json?.resumen_ejecutivo ?? detalle.resumen_ejecutivo}</p>
            )}
            {([
              ['✓ Acuerdos', 'acuerdos', 'text-green-400'],
              ['✗ Divergencias', 'divergencias', 'text-red-400'],
              ['↑ Fortalezas', 'fortalezas_idea', 'text-blue-400'],
              ['↓ Debilidades', 'debilidades_idea', 'text-orange-400'],
              ['⚠ Condiciones', 'condiciones', 'text-yellow-400'],
            ] as [string, CampoLista, string][]).map(([titulo, campo, color]) => {
              const items: ItemArbol[] = detalle.arbol_json?.[campo] ?? []
              if (!items.length) return null
              return (
                <div key={campo}>
                  <h3 className={`text-sm font-semibold mb-1 ${color}`}>{titulo}</h3>
                  <ul className="space-y-1">{items.map((it, i) => <li key={i} className="text-sm text-gray-300">· {typeof it === 'string' ? it : it?.punto}</li>)}</ul>
                </div>
              )
            })}
            {!!detalle.argumentos_json?.length && (
              <div>
                <h3 className="text-sm font-semibold text-gray-300 mb-2">Argumentos del debate</h3>
                <ul className="space-y-2">
                  {detalle.argumentos_json.map((a, i) => (
                    <li key={i} className="text-xs text-gray-400 bg-gray-950/60 border border-gray-800 rounded-lg p-2.5">
                      <span className="text-gray-200 font-medium">{a.agente_rol}</span> <span className="text-gray-500">({a.posicion})</span>
                      <p className="mt-1 leading-relaxed">{a.argumento}</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-xs text-gray-500">Contenido generado por IA a partir de usuarios sintéticos; no reemplaza la validación con usuarios reales.</p>
            <div className="flex justify-end gap-3">
              <button onClick={() => pdfDe(detalle)} className="border border-gray-700 text-gray-300 hover:bg-gray-800 px-4 py-2 rounded-xl text-sm">↓ PDF</button>
              <button onClick={() => setDetalle(null)} className="bg-blue-600 hover:bg-blue-500 text-white px-4 py-2 rounded-xl text-sm">Cerrar</button>
            </div>
          </div>
        </div>
      )}
    </main>
  )
}
