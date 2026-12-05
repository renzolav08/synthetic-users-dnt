// Next 16: "proxy" reemplaza a "middleware" (misma función, corre en Node.js).
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'
import { getToken } from 'next-auth/jwt'
import { COOKIE_SESION, verificarToken } from '@/utils/jwt'

// Páginas y rutas accesibles sin sesión (rol VISITANTE)
const PUBLICAS_EXACTAS = ['/', '/privacidad']
const PUBLICAS_PREFIJO = ['/login', '/recuperar', '/restablecer', '/api/auth', '/api/sesion']

export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl

  if (PUBLICAS_EXACTAS.includes(pathname) || PUBLICAS_PREFIJO.some(p => pathname.startsWith(p))) {
    return NextResponse.next()
  }

  // Sesión de Google (NextAuth) con token del back-end ya canjeado
  const nextAuthToken = await getToken({ req: request, secret: process.env.NEXTAUTH_SECRET })
  if (nextAuthToken && (nextAuthToken as any).backendToken &&
      await verificarToken((nextAuthToken as any).backendToken)) {
    return NextResponse.next()
  }

  // Sesión por correo y contraseña: se verifica la FIRMA, no solo que la cookie exista
  if (await verificarToken(request.cookies.get(COOKIE_SESION)?.value)) {
    return NextResponse.next()
  }

  const url = new URL('/login', request.url)
  const res = NextResponse.redirect(url)
  res.cookies.set(COOKIE_SESION, '', { path: '/', maxAge: 0 })
  return res
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico|.*\\..*).*)'],
}
