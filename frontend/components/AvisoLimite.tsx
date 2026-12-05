'use client'
import { useEffect, useState } from 'react'
import { EVENTO_LIMITE } from '@/utils/api'

// Muestra el mensaje del servidor cuando se supera una cuota o el límite por minuto (429).
export default function AvisoLimite() {
  const [mensaje, setMensaje] = useState<string | null>(null)

  useEffect(() => {
    let t: ReturnType<typeof setTimeout>
    const onLimite = (e: Event) => {
      setMensaje((e as CustomEvent<string>).detail)
      clearTimeout(t)
      t = setTimeout(() => setMensaje(null), 8000)
    }
    window.addEventListener(EVENTO_LIMITE, onLimite)
    return () => { window.removeEventListener(EVENTO_LIMITE, onLimite); clearTimeout(t) }
  }, [])

  if (!mensaje) return null
  return (
    <div role="alert" className="fixed bottom-4 right-4 z-[90] max-w-sm rounded-xl border border-red-800 bg-red-950/90 px-4 py-3 text-sm text-red-100 shadow-xl">
      <div className="flex items-start gap-3">
        <span className="flex-1">{mensaje}</span>
        <button onClick={() => setMensaje(null)} className="text-red-300 hover:text-white" aria-label="Cerrar">✕</button>
      </div>
    </div>
  )
}
