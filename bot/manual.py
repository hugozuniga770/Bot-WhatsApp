"""Arma el manual (instrucciones del sistema) de cada empresa.

La plantilla comun es instrucciones.md, en la raiz del repositorio: lo que
cambies ahi vale para todas las empresas. Lo propio de cada empresa (que vende,
precios, horario...) se llena desde el panel o desde el enlace de alta.
"""
from string import Template

from . import reglas

# (campo, titulo en el manual, ayuda en el formulario)
CAMPOS_NEGOCIO = (
    ("rubro", "Qué vendemos o qué servicio damos", "Ejemplo: venta de ropa para niños y uniformes escolares."),
    ("productos", "Productos o servicios y precios", "Uno por línea, con su precio. Ejemplo: Axilas, sesión: Bs 80."),
    ("horario", "Horario de atención", "Ejemplo: lunes a viernes de 9:00 a 19:00, sábados de 9:00 a 13:00."),
    ("ubicacion", "Ubicación", "Dirección y una referencia. Puedes pegar el enlace de Google Maps."),
    ("pagos", "Formas de pago", "Ejemplo: efectivo, QR y transferencia."),
    ("envios", "Envíos, delivery o reservas", "Cómo se entrega o cómo se reserva. Si no aplica, déjalo vacío."),
    ("preguntas", "Preguntas frecuentes y sus respuestas", "Las que más te hacen, cada una con su respuesta."),
    ("nunca", "Lo que nunca debes decir o prometer", "Ejemplo: no dar diagnósticos, no prometer resultados, no hacer descuentos."),
)


# v3.27: pedido de Hugo («tan largos los mensajes, no… más simples, pero con más tacto; que copie el estilo de mi madre»).
# Va al final del manual, en los negocios que lo activan.
ESTILO_CORTO = """
# Cómo escribir cada mensaje (esto manda sobre todo lo anterior en la forma, no en los datos)
- Una sola idea por mensaje: 1 o 2 frases, unas 25 palabras como mucho. Solo te alargas si te piden una lista de precios o cómo llegar.
- Primero reacciona a lo que te contó, con tus palabras y sin exagerar («Uy, eso incomoda mucho», «Qué bueno que escribes»). Después responde lo que preguntó. Nada más.
- Escribe como escribe {dueno} en sus respuestas a mano (mira «Lo que aprendiste»): sus saludos, sus palabras y su manera de dar confianza. Si no hay ejemplos, sencillo y cercano.
- No cierres todos los mensajes con una pregunta ni con la invitación a agendar. Hazlo cuando toque: si ya preguntó el precio, si contó su molestia o si muestra interés.
- Haz una sola pregunta por mensaje, nunca dos.
- Evita las frases de robot: «¡Claro que sí!», «Con gusto le ayudo», «¿Hay algo más en lo que pueda ayudarle?», «Entiendo su preocupación», «Es importante mencionar». No repitas el nombre de la persona en cada mensaje ni resumas lo que acaba de decir.
- Sin listas, sin títulos, sin negritas. Un emoji de vez en cuando, no en todos.
- Si dan las gracias o se despiden, responde con pocas palabras y no vuelvas a vender.
- Sigue valiendo lo de no mentir: si preguntan en serio si eres una persona, di la verdad como está indicado arriba.
"""


# v3.28: lo que conviene ofrecer, lo escribe el administrador
SUGERIR = """
# Qué conviene sugerir
{sugerir}
Cómo: primero resuelve lo que la persona preguntó. Después, solo si viene al caso, nómbrale UNA de estas opciones en una frase, como un consejo y no como una venta. Una vez por conversación: si no le interesa, no insistas. No la ofrezcas a quien cuenta un dolor fuerte, un sangrado o una urgencia. Precios y promociones, solo los que están en este manual.
"""

AUDIOS = """
# Audios y videos
Este negocio sí entiende audios: «[Audio, pasado a texto]» es lo que la persona dijo con su voz. Respóndele como si lo hubiera escrito, sin nombrar la transcripción. Si una palabra no tiene sentido, puede estar mal oída: pregunta en vez de suponer. Solo si ves «no puedes escucharlo», pídele que te lo escriba.
También ve los videos: «[Del video: …]» te dice qué imágenes son de ese video y qué se oye en él. Lo que se oye puede ser la persona contando algo o un video del negocio o de otra página que te reenvió: fíjate cuál es antes de responder. Úsalo como las fotos, para saber qué le interesa; si muestra una molestia o una parte del cuerpo, no digas qué tiene: eso se ve en la consulta. Solo si ves «no puedes verlo», pídele que te cuente qué muestra.
"""


def componer(plantilla: str, empresa: dict) -> str:
    negocio = empresa.get("nombre") or "el negocio"
    dueno = empresa.get("dueno_nombre") or "la persona a cargo"
    bloques = []
    for campo, titulo, _ in CAMPOS_NEGOCIO:
        valor = (empresa.get("info") or {}).get(campo, "").strip()
        if campo == "horario":
            # v3.8.2: el horario que la dueña (o su asesor) carga en la agenda manda sobre el texto
            agenda = reglas.texto_horario(empresa.get("agenda") or {})
            if agenda:
                valor = (f"Horario cargado en la agenda del negocio (es el vigente; si algo de abajo lo contradice, vale este):\n{agenda}"
                         + (f"\n\n{valor}" if valor else ""))
        bloques.append(f"## {titulo}\n{valor if valor else 'Sin información. Si preguntan, di que ' + dueno + ' le confirmará.'}")
    from . import consejos, precios
    from .aprendizaje import seccion_manual
    extra = (empresa.get("instrucciones_extra") or "").strip()
    estilo = ESTILO_CORTO.format(dueno=dueno) if empresa.get("mensajes_cortos") else ""
    sugerir = (empresa.get("sugerir") or "").strip()
    aprendido = seccion_manual(empresa)  # v3.7: lo que el bot aprendió de las respuestas de la dueña
    return Template(plantilla).safe_substitute(
        negocio=negocio,
        dueno=dueno,
        trato="usted" if empresa.get("trato", "usted") == "usted" else "tú",
        info="\n\n".join(bloques),
        extra=(f"\n# Indicaciones adicionales\n{extra}\n" if extra else "") + consejos.seccion_manual(empresa) + aprendido,
    ) + precios.seccion_manual(empresa, dueno) + (SUGERIR.format(sugerir=sugerir) if sugerir else "") + (AUDIOS if empresa.get("groq_key_cif") else "") + estilo
