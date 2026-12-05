'use client'
import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import { apiJson, descargar } from '@/utils/api'

// Panel administrativo (RF-SEG-15). Cada pestaña aparece solo si el rol tiene el
// permiso; el back-end vuelve a validarlo en cada petición.
type Pestana = 'usuarios' | 'consumo' | 'reportes' | 'auditoria'

const ROLES = ['ADMIN', 'COORDINADOR', 'AUDITOR', 'EMPRENDEDOR_DNT', 'MENTOR', 'EMPRENDEDOR_EXTERNO']

export default function AdminPage() {
  const { user, puede } = useAuth()
  const disponibles: { id: Pestana; label: string; permiso: string }[] = [
    { id: 'usuarios', label: 'Usuarios y roles', permiso: 'vincular_dnt' },
    { id: 'consumo', label: 'Consumo y costos', permiso: 'panel_consumo' },
    { id: 'reportes', label: 'Reportes DNT', permiso: 'panel_agregado' },
    { id: 'auditoria', label: 'Auditoría', permiso: 'ver_auditoria' },
  ].filter(p => puede(p.permiso)) as any
  const [pestana, setPestana] = useState<Pestana | null>(null)

  useEffect(() => {
    if (!pestana && disponibles.length) setPestana(disponibles[0].id)
  }, [disponibles, pestana])

  if (!user) return <div className="p-8 text-gray-500 text-sm">Cargando…</div>
  if (!disponibles.length) return <div className="p-8 text-gray-400 text-sm">Tu rol no tiene acceso a la administración.</div>

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 text-gray-300">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <h1 className="text-white text-2xl font-bold">Administración</h1>
        {puede('respaldos') && (
          <button onClick={() => descargar('/admin/respaldo', 'respaldo.json.gz')}
            className="text-sm bg-gray-800 border border-gray-700 rounded-xl px-3 py-2 hover:bg-gray-700">
            Descargar respaldo
          </button>
        )}
      </div>
      <div className="flex gap-1 mt-5 border-b border-gray-800">
        {disponibles.map(p => (
          <button key={p.id} onClick={() => setPestana(p.id)}
            className={`px-4 py-2 text-sm rounded-t-lg ${pestana === p.id ? 'bg-gray-800 text-white' : 'text-gray-500 hover:text-gray-300'}`}>
            {p.label}
          </button>
        ))}
      </div>
      <div className="mt-5">
        {pestana === 'usuarios' && <Usuarios esAdmin={user.rol === 'ADMIN'} miId={user.id} />}
        {pestana === 'consumo' && <Consumo />}
        {pestana === 'reportes' && <Reportes />}
        {pestana === 'auditoria' && <Auditoria />}
      </div>
    </div>
  )
}

function useCarga<T>(ruta: string) {
  const [datos, setDatos] = useState<T | null>(null)
  const [error, setError] = useState('')
  const recargar = useCallback(() => {
    apiJson<T>(ruta).then(setDatos).catch(e => setError(e.message))
  }, [ruta])
  useEffect(() => { recargar() }, [recargar])
  return { datos, error, recargar }
}

function Tabla({ cabeceras, filas }: { cabeceras: string[]; filas: React.ReactNode[][] }) {
  return (
    <div className="overflow-x-auto border border-gray-800 rounded-xl">
      <table className="w-full text-xs">
        <thead className="bg-gray-900 text-gray-400">
          <tr>{cabeceras.map(c => <th key={c} className="text-left font-medium p-2 whitespace-nowrap">{c}</th>)}</tr>
        </thead>
        <tbody>
          {filas.map((f, i) => (
            <tr key={i} className="border-t border-gray-800">{f.map((c, j) => <td key={j} className="p-2 align-top">{c}</td>)}</tr>
          ))}
          {!filas.length && <tr><td className="p-3 text-gray-600" colSpan={cabeceras.length}>Sin registros.</td></tr>}
        </tbody>
      </table>
    </div>
  )
}

const fecha = (iso?: string) => (iso ? new Date(iso).toLocaleString('es-PE') : '')

function Usuarios({ esAdmin, miId }: { esAdmin: boolean; miId: string }) {
  const { datos, error, recargar } = useCarga<{ usuarios: any[] }>('/admin/usuarios')
  const [msg, setMsg] = useState('')

  async function cambiar(id: string, cambios: Record<string, unknown>) {
    setMsg('')
    try {
      await apiJson(`/admin/usuarios/${id}`, { method: 'PATCH', body: JSON.stringify(cambios) })
      setMsg('Cambio guardado y registrado en auditoría.')
      recargar()
    } catch (e: any) { setMsg(e.message) }
  }

  if (error) return <p className="text-red-400 text-sm">{error}</p>
  if (!datos) return <p className="text-gray-500 text-sm">Cargando…</p>
  const rolesPosibles = esAdmin ? ROLES : ['EMPRENDEDOR_EXTERNO', 'EMPRENDEDOR_DNT']

  return (
    <>
      {msg && <p className="text-sm text-blue-300 mb-3">{msg}</p>}
      {!esAdmin && <p className="text-xs text-gray-500 mb-3">Como coordinador puedes vincular o desvincular emprendedores de DNT.</p>}
      <Tabla
        cabeceras={esAdmin ? ['Correo', 'Nombre', 'Rol', 'Estado', 'Cuota/día', 'Acceso', 'Alta'] : ['Correo', 'Nombre', 'Rol', 'Alta']}
        filas={datos.usuarios.map(u => {
          const selector = (
            <select value={u.rol} disabled={u.id === miId}
              onChange={e => cambiar(u.id, { rol: e.target.value })}
              className="bg-gray-800 border border-gray-700 rounded px-1 py-0.5">
              {rolesPosibles.map(r => <option key={r} value={r}>{r}</option>)}
            </select>
          )
          if (!esAdmin) return [u.email, u.nombre, selector, fecha(u.created_at)]
          const bloqueado = u.bloqueado_hasta && new Date(u.bloqueado_hasta) > new Date()
          return [
            u.email, u.nombre, selector,
            <button key="a" disabled={u.id === miId} onClick={() => cambiar(u.id, { activo: !u.activo })}
              className={u.activo ? 'text-green-400' : 'text-red-400'}>{u.activo ? 'activo' : 'desactivado'}</button>,
            <input key="c" type="number" min={0} max={1000} defaultValue={u.cuota_diaria ?? ''} placeholder="por rol"
              onBlur={e => e.target.value !== String(u.cuota_diaria ?? '') && e.target.value !== '' &&
                cambiar(u.id, { cuota_diaria: Number(e.target.value) })}
              className="w-20 bg-gray-800 border border-gray-700 rounded px-1 py-0.5" />,
            bloqueado
              ? <button key="b" onClick={() => cambiar(u.id, { desbloquear: true })} className="text-amber-400">desbloquear</button>
              : <span key="b" className="text-gray-600">normal</span>,
            fecha(u.created_at),
          ]
        })}
      />
    </>
  )
}

function Consumo() {
  const { datos, error } = useCarga<{ por_usuario: any[]; por_sesion: any[]; total_usd: number }>('/admin/consumo')
  if (error) return <p className="text-red-400 text-sm">{error}</p>
  if (!datos) return <p className="text-gray-500 text-sm">Cargando…</p>
  return (
    <>
      <p className="text-sm mb-3">Costo total estimado: <b className="text-white">US$ {datos.total_usd.toFixed(4)}</b></p>
      <Tabla cabeceras={['Usuario', 'Rol', 'Debates', 'Tokens entrada', 'Tokens salida', 'US$']}
        filas={datos.por_usuario.map(u => [u.email, u.rol, u.debates, u.tokens_in, u.tokens_out, Number(u.costo_usd).toFixed(4)])} />
      <h3 className="text-white font-semibold mt-6 mb-2 text-sm">Últimas sesiones</h3>
      <Tabla cabeceras={['Sesión', 'Veredicto', 'Tokens', 'US$', 'Fecha']}
        filas={datos.por_sesion.map(s => [s.id.slice(0, 8), s.veredicto ?? '—', `${s.tokens_in}/${s.tokens_out}`,
          Number(s.costo_usd).toFixed(4), fecha(s.created_at)])} />
    </>
  )
}

function Reportes() {
  const { datos, error } = useCarga<any>('/admin/reportes')
  if (error) return <p className="text-red-400 text-sm">{error}</p>
  if (!datos) return <p className="text-gray-500 text-sm">Cargando…</p>
  const e = datos.encuestas ?? {}
  const n = (v: any) => (v == null ? '—' : Number(v).toFixed(2))
  return (
    <>
      <p className="text-xs text-gray-500 mb-3">Datos agregados de los equipos de DNT, sin ideas ni datos personales.</p>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5">
        {[['Equipos DNT', datos.equipos], ['Encuestas', e.respuestas ?? 0], ['Utilidad (1-5)', n(e.utilidad)],
          ['Intención de reuso', n(e.reuso)]].map(([k, v]) => (
          <div key={k as string} className="bg-gray-900 border border-gray-800 rounded-xl p-3">
            <p className="text-[11px] text-gray-500">{k}</p><p className="text-white text-xl font-semibold">{v as any}</p>
          </div>
        ))}
      </div>
      <Tabla cabeceras={['Veredicto', 'Debates', 'Confianza media']}
        filas={(datos.veredictos ?? []).map((v: any) => [v.veredicto ?? '—', v.total, n(v.confianza_media)])} />
    </>
  )
}

function Auditoria() {
  const [evento, setEvento] = useState('')
  const { datos, error } = useCarga<{ eventos: any[] }>(`/admin/auditoria?limit=300${evento ? `&evento=${encodeURIComponent(evento)}` : ''}`)
  if (error) return <p className="text-red-400 text-sm">{error}</p>
  return (
    <>
      <select value={evento} onChange={e => setEvento(e.target.value)}
        className="mb-3 bg-gray-800 border border-gray-700 rounded-lg px-2 py-1 text-sm">
        <option value="">Todos los eventos</option>
        {['login', 'cuenta_bloqueada', 'ip_bloqueada', 'acceso_denegado', 'acceso_sin_token', 'token_invalido',
          'idor_bloqueado', 'limite_excedido', 'cuota_debates_excedida', 'posible_prompt_injection',
          'admin_cambio_usuario', 'arco_cancelacion', 'arco_acceso_exportar', 'consentimiento', 'respaldo_descargado']
          .map(e => <option key={e} value={e}>{e}</option>)}
      </select>
      {!datos ? <p className="text-gray-500 text-sm">Cargando…</p> : (
        <Tabla cabeceras={['Fecha', 'Evento', 'Resultado', 'Usuario', 'IP', 'Recurso', 'Detalle']}
          filas={datos.eventos.map(ev => [fecha(ev.ts), ev.evento, ev.resultado, (ev.user_id ?? '').slice(0, 8),
            ev.ip ?? '', ev.recurso ?? '', ev.detalle ?? ''])} />
      )}
    </>
  )
}
