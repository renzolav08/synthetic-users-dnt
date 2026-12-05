const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api'
const API_ORIGIN = new URL(API_URL).origin
const DEV = process.env.NODE_ENV !== 'production'
const SIMLI_CLIENTE = './node_modules/simli-client/dist/client.js'

// RNF-SEG-05: cabeceras de seguridad del front-end.
// connect-src: back-end, Simli/LiveKit (WebRTC) e ipapi (detección de país).
const CSP = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${DEV ? " 'unsafe-eval'" : ''}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https:",
  "media-src 'self' data: blob: https:",
  "font-src 'self' data:",
  `connect-src 'self' ${API_ORIGIN} https://api.simli.ai wss://api.simli.ai https://*.simli.ai wss://*.simli.ai https://*.livekit.cloud wss://*.livekit.cloud https://ipapi.co${DEV ? ' ws://localhost:*' : ''}`,
  "worker-src 'self' blob:",
  "frame-src 'none'",
  "frame-ancestors 'none'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self' https://accounts.google.com",
].join('; ')

const CABECERAS = [
  { key: 'Content-Security-Policy', value: CSP },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=(self)' },
  { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' },
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin-allow-popups' },
]

/** @type {import('next').NextConfig} */
const nextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: '/:path*', headers: CABECERAS }]
  },
  // Los tipos se validan aparte con `tsc --noEmit` (en CI); el build también falla si hay errores.
  typescript: {
    ignoreBuildErrors: false,
  },
  // simli-client 3.0.2 trae un bug de mayúsculas: su index.js hace require('./Client')
  // pero el archivo es client.js, y en Linux (Vercel) no lo encuentra. Se apunta el
  // paquete directamente al archivo real, con Turbopack (bundler por defecto en Next 16).
  turbopack: {
    resolveAlias: { 'simli-client': SIMLI_CLIENTE },
  },
  async redirects() {
    return [
      {
        source: '/supuestos',
        destination: '/explorar',
        permanent: false,
      },
    ]
  },
}

export default nextConfig
