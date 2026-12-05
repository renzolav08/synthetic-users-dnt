'use client'
import { useState } from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useAuth } from '@/contexts/AuthContext'
import { postJson } from '@/utils/api'

// RF-SEG-09: nadie usa el sistema sin aceptar la versión vigente del aviso de
// privacidad. Aparece tras entrar con Google por primera vez o cuando el aviso cambia.
export default function ConsentimientoModal() {
  const { user, necesitaConsentimiento, refrescar, logout } = useAuth()
  const pathname = usePathname()
  const [acepta, setAcepta] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState('')

  if (!user || !necesitaConsentimiento || pathname === '/privacidad') return null

  async function aceptar() {
    setEnviando(true)
    setError('')
    try {
      await postJson('/privacidad/consentimiento', { version: user!.version_aviso, acepta: true })
      await refrescar()
    } catch (e: any) {
      setError(e.message ?? 'No se pudo registrar tu consentimiento.')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[100] bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-gray-900 border border-gray-700 rounded-2xl p-6 shadow-2xl">
        <h2 className="text-white text-lg font-semibold mb-1">Antes de continuar</h2>
        <p className="text-gray-400 text-xs mb-4">Aviso de privacidad · versión {user.version_aviso}</p>
        <div className="text-sm text-gray-300 space-y-2 max-h-72 overflow-y-auto pr-1">
          <p>
            Synthetic Users DNT trata tu <b>nombre, correo, las ideas de negocio que escribas, tus conversaciones
            y los documentos que subas</b> para que puedas explorar y evaluar tu idea con usuarios sintéticos.
          </p>
          <p>
            Para generar las respuestas, tu idea y tus mensajes se envían a proveedores de inteligencia artificial
            ubicados <b>fuera del Perú</b> (DeepSeek en China; OpenAI, Groq, Tavily y Simli en Estados Unidos).
            No pedimos ni debes escribir datos sensibles (salud, DNI, datos bancarios).
          </p>
          <p>
            Tus sesiones se guardan 12 meses y luego se anonimizan. Puedes descargar, corregir o eliminar tus datos
            cuando quieras desde <b>Mi cuenta</b>.
          </p>
          <p>
            Lee el aviso completo en{' '}
            <Link href="/privacidad" target="_blank" className="text-blue-400 underline underline-offset-2">
              /privacidad
            </Link>.
          </p>
        </div>
        <label className="flex items-start gap-2 mt-4 text-sm text-gray-300 cursor-pointer">
          <input type="checkbox" checked={acepta} onChange={e => setAcepta(e.target.checked)} className="mt-1 accent-blue-600" />
          Leí el aviso de privacidad y acepto el tratamiento de mis datos, incluida la transferencia a los
          proveedores indicados.
        </label>
        {error && <p className="text-red-400 text-xs mt-2">{error}</p>}
        <div className="flex justify-end gap-2 mt-5">
          <button onClick={logout} className="px-4 py-2 text-sm text-gray-400 hover:text-white transition">
            No acepto, salir
          </button>
          <button
            onClick={aceptar}
            disabled={!acepta || enviando}
            className="px-4 py-2 text-sm rounded-xl bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-500 text-white font-medium transition"
          >
            {enviando ? 'Guardando…' : 'Aceptar y continuar'}
          </button>
        </div>
      </div>
    </div>
  )
}
