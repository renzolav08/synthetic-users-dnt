'use client'
import { FormEvent, useEffect, useState } from 'react'
import Link from 'next/link'
import { useAuth } from '@/contexts/AuthContext'
import { apiJson, descargar, postJson, setToken } from '@/utils/api'

// Derechos ARCO (Ley N.º 29733, RF-SEG-10): acceso, rectificación, cancelación y oposición.
export default function CuentaPage() {
  const { user, refrescar, logout } = useAuth()
  const [nombre, setNombre] = useState('')
  const [msg, setMsg] = useState<{ tipo: 'ok' | 'error'; texto: string } | null>(null)

  useEffect(() => { if (user) setNombre(user.nombre) }, [user])

  if (!user) return <div className="p-8 text-gray-500 text-sm">Cargando…</div>

  const aviso = (tipo: 'ok' | 'error', texto: string) => setMsg({ tipo, texto })

  async function rectificar(e: FormEvent) {
    e.preventDefault()
    try {
      await apiJson('/cuenta', { method: 'PATCH', body: JSON.stringify({ nombre }) })
      await refrescar()
      aviso('ok', 'Nombre actualizado.')
    } catch (err: any) { aviso('error', err.message) }
  }

  async function exportar() {
    try { await descargar('/cuenta/exportar', 'mis-datos.json') }
    catch (err: any) { aviso('error', err.message) }
  }

  return (
    <div className="max-w-2xl mx-auto px-6 py-10 text-gray-300">
      <h1 className="text-white text-2xl font-bold">Mi cuenta y privacidad</h1>
      <p className="text-sm text-gray-500 mt-1">
        {user.email} · rol <b className="text-gray-300">{user.rol.replace(/_/g, ' ')}</b>
        {user.cuota_debates_dia != null && (
          <> · {user.uso_hoy?.debates ?? 0}/{user.cuota_debates_dia} debates hoy</>
        )}
      </p>

      {msg && (
        <p className={`mt-4 text-sm ${msg.tipo === 'ok' ? 'text-green-400' : 'text-red-400'}`}>{msg.texto}</p>
      )}

      <Tarjeta titulo="Acceso a tus datos" texto="Descarga en JSON todo lo que el sistema guarda sobre ti: cuenta, debates, encuestas, sesiones y documentos.">
        <button onClick={exportar} className="btn-sec">Descargar mis datos</button>
      </Tarjeta>

      <Tarjeta titulo="Rectificación" texto="Corrige el nombre asociado a tu cuenta.">
        <form onSubmit={rectificar} className="flex gap-2">
          <input value={nombre} onChange={e => setNombre(e.target.value)} maxLength={80}
            className="flex-1 bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500" />
          <button className="btn-sec">Guardar</button>
        </form>
      </Tarjeta>

      {user.proveedor === 'password' && <CambiarPassword aviso={aviso} />}

      <Tarjeta titulo="Consentimiento" texto={`Aceptaste el aviso de privacidad versión ${user.version_aviso}.`}>
        <Link href="/privacidad" className="text-blue-400 text-sm underline underline-offset-2">Ver aviso de privacidad</Link>
      </Tarjeta>

      <EliminarCuenta proveedor={user.proveedor} email={user.email} aviso={aviso} alTerminar={async () => {
        setToken(null)
        await logout()
      }} />

      <style jsx global>{`
        .btn-sec { background:#1f2937; border:1px solid #374151; color:#e5e7eb; border-radius:0.75rem; padding:0.5rem 0.9rem; font-size:0.875rem; }
        .btn-sec:hover { background:#374151; }
      `}</style>
    </div>
  )
}

function Tarjeta({ titulo, texto, children }: { titulo: string; texto: string; children: React.ReactNode }) {
  return (
    <section className="mt-6 bg-gray-900 border border-gray-800 rounded-2xl p-5">
      <h2 className="text-white font-semibold">{titulo}</h2>
      <p className="text-xs text-gray-500 mt-1 mb-3">{texto}</p>
      {children}
    </section>
  )
}

function CambiarPassword({ aviso }: { aviso: (t: 'ok' | 'error', m: string) => void }) {
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  async function enviar(e: FormEvent) {
    e.preventDefault()
    try {
      await postJson('/cuenta/cambiar-password', { actual, nueva })
      setActual(''); setNueva('')
      aviso('ok', 'Contraseña actualizada.')
    } catch (err: any) { aviso('error', err.message) }
  }
  return (
    <Tarjeta titulo="Cambiar contraseña" texto="Mínimo 8 caracteres, con mayúscula, minúscula y número, sin espacios.">
      <form onSubmit={enviar} className="flex flex-col sm:flex-row gap-2">
        <input type="password" placeholder="Contraseña actual" value={actual} onChange={e => setActual(e.target.value)} required
          className="flex-1 bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500" />
        <input type="password" placeholder="Nueva contraseña" value={nueva} onChange={e => setNueva(e.target.value)} required
          className="flex-1 bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500" />
        <button className="btn-sec">Cambiar</button>
      </form>
    </Tarjeta>
  )
}

function EliminarCuenta({ proveedor, email, aviso, alTerminar }: {
  proveedor: string; email: string; aviso: (t: 'ok' | 'error', m: string) => void; alTerminar: () => Promise<void>
}) {
  const [abierto, setAbierto] = useState(false)
  const [confirmacion, setConfirmacion] = useState('')
  const [password, setPassword] = useState('')
  const [borrando, setBorrando] = useState(false)

  async function eliminar() {
    setBorrando(true)
    try {
      await apiJson('/cuenta', { method: 'DELETE', body: JSON.stringify({ confirmacion, password }) })
      // Se borra también el progreso guardado en este navegador
      for (const k of ['explorar-session-v2', 'debate-session-v2', 'supuestos-session-v2', `historial-${email}`]) {
        localStorage.removeItem(k)
      }
      await alTerminar()
    } catch (err: any) {
      aviso('error', err.message)
      setBorrando(false)
    }
  }

  return (
    <section className="mt-6 border border-red-900/60 rounded-2xl p-5">
      <h2 className="text-red-300 font-semibold">Eliminar mi cuenta (cancelación)</h2>
      <p className="text-xs text-gray-500 mt-1 mb-3">
        Borra de forma permanente tu cuenta, tus debates, encuestas, documentos y memoria vectorial. No se puede deshacer.
      </p>
      {!abierto ? (
        <button onClick={() => setAbierto(true)} className="text-sm text-red-300 border border-red-800 rounded-xl px-3 py-2 hover:bg-red-950">
          Eliminar cuenta…
        </button>
      ) : (
        <div className="flex flex-col gap-2">
          <input placeholder="Escribe ELIMINAR" value={confirmacion} onChange={e => setConfirmacion(e.target.value)}
            className="bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 text-sm text-white" />
          {proveedor === 'password' && (
            <input type="password" placeholder="Tu contraseña" value={password} onChange={e => setPassword(e.target.value)}
              className="bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 text-sm text-white" />
          )}
          <div className="flex gap-2">
            <button onClick={() => setAbierto(false)} className="btn-sec">Cancelar</button>
            <button onClick={eliminar} disabled={confirmacion !== 'ELIMINAR' || borrando}
              className="text-sm rounded-xl px-3 py-2 bg-red-700 hover:bg-red-600 disabled:bg-gray-700 disabled:text-gray-500 text-white">
              {borrando ? 'Eliminando…' : 'Eliminar definitivamente'}
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
