'use client'
// RF-20: el emprendedor sube PDF o TXT (máx. 10 MB y 20 páginas) para que los
// perfiles sintéticos respondan con esa información (RAG por sesión de exploración).
// La validación real del archivo la hace el back-end (RF-SEG-11).

import { useEffect, useRef, useState } from 'react'
import { authFetch, API } from '@/utils/api'
import { useAuth } from '@/contexts/AuthContext'
import { useExplorarStore } from '@/store/useExplorarStore'

const MAX_BYTES = 10 * 1024 * 1024

async function pedirDocumentos(sid: string): Promise<string[] | null> {
  try {
    const res = await authFetch(`${API}/explorar/documentos?session_id=${encodeURIComponent(sid)}`)
    return res.ok ? ((await res.json()).documentos ?? []) : null
  } catch {
    return null  // sin conexión: se mantiene la lista anterior
  }
}

export default function DocumentosExploracion() {
  const { puede } = useAuth()
  const { sessionId, asegurarSessionId } = useExplorarStore()
  const [abierto, setAbierto] = useState(false)
  const [lista, setLista] = useState<{ sid: string; docs: string[] } | null>(null)
  const documentos = lista && lista.sid === sessionId ? lista.docs : []
  const [subiendo, setSubiendo] = useState(false)
  const [mensaje, setMensaje] = useState<{ tipo: 'ok' | 'error'; texto: string } | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!sessionId) return
    let vigente = true
    pedirDocumentos(sessionId).then(docs => { if (vigente && docs) setLista({ sid: sessionId, docs }) })
    return () => { vigente = false }
  }, [sessionId])

  if (!puede('subir_documentos')) return null

  async function subir(archivo: File) {
    setMensaje(null)
    const nombre = archivo.name.toLowerCase()
    if (!nombre.endsWith('.pdf') && !nombre.endsWith('.txt') && !nombre.endsWith('.md')) {
      setMensaje({ tipo: 'error', texto: 'Solo se aceptan archivos PDF o TXT.' }); return
    }
    if (archivo.size > MAX_BYTES) {
      setMensaje({ tipo: 'error', texto: 'El archivo supera el máximo de 10 MB.' }); return
    }
    setSubiendo(true)
    try {
      const sid = asegurarSessionId()
      const datos = new FormData()
      datos.append('file', archivo)
      const res = await authFetch(`${API}/explorar/documento?session_id=${encodeURIComponent(sid)}`, {
        method: 'POST',
        body: datos,
      })
      const cuerpo = await res.json().catch(() => ({}))
      if (!res.ok) {
        const detalle = typeof cuerpo?.detail === 'string' ? cuerpo.detail : 'No se pudo subir el documento.'
        setMensaje({ tipo: 'error', texto: detalle })
        return
      }
      setMensaje({ tipo: 'ok', texto: `«${cuerpo.nombre}» indexado (${cuerpo.chunks_indexados} fragmentos). Los perfiles ya pueden usarlo.` })
      const docs = await pedirDocumentos(sid)
      if (docs) setLista({ sid, docs })
    } catch {
      setMensaje({ tipo: 'error', texto: 'No se pudo conectar con el servidor.' })
    } finally {
      setSubiendo(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  return (
    <div className="relative">
      <button
        onClick={() => setAbierto(v => !v)}
        className="text-xs border border-gray-700 text-gray-300 hover:bg-gray-800 px-3 py-1.5 rounded-lg transition"
        aria-expanded={abierto}
      >
        📎 Documentos{documentos.length > 0 ? ` (${documentos.length})` : ''}
      </button>
      {abierto && (
        <div className="absolute right-0 mt-2 w-80 bg-gray-900 border border-gray-700 rounded-xl shadow-2xl p-4 z-50 space-y-3">
          <div>
            <p className="text-sm font-semibold text-white">Documentos de esta exploración</p>
            <p className="text-xs text-gray-400 mt-1 leading-relaxed">
              Sube un estudio, encuesta o informe (PDF o TXT, máx. 10 MB y 20 páginas). Los perfiles lo
              consultarán al responder. No subas datos personales de terceros.
            </p>
          </div>
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.txt,.md,application/pdf,text/plain"
            className="hidden"
            onChange={e => { const f = e.target.files?.[0]; if (f) subir(f) }}
          />
          <button
            onClick={() => inputRef.current?.click()}
            disabled={subiendo}
            className="w-full bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-400 text-white text-sm font-medium py-2 rounded-lg transition"
          >
            {subiendo ? 'Subiendo e indexando…' : 'Subir documento'}
          </button>
          {mensaje && (
            <p className={`text-xs leading-relaxed ${mensaje.tipo === 'ok' ? 'text-green-400' : 'text-red-400'}`} role="status">
              {mensaje.texto}
            </p>
          )}
          {documentos.length > 0 ? (
            <ul className="space-y-1 max-h-40 overflow-y-auto">
              {documentos.map(d => (
                <li key={d} className="text-xs text-gray-300 bg-gray-800/60 rounded px-2 py-1 truncate" title={d}>📄 {d}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-gray-500">Aún no hay documentos en esta exploración.</p>
          )}
        </div>
      )}
    </div>
  )
}
