'use client'
import { FormEvent, Suspense, useState } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { API } from '@/utils/api'

function Formulario() {
  const token = useSearchParams().get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [listo, setListo] = useState(false)
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(false)

  async function enviar(e: FormEvent) {
    e.preventDefault()
    if (password !== confirm) { setError('Las contraseñas no coinciden.'); return }
    setCargando(true)
    setError('')
    try {
      const res = await fetch(`${API}/auth/restablecer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, password }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'No se pudo cambiar la contraseña.')
      setListo(true)
      // El token del enlace ya no sirve; se limpia de la barra de direcciones
      window.history.replaceState(null, '', '/restablecer')
    } catch (err: any) {
      setError(err.message)
    } finally {
      setCargando(false)
    }
  }

  if (!token && !listo) {
    return <p className="text-red-400 text-sm">El enlace no es válido. Solicita uno nuevo.</p>
  }
  if (listo) {
    return (
      <div>
        <p className="text-green-400 text-sm mb-4">Tu contraseña se cambió correctamente.</p>
        <Link href="/login" className="text-blue-400 text-sm underline">Iniciar sesión</Link>
      </div>
    )
  }
  return (
    <form onSubmit={enviar} className="flex flex-col gap-3">
      <input type="password" required value={password} onChange={e => setPassword(e.target.value)}
        placeholder="Nueva contraseña"
        className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500" />
      <input type="password" required value={confirm} onChange={e => setConfirm(e.target.value)}
        placeholder="Repite la contraseña"
        className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500" />
      <p className="text-[11px] text-gray-500">Mínimo 8 caracteres, con mayúscula, minúscula y número, sin espacios.</p>
      {error && <p className="text-red-400 text-xs">{error}</p>}
      <button disabled={cargando} className="bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 text-white rounded-xl py-3 text-sm font-semibold">
        {cargando ? 'Guardando…' : 'Cambiar contraseña'}
      </button>
    </form>
  )
}

export default function RestablecerPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-950 px-4">
      <div className="w-full max-w-sm bg-gray-900 border border-gray-800 rounded-2xl p-6">
        <h1 className="text-white text-xl font-bold mb-5">Nueva contraseña</h1>
        <Suspense fallback={null}><Formulario /></Suspense>
      </div>
    </div>
  )
}
