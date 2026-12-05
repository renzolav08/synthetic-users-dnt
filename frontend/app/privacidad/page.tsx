import Link from 'next/link'

export const metadata = { title: 'Aviso de privacidad · Synthetic Users DNT' }

const VERSION = process.env.NEXT_PUBLIC_VERSION_AVISO ?? '1.0-2026-12'

const PROVEEDORES = [
  ['DeepSeek', 'China', 'Genera las respuestas de los perfiles, el debate y la síntesis'],
  ['OpenAI', 'Estados Unidos', 'Embeddings para la memoria y los documentos; voz de los avatares'],
  ['Groq', 'Estados Unidos', 'Transcripción de lo que dictas por voz'],
  ['Tavily', 'Estados Unidos', 'Búsqueda web del sector y país (no recibe tus datos personales)'],
  ['Simli', 'Estados Unidos', 'Animación de los avatares (recibe solo el audio sintetizado)'],
  ['Render y Vercel', 'Estados Unidos', 'Alojamiento de la aplicación y de la base de datos'],
]

export default function PrivacidadPage() {
  return (
    <div className="min-h-screen bg-gray-950 text-gray-300">
      <div className="max-w-3xl mx-auto px-6 py-12">
        <Link href="/" className="text-xs text-gray-500 hover:text-gray-300">← Synthetic Users DNT</Link>
        <h1 className="text-white text-3xl font-bold mt-4">Aviso de privacidad</h1>
        <p className="text-sm text-gray-500 mt-1">
          Versión {VERSION} · Conforme a la Ley N.º 29733, Ley de Protección de Datos Personales, y su reglamento
          (D.S. N.º 016-2024-JUS).
        </p>

        <Seccion titulo="1. Quién trata tus datos">
          El titular del banco de datos es la Universidad Privada Antenor Orrego (UPAO), a través de la incubadora
          DNT Startups UPAO, en Trujillo, Perú. El sistema fue desarrollado como proyecto académico del curso
          Taller Integrador y lo administra el equipo del proyecto hasta su transferencia a DNT Startups UPAO.
        </Seccion>

        <Seccion titulo="2. Qué datos tratamos">
          <ul className="list-disc pl-5 space-y-1">
            <li>Datos de cuenta: nombre y correo electrónico (y la foto de perfil si entras con Google).</li>
            <li>El contenido que escribes o subes: ideas de negocio, preguntas, réplicas, documentos y respuestas de encuestas.</li>
            <li>Datos técnicos de seguridad: dirección IP, fecha y resultado de los inicios de sesión y accesos.</li>
          </ul>
          <p className="mt-2">
            <b>No solicitamos datos sensibles</b> (salud, origen, datos biométricos, financieros ni documentos de
            identidad). Te pedimos no incluirlos en tus ideas, mensajes ni documentos.
          </p>
        </Seccion>

        <Seccion titulo="3. Para qué los usamos">
          <ul className="list-disc pl-5 space-y-1">
            <li>Crear y proteger tu cuenta.</li>
            <li>Generar usuarios sintéticos, conversaciones, síntesis y debates sobre tu idea.</li>
            <li>Mostrarte tu historial y permitirte exportarlo.</li>
            <li>Medir el uso del sistema de forma agregada y anónima para la incubadora.</li>
            <li>Detectar y responder a incidentes de seguridad.</li>
          </ul>
          <p className="mt-2">No vendemos tus datos ni los usamos para publicidad. El uso que cada proveedor de IA hace
            de los datos que recibe se rige por sus propias condiciones de servicio.</p>
        </Seccion>

        <Seccion titulo="4. Transferencia internacional">
          Para funcionar, el sistema envía tu idea y tus mensajes a proveedores ubicados fuera del Perú. Al aceptar
          este aviso consientes esa transferencia:
          <table className="w-full text-xs mt-3 border border-gray-800">
            <thead className="bg-gray-900 text-gray-400">
              <tr><th className="text-left p-2">Proveedor</th><th className="text-left p-2">País</th><th className="text-left p-2">Uso</th></tr>
            </thead>
            <tbody>
              {PROVEEDORES.map(([p, pais, uso]) => (
                <tr key={p} className="border-t border-gray-800">
                  <td className="p-2 text-gray-200">{p}</td><td className="p-2">{pais}</td><td className="p-2">{uso}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Seccion>

        <Seccion titulo="5. Cuánto tiempo los guardamos">
          Tus sesiones de exploración y debate se conservan <b>12 meses</b>; después se anonimizan (se borra la idea
          y se desvinculan de tu cuenta). Los registros de seguridad se conservan <b>90 días</b>. Si eliminas tu
          cuenta, borramos de inmediato tus datos, debates, encuestas, documentos y memoria vectorial.
        </Seccion>

        <Seccion titulo="6. Cómo los protegemos">
          Contraseñas cifradas con bcrypt, comunicación cifrada (HTTPS), acceso por roles, cada usuario ve solo sus
          propias sesiones, bloqueo ante intentos repetidos de acceso, registro de auditoría y respaldos diarios.
        </Seccion>

        <Seccion titulo="7. Tus derechos (ARCO)">
          Puedes ejercer tus derechos de <b>acceso, rectificación, cancelación y oposición</b> en cualquier momento:
          <ul className="list-disc pl-5 space-y-1 mt-2">
            <li><b>Acceso:</b> descarga todos tus datos desde <i>Mi cuenta → Descargar mis datos</i>.</li>
            <li><b>Rectificación:</b> corrige tu nombre desde <i>Mi cuenta</i>.</li>
            <li><b>Cancelación:</b> elimina tu cuenta y todos tus datos desde <i>Mi cuenta → Eliminar cuenta</i>.</li>
            <li><b>Oposición:</b> puedes dejar de usar el sistema y solicitar la eliminación en cualquier momento.</li>
          </ul>
          <p className="mt-2">
            También puedes escribir a la coordinación de DNT Startups UPAO. Si consideras que no se atendió tu
            solicitud, puedes acudir a la Autoridad Nacional de Protección de Datos Personales (ANPD).
          </p>
        </Seccion>

        <Seccion titulo="8. Contenido generado por IA">
          Los perfiles, respuestas y veredictos son simulaciones generadas por modelos de lenguaje. Sirven para
          orientar tu exploración y no reemplazan la validación con usuarios reales.
        </Seccion>

        <Seccion titulo="9. Cambios a este aviso">
          Si el aviso cambia, el sistema te pedirá aceptarlo de nuevo antes de seguir usándolo. Guardamos la versión
          y la fecha de cada aceptación.
        </Seccion>

        <div className="mt-10">
          <Link href="/login" className="inline-block bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-xl px-4 py-2">
            Ir a iniciar sesión
          </Link>
        </div>
      </div>
    </div>
  )
}

function Seccion({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <section className="mt-8">
      <h2 className="text-white text-lg font-semibold mb-2">{titulo}</h2>
      <div className="text-sm leading-relaxed">{children}</div>
    </section>
  )
}
