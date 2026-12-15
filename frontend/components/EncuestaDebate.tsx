'use client'
// RF-19: encuesta Likert de 5 dimensiones al finalizar el debate.
// Se guarda contra el debate propio (el back-end rechaza debates ajenos).

import { useState } from 'react'
import { postJson, ApiError } from '@/utils/api'

const PREGUNTAS = [
  { campo: 'utilidad', texto: '¿Qué tan útil fue la evaluación para tu idea?' },
  { campo: 'calidad_argumentos', texto: '¿Qué tan sólidos fueron los argumentos de los agentes?' },
  { campo: 'relevancia_contexto', texto: '¿Qué tan bien entendió el sistema tu contexto (país, ciudad, sector)?' },
  { campo: 'intencion_reuso', texto: '¿Qué tan probable es que vuelvas a usarlo con otra idea?' },
  { campo: 'confianza_recomendacion', texto: '¿Cuánto confías en la recomendación final?' },
] as const

type Campo = typeof PREGUNTAS[number]['campo']

const ETIQUETAS = ['Nada', 'Poco', 'Regular', 'Bastante', 'Mucho']

export default function EncuestaDebate({ sessionId }: { sessionId: string | null }) {
  const [respuestas, setRespuestas] = useState<Partial<Record<Campo, number>>>({})
  const [comentario, setComentario] = useState('')
  const [estado, setEstado] = useState<'editando' | 'enviando' | 'enviada' | 'omitida'>('editando')
  const [error, setError] = useState<string | null>(null)

  if (!sessionId || estado === 'omitida') return null

  if (estado === 'enviada') {
    return (
      <div className="bg-green-950/30 border border-green-800 rounded-xl p-4 text-sm text-green-300" role="status">
        ¡Gracias! Tu opinión nos ayuda a mejorar el sistema.
      </div>
    )
  }

  const completa = PREGUNTAS.every(p => respuestas[p.campo])

  async function enviar() {
    if (!completa || !sessionId) return
    setEstado('enviando'); setError(null)
    try {
      await postJson('/encuesta', { session_id: sessionId, ...respuestas, comentario: comentario.trim() })
      setEstado('enviada')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo enviar la encuesta.')
      setEstado('editando')
    }
  }

  return (
    <div className="bg-gray-950/60 border border-gray-800 rounded-xl p-4 space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-white">Tu opinión sobre esta evaluación</h3>
        <p className="text-xs text-gray-500 mt-0.5">1 = nada · 5 = mucho. Toma menos de un minuto.</p>
      </div>
      {PREGUNTAS.map(p => (
        <fieldset key={p.campo} className="space-y-1.5">
          <legend className="text-xs text-gray-300">{p.texto}</legend>
          <div className="flex gap-1.5">
            {[1, 2, 3, 4, 5].map(v => {
              const activo = respuestas[p.campo] === v
              return (
                <button
                  key={v}
                  type="button"
                  onClick={() => setRespuestas(r => ({ ...r, [p.campo]: v }))}
                  aria-pressed={activo}
                  aria-label={`${v} — ${ETIQUETAS[v - 1]}`}
                  title={ETIQUETAS[v - 1]}
                  className={`flex-1 py-1.5 rounded-lg text-sm border transition ${
                    activo ? 'bg-blue-600 border-blue-500 text-white' : 'border-gray-700 text-gray-400 hover:bg-gray-800'
                  }`}
                >
                  {v}
                </button>
              )
            })}
          </div>
        </fieldset>
      ))}
      <textarea
        value={comentario}
        onChange={e => setComentario(e.target.value.slice(0, 2000))}
        placeholder="Comentario opcional"
        rows={2}
        className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-200 placeholder-gray-600 focus:outline-none focus:border-blue-600"
      />
      {error && <p className="text-xs text-red-400">{error}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={() => setEstado('omitida')} className="text-xs text-gray-500 hover:text-gray-300 px-3 py-2">
          Ahora no
        </button>
        <button
          type="button"
          onClick={enviar}
          disabled={!completa || estado === 'enviando'}
          className="bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-500 text-white text-sm font-medium px-4 py-2 rounded-lg transition"
        >
          {estado === 'enviando' ? 'Enviando…' : 'Enviar encuesta'}
        </button>
      </div>
    </div>
  )
}
