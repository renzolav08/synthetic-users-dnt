import { NextRequest, NextResponse } from 'next/server'
import { COOKIE_SESION, verificarToken } from '@/utils/jwt'

// RF-SEG-06: la cookie que protege las páginas es HttpOnly (no la lee JavaScript),
// Secure en producción y SameSite=Strict. Solo se emite si la firma del token es válida.
export async function POST(req: NextRequest) {
  let token: string | undefined
  try {
    token = (await req.json())?.token
  } catch {
    return NextResponse.json({ ok: false }, { status: 400 })
  }
  if (!(await verificarToken(token))) {
    return NextResponse.json({ ok: false }, { status: 401 })
  }
  const res = NextResponse.json({ ok: true })
  res.cookies.set(COOKIE_SESION, token!, {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
    path: '/',
    maxAge: 8 * 3600,
  })
  return res
}

export async function DELETE() {
  const res = NextResponse.json({ ok: true })
  res.cookies.set(COOKIE_SESION, '', { httpOnly: true, path: '/', maxAge: 0, sameSite: 'strict' })
  return res
}
