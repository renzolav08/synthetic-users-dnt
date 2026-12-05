// Verificación de la firma del token del back-end en el servidor de Next
// (proxy.ts y ruta /api/sesion). Usa la misma JWT_SECRET que el back-end,
// configurada como variable de entorno de servidor en Vercel (nunca NEXT_PUBLIC_).
import { jwtVerify } from 'jose'

const EMISOR = 'synthetic-users-dnt'

export async function verificarToken(token: string | undefined | null): Promise<boolean> {
  const secreto = process.env.JWT_SECRET
  if (!token || !secreto) return false
  try {
    await jwtVerify(token, new TextEncoder().encode(secreto), {
      algorithms: ['HS256'],
      issuer: EMISOR,
    })
    return true
  } catch {
    return false
  }
}

export const COOKIE_SESION = 'su_sesion'
