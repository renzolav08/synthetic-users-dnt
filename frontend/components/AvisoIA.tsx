// RF-SEG-17 (OWASP LLM09, desinformación): toda pantalla de resultados aclara
// que el contenido lo generó una IA y no reemplaza la validación con personas reales.
export default function AvisoIA({ className = '' }: { className?: string }) {
  return (
    <div
      role="note"
      className={`flex items-start gap-2 rounded-xl border border-amber-800/60 bg-amber-950/40 px-3 py-2 text-[11px] leading-snug text-amber-200/90 ${className}`}
    >
      <span aria-hidden className="mt-px">⚠</span>
      <span>
        Contenido generado por inteligencia artificial. Los perfiles, respuestas y veredictos son
        <b> simulaciones</b> para orientar tu exploración: no reemplazan entrevistas ni pruebas con usuarios reales.
      </span>
    </div>
  )
}
