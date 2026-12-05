// Cliente único para hablar con el back-end.
// - Adjunta el token de sesión en la cabecera Authorization (RF-SEG-03).
// - 401: la sesión venció o fue revocada → cierra sesión y vuelve al login.
// - 428: falta aceptar el aviso de privacidad vigente → abre el modal de consentimiento.
// - 429: muestra el mensaje del servidor (cuota o límite por minuto).

export const API = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api'

const CLAVE_TOKEN = 'auth_token'

let tokenEnMemoria: string | null = null

export function setToken(token: string | null) {
  tokenEnMemoria = token
  if (typeof window === 'undefined') return
  if (token) localStorage.setItem(CLAVE_TOKEN, token)
  else localStorage.removeItem(CLAVE_TOKEN)
}

export function getToken(): string | null {
  if (tokenEnMemoria) return tokenEnMemoria
  if (typeof window === 'undefined') return null
  tokenEnMemoria = localStorage.getItem(CLAVE_TOKEN)
  return tokenEnMemoria
}

export class ApiError extends Error {
  status: number
  detalle: unknown
  constructor(status: number, mensaje: string, detalle?: unknown) {
    super(mensaje)
    this.status = status
    this.detalle = detalle
  }
}

export const EVENTO_SESION_VENCIDA = 'su:sesion-vencida'
export const EVENTO_CONSENTIMIENTO = 'su:consentimiento-requerido'

function mensajeDe(cuerpo: any, status: number): string {
  const d = cuerpo?.detail
  if (typeof d === 'string') return d
  if (d && typeof d === 'object' && typeof d.mensaje === 'string') return d.mensaje
  if (status === 429) return 'Hiciste demasiadas solicitudes. Espera un momento.'
  if (status === 401) return 'Tu sesión venció. Vuelve a iniciar sesión.'
  if (status === 403) return 'Tu rol no tiene permiso para esta acción.'
  return 'Ocurrió un error. Intenta de nuevo.'
}

/**
 * Igual que fetch(url, init) —devuelve la Response sea cual sea el estado—,
 * pero agrega el token y avisa a la app si la sesión venció (401), si falta
 * el consentimiento (428) o si se superó un límite (429).
 */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(url, { ...init, headers })
  if (typeof window !== 'undefined' && !res.ok) {
    if (res.status === 401 && token) window.dispatchEvent(new Event(EVENTO_SESION_VENCIDA))
    if (res.status === 428) window.dispatchEvent(new Event(EVENTO_CONSENTIMIENTO))
    if (res.status === 429) {
      try {
        const cuerpo = await res.clone().json()
        window.dispatchEvent(new CustomEvent(EVENTO_LIMITE, { detail: mensajeDe(cuerpo, 429) }))
      } catch { /* sin cuerpo */ }
    }
  }
  return res
}

export const EVENTO_LIMITE = 'su:limite'

/**
 * fetch con token. `ruta` empieza con "/" (p. ej. "/supuestos").
 * Devuelve la Response si es 2xx; si no, lanza ApiError (y dispara los eventos globales).
 */
export async function apiFetch(ruta: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && typeof init.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(`${API}${ruta}`, { ...init, headers })
  if (res.ok) return res

  let cuerpo: any = null
  try { cuerpo = await res.clone().json() } catch { /* sin cuerpo JSON */ }
  if (typeof window !== 'undefined') {
    if (res.status === 401 && token) window.dispatchEvent(new Event(EVENTO_SESION_VENCIDA))
    if (res.status === 428) window.dispatchEvent(new Event(EVENTO_CONSENTIMIENTO))
  }
  throw new ApiError(res.status, mensajeDe(cuerpo, res.status), cuerpo?.detail)
}

export async function apiJson<T = any>(ruta: string, init: RequestInit = {}): Promise<T> {
  const res = await apiFetch(ruta, init)
  return res.json() as Promise<T>
}

export function postJson<T = any>(ruta: string, cuerpo: unknown, init: RequestInit = {}): Promise<T> {
  return apiJson<T>(ruta, { ...init, method: 'POST', body: JSON.stringify(cuerpo) })
}

/** Descarga un archivo protegido (exportar datos, CSV, respaldo). */
export async function descargar(ruta: string, nombrePorDefecto: string) {
  const res = await apiFetch(ruta)
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') ?? ''
  const nombre = /filename="([^"]+)"/.exec(cd)?.[1] ?? nombrePorDefecto
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = nombre
  a.click()
  URL.revokeObjectURL(url)
}

/** Token temporal de Simli emitido por el back-end (la clave de Simli nunca llega al navegador). */
export async function sesionSimli(faceId: string, maxSessionLength = 600, maxIdleTime = 120) {
  return postJson<{ session_token: string; ice_servers: RTCIceServer[] }>(
    '/simli/sesion', { faceId, maxSessionLength, maxIdleTime },
  )
}
