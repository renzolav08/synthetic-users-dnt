'use client'
import { FormEvent, useState } from 'react'
import Link from 'next/link'
import { API } from '@/utils/api'

export default function RecuperarPage() {
  const [email, setEmail] = useState('')
  const [enviado, setEnviado] = useState('')
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(false)

  async function enviar(e: FormEvent) {
    e.preventDefault()
    setCargando(true)
    setError('')
    try {
      const res = await fetch(`${API}/auth/recuperar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail ?? 'No se pudo procesar la solicitud.')
      setEnviado(data.mensaje)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setCargando(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-950 px-4">
      <div className="w-full max-w-sm bg-gray-900 border border-gray-800 rounded-2xl p-6">
        <h1 className="text-white text-xl font-bold mb-1">Recuperar contraseña</h1>
        <p className="text-gray-500 text-sm mb-5">Te enviaremos un enlace de un solo uso que vence en 30 minutos.</p>
        {enviado ? (
          <p className="text-green-400 text-sm">{enviado}</p>
        ) : (
          <form onSubmit={enviar} className="flex flex-col gap-3">
            <input
              type="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="tu@email.com"
              className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500"
            />
            {error && <p className="text-red-400 text-xs">{error}</p>}
            <button disabled={cargando} className="bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 text-white rounded-xl py-3 text-sm font-semibold">
              {cargando ? 'Enviando…' : 'Enviar enlace'}
            </button>
          </form>
        )}
        <Link href="/login" className="block mt-5 text-xs text-gray-500 hover:text-gray-300">← Volver al inicio de sesión</Link>
      </div>
    </div>
  )
}
