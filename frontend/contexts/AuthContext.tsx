'use client'
import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from 'react'
import { useSession, signOut as nextSignOut } from 'next-auth/react'
import { useRouter } from 'next/navigation'
import {
  API, EVENTO_CONSENTIMIENTO, EVENTO_SESION_VENCIDA, apiFetch, apiJson, getToken, setToken,
} from '@/utils/api'

export interface User {
  id: string
  nombre: string
  email: string
  rol: string
  permisos: string[]
  proveedor: string
  consentimiento_vigente: boolean
  version_aviso: string
  image?: string
  cuota_debates_dia?: number | null
  uso_hoy?: { debates: number; llamadas_llm: number }
}

interface AuthContextType {
  user: User | null
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, nombre: string, aceptaPrivacidad: boolean) => Promise<void>
  logout: () => Promise<void>
  refrescar: () => Promise<void>
  puede: (permiso: string) => boolean
  necesitaConsentimiento: boolean
  loading: boolean
}

const AuthContext = createContext<AuthContextType | null>(null)

const ULTIMO_EMAIL_KEY = 'ultimo_email_sesion'

// Solo borra el progreso de exploración/debate si quien entra es una persona
// distinta a la última que usó este navegador (computadora compartida).
function limpiarSiCambioDeUsuario(nuevoEmail: string) {
  const anterior = localStorage.getItem(ULTIMO_EMAIL_KEY)
  if (anterior && anterior !== nuevoEmail) {
    localStorage.removeItem('explorar-session-v2')
    localStorage.removeItem('debate-session-v2')
    localStorage.removeItem('supuestos-session-v2')
  }
  localStorage.setItem(ULTIMO_EMAIL_KEY, nuevoEmail)
}

// Cookie HttpOnly + Secure + SameSite=Strict en el dominio del front-end: la
// pone una ruta del servidor de Next tras verificar la firma del token, y el
// proxy.ts la usa para proteger las páginas (RF-SEG-06).
async function fijarCookieDeSesion(token: string | null) {
  await fetch('/api/sesion', token
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) }
    : { method: 'DELETE' })
}

async function leerError(res: Response, porDefecto: string): Promise<string> {
  try {
    const j = await res.json()
    return typeof j.detail === 'string' ? j.detail : porDefecto
  } catch {
    return porDefecto
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const { data: session, status } = useSession()
  const [user, setUser] = useState<User | null>(null)
  const [cargando, setCargando] = useState(true)
  const [necesitaConsentimiento, setNecesitaConsentimiento] = useState(false)
  const router = useRouter()

  const refrescar = useCallback(async () => {
    if (!getToken()) { setUser(null); return }
    try {
      const yo = await apiJson<User>('/auth/me')
      setUser(prev => ({ ...yo, image: prev?.image }))
      setNecesitaConsentimiento(!yo.consentimiento_vigente)
    } catch {
      setUser(null)
    }
  }, [])

  const iniciarSesionCon = useCallback(async (token: string, email: string) => {
    limpiarSiCambioDeUsuario(email)
    setToken(token)
    await fijarCookieDeSesion(token)
    await refrescar()
  }, [refrescar])

  // Al cargar: token guardado (correo/contraseña)
  useEffect(() => {
    refrescar().finally(() => setCargando(false))
  }, [refrescar])

  // Inicio con Google: NextAuth ya canjeó el id_token por un token del back-end
  const backendToken = (session as any)?.backendToken as string | undefined
  useEffect(() => {
    if (!backendToken || backendToken === getToken()) return
    iniciarSesionCon(backendToken, session?.user?.email ?? '').then(() => {
      setUser(u => (u ? { ...u, image: session?.user?.image ?? undefined } : u))
    })
  }, [backendToken, session?.user?.email, session?.user?.image, iniciarSesionCon])

  const limpiarLocal = useCallback(async () => {
    setToken(null)
    setUser(null)
    await fijarCookieDeSesion(null)
  }, [])

  const logout = useCallback(async () => {
    try { await apiFetch('/auth/logout', { method: 'POST' }) } catch { /* el token ya podía estar vencido */ }
    await limpiarLocal()
    if (session) await nextSignOut({ callbackUrl: '/login' })
    else router.push('/login')
  }, [limpiarLocal, router, session])

  // Eventos globales del cliente de API
  useEffect(() => {
    const vencida = async () => {
      await limpiarLocal()
      if (session) await nextSignOut({ callbackUrl: '/login' })
      else router.push('/login')
    }
    const consentimiento = () => setNecesitaConsentimiento(true)
    window.addEventListener(EVENTO_SESION_VENCIDA, vencida)
    window.addEventListener(EVENTO_CONSENTIMIENTO, consentimiento)
    return () => {
      window.removeEventListener(EVENTO_SESION_VENCIDA, vencida)
      window.removeEventListener(EVENTO_CONSENTIMIENTO, consentimiento)
    }
  }, [limpiarLocal, router, session])

  const login = async (email: string, password: string) => {
    const form = new URLSearchParams()
    form.append('username', email)
    form.append('password', password)
    const res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: form.toString(),
    })
    if (!res.ok) throw new Error(await leerError(res, 'Error al iniciar sesión'))
    const data = await res.json()
    await iniciarSesionCon(data.access_token, data.email)
    router.push('/app')
  }

  const register = async (email: string, password: string, nombre: string, aceptaPrivacidad: boolean) => {
    const res = await fetch(`${API}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, nombre, acepta_privacidad: aceptaPrivacidad }),
    })
    if (!res.ok) throw new Error(await leerError(res, 'Error al crear la cuenta'))
    const data = await res.json()
    await iniciarSesionCon(data.access_token, data.email)
    router.push('/app')
  }

  const puede = useCallback((permiso: string) => !!user?.permisos?.includes(permiso), [user])

  const loading = cargando || status === 'loading' || (!!backendToken && !user)

  return (
    <AuthContext.Provider value={{
      user, login, register, logout, refrescar, puede, necesitaConsentimiento, loading,
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth debe usarse dentro de AuthProvider')
  return ctx
}
