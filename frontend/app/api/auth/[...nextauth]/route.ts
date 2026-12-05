import NextAuth from 'next-auth'
import GoogleProvider from 'next-auth/providers/google'

const API = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api'

// Al iniciar con Google, el servidor de Next canjea el id_token de Google por
// un token propio del back-end (que verifica el id_token con Google). Así las
// cuentas de Google también tienen rol, cuota y aislamiento de datos.
async function canjearConBackend(idToken: string): Promise<string | null> {
  try {
    const res = await fetch(`${API}/auth/google`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id_token: idToken }),
      cache: 'no-store',
    })
    if (!res.ok) return null
    const data = await res.json()
    return data.access_token ?? null
  } catch {
    return null
  }
}

const handler = NextAuth({
  providers: [
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID!,
      clientSecret: process.env.GOOGLE_CLIENT_SECRET!,
    }),
  ],
  session: { strategy: 'jwt', maxAge: 8 * 3600 },
  callbacks: {
    async signIn({ user, account }) {
      return !!user.email && !!account?.id_token
    },
    async jwt({ token, account }) {
      if (account?.id_token) {
        token.backendToken = await canjearConBackend(account.id_token)
      }
      return token
    },
    async session({ session, token }) {
      ;(session as any).backendToken = token.backendToken ?? null
      return session
    },
  },
  pages: {
    signIn: '/login',
    error: '/login',
  },
})

export { handler as GET, handler as POST }
