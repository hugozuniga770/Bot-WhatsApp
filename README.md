# Bots de WhatsApp con Claude — multiempresa

- Responsable: Hugo Zúñiga
- Repositorio: [hugozuniga770/Bot-WhatsApp](https://github.com/hugozuniga770/Bot-WhatsApp) · Versión: v3.53
- Tecnología: Python 3.13, Flask, API de Claude (Anthropic), WhatsApp Cloud API (Meta), PostgreSQL (Neon), Render y GitHub Actions
- Estado al 02/01/2027: con la **v3.53**, la dueña manda los mensajes preparados de a uno con «Mandar», desde su WhatsApp, y cada uno queda como «Enviado» (BOT-RF-151); se puede dar por vencido a quien no está interesado (BOT-RF-152); y con quien ya habló queda «En comunicación» hasta que conteste, del último que escribió al primero (BOT-RF-153). C-104 a C-106, D-87 a D-89. 1.161 pruebas, las 32 de PostgreSQL incluidas. Falta que Hugo apruebe publicarla.
- Antes, con la **v3.52**, la dueña le dice a «Mi bot» que contacte a todos los pendientes: el bot lee cada conversación, prepara un mensaje para cada persona y los manda cuando ella toca «Enviar» o dice que sí (BOT-RF-149 y 150, C-102, D-84 a D-86), y se corrigen cinco detalles de la v3.51 (C-103). 1.111 pruebas (31 más corren con PostgreSQL en GitHub). Hugo aprobó publicarla ese día.
- Antes, con la **v3.51**, la dueña le pide al bot que le escriba a un paciente («pregúntale qué se le ofrece») y él lo hace, sigue la charla y le avisa cuando contesta; si no responde, le recuerda una vez. Se lo puede pedir desde cada paciente, desde «Mi bot» o desde el chat consigo misma, escrito o por audio (BOT-RF-146 a 148, C-99 a C-101, D-80 a D-83). 1.075 pruebas (31 más corren con PostgreSQL en GitHub). Hugo aprobó publicarla ese día.
- Estado al 02/01/2027 (mañana): con la **v3.50.1**, desde el panel se le puede escribir a quien quedó sin respuesta aunque ya pasaron las 24 horas, con una plantilla que aprueba Meta (BOT-RF-145, C-98). 1.043 pruebas (31 más corren con PostgreSQL en GitHub).
- Estado al 02/01/2027: con la **v3.50**, sábado y domingo se atiende solo a pedido y con la reserva pagada, e INCOR y CIES no aceptan a nadie fuera de lunes, miércoles y viernes: ni el bot, ni la página, ni el panel, ni «Mi bot» (BOT-RF-144, C-97, D-78 y D-79). 1.041 pruebas (31 más corren con PostgreSQL en GitHub).
- Antes, con la **v3.49.2**, al volver del descanso el bot también contesta a quien recibió un aviso después de su último mensaje; antes le llegaba solo una disculpa (BOT-RF-116, C-96). 1.024 pruebas (31 más corren con PostgreSQL en GitHub).
- Estado al 31/12/2026 (tarde): con la **v3.49**, cada sede puede llevar un aviso que va siempre con su ubicación, el resumen de la reserva, la confirmación y los recordatorios. En Sentirse Única dice que el 13 C de Top Center no es de ellas (BOT-RF-143, C-94, D-77). Publicada a las 16:22 con el texto que aprobó Hugo. La **v3.49.1** cambia el enlace de Top Center por el de su ficha de Google Maps (C-95).
- Estado al 31/12/2026 (madrugada): la **v3.48.1** corrige seis detalles de la v3.46 y la v3.48 que salieron en la revisión del código: el más importante, que lo que la dueña cuenta con montos nunca lo ve la asistente (C-93, D-76). 1.014 pruebas (31 más corren con PostgreSQL en GitHub).
- Estado al 31/12/2026 (madrugada): con la **v3.48**, el panel del administrador también es una app, «Empresas», para iPhone y Android: negro y grises, con su ícono, menú abajo y entrada con Face ID o huella (BOT-RF-141 y 142, C-91 y C-92, D-72 a D-75). La guía está en [docs/app-panel.md](docs/app-panel.md). Los paneles de los negocios no cambian. 997 pruebas (31 más corren con PostgreSQL en GitHub). Falta probarla en el iPhone de Hugo.
- Estado al 31/12/2026 (madrugada): con la **v3.46**, la dueña le cuenta a «Mi bot» en qué quedó con cada paciente, escribiendo o hablando, y el bot agenda, cambia, cancela o anota. Ese chat usa Sonnet; el resto sigue igual. «Pendientes» y los avisos quedan en una sola pantalla, «Avisos», con lo urgente arriba (BOT-RF-132 a 138, C-81 a C-87, D-63 a D-69). La guía está en [docs/app-negocio.md](docs/app-negocio.md). Junto con la v3.47, 981 pruebas (30 más corren con PostgreSQL en GitHub). Se enciende solo en Sentirse Única. Falta que la dueña la pruebe con su voz en su celular.
- Estado al 31/12/2026: con la **v3.47**, el bot agenda por el chat: pregunta de a poco lo que falta y anota la cita en la agenda. La página se ofrece una vez y, si a los 5 minutos la persona no reservó, le ofrece hacerlo por ahí (BOT-RF-140, C-90). Se activa por negocio.
- Estado al 31/12/2026: la **v3.45** convierte el panel del negocio en una app para Android y iPhone, con los colores de cada empresa, entrada con huella o cara y un chat donde el bot le habla a la dueña en vez de escribirle por WhatsApp (BOT-RF-128 a 131, C-78 a C-80, D-59 a D-62). Publicada a las 02:40. La guía está en [docs/app-negocio.md](docs/app-negocio.md) y el armado del APK, en el repositorio privado `app-negocios`. Se elige por negocio y se enciende solo en Sentirse Única. 905 pruebas (30 más corren con PostgreSQL en GitHub). Falta probarla en un Tecno y en un iPhone de verdad. La v3.44 está en otra rama, sin publicar.
- Estado al 29/12/2026: con la **v3.43**, «Pendientes» separa a quienes piden que les llamen (o casos que el bot no resolvió) de quienes quieren venir y no dijeron qué día, con el motivo y «Llamar» como botón principal (BOT-RF-126, C-75). Con la **v3.42**, «Hoy» muestra solo a quienes vienen ese día, con flechas para ver los siguientes; quienes esperan respuesta están en «Pendientes», y cada cita se puede marcar «Canceló» o «No vino» (BOT-RF-125, C-74).
- Estado al 28/12/2026 (noche): la **v3.41** deja resolver cada paciente desde «Hoy»: un comentario, «Ya la agendé» con el día y la hora, o «Ya vino», que manda la encuesta (BOT-RF-124, C-73).
- Estado al 28/12/2026 (noche): con la **v3.40**, si nadie contesta en los minutos elegidos, el bot sigue también con las pacientes antiguas y con los chats que le pasó a la dueña, no solo cuando contestaron a mano (BOT-RF-118, C-71). Se activa por negocio. 847 pruebas.
- Estado al 28/12/2026 (noche): la **v3.39** manda a cada persona su enlace para reservar en la página del negocio; la cita entra directo a la agenda y el resumen, el mapa y el QR le llegan por WhatsApp (BOT-RF-120 y 123, C-67). Se activa por negocio.
- Estado al 28/12/2026 (noche): la **v3.38** sabe contestar «está caro», «en otro lado cuesta menos» y «lo voy a pensar» sin presionar, y no manda un precio ni un descuento que no esté escrito en la información del negocio (BOT-RF-121 y 122, C-68). Se activa por negocio.
- Estado al 28/12/2026: con la **v3.36**, el bot no se calla por las respuestas automáticas del anuncio de Facebook o de la app WhatsApp Business; si contestan a mano y después nadie sigue, contesta él a los minutos que se elijan (BOT-RF-118), y ningún consultorio se nombra sin su Google Maps (BOT-RF-119). Se activa por negocio. 740 pruebas.
- Estado al 27/12/2026 (19:30): con la **v3.34**, si WhatsApp deja de entregar por falta de pago (código 131042), el bot descansa: no llama a Claude, prueba cada rato con un saludo fijo y, cuando Meta vuelve a entregar, contesta a quienes quedaron esperando (BOT-RF-116, C-62, D-55). Se elige por negocio. 684 pruebas.
- Estado al 27/12/2026 (18:30): la **v3.33** ve y oye los videos de WhatsApp en los negocios con clave de Groq: Claude recibe tres imágenes del video y lo que se dice en él (BOT-RF-115, C-61). Sin clave, todo sigue igual. 659 pruebas.
- Estado al 27/12/2026 (cierre): la **v3.32** anota citas para dos o más personas en un solo mensaje y le dice a cada paciente qué hacer antes de su sesión, con los consejos que manda la doctora por WhatsApp o que se escriben en el panel (BOT-RF-113 y 114, C-60). 648 pruebas.
- Estado al 27/12/2026 (noche): la **v3.31** le da a la página web del negocio las horas libres de la agenda, para reservar con calendario, y reconoce a cada paciente por su enlace personal, sin contraseña (BOT-RF-111 y 112, C-59). Se activa poniendo la página web en el panel. 622 pruebas.
- Estado al 27/12/2026 (tarde): la **v3.30** entiende audios en los negocios que cargan su clave de Groq (plan gratis): el bot contesta lo que dijo el paciente, y la dueña puede contar sesiones y cobro hablando (BOT-RF-110, C-58). Sin clave, todo sigue igual. 603 pruebas.
- Estado al 27/12/2026 (mediodía): la **v3.29** le pregunta a la dueña, después de cada cita, cuántas sesiones faltan, cada cuánto y cuánto cobró; con eso invita al paciente cuando ya le toca y le manda las cuentas de la noche y de la semana (BOT-RF-107 a 109, C-57). 591 pruebas.
- Estado al 27/12/2026 (mañana): la **v3.28** atiende como pidió Hugo: si preguntan dónde están, siempre va la ubicación con un botón que abre Maps; pueden venir varios pacientes a la misma hora; hay días que no se trabaja ningún año; el administrador escribe qué conviene sugerir, y quien tiene rol Asistente puede no ver dinero (BOT-RF-101 a 105, C-55). Todo se elige por negocio. 565 pruebas.
- Estado al 27/12/2026 (madrugada): la **v3.27** hace que la dueña no tenga que tocar nada (pedido de Hugo): una hora después de cada cita el bot le pregunta al paciente si fue, su nota y cómo se siente; marca la cita y guarda su historial solo. A la dueña le llega por WhatsApp la lista de hoy con los números de quienes faltan confirmar, a quién llamar y, de noche, una sola pregunta por los que no contestaron. También suma mensajes más cortos con el estilo de la dueña y casillas para esconder pestañas. Todo viene apagado y se enciende por negocio (BOT-RF-96 a 100, C-54, D-54). 517 pruebas.
- Estado al 27/12/2026: la **v3.26** suma, en cada negocio donde se active, la pantalla «Hoy» (a quién escribirle, qué citas confirmar), los recordatorios a la dueña y «Pedir un cambio», que le llega a Hugo como solicitud. Los avisos salen como notificación del panel en el celular, sin pasar por Meta. Todos los negocios ven cuántos dólares y días de crédito les quedan y eligen entre Sonnet y Haiku; Opus ya no se ofrece (BOT-RF-90 a 95, C-52, C-53, D-53). 416 pruebas.
- Estado al 21/12/2026: el 17/12 la base de Neon agotó sus 100 horas gratis del mes y el bot dejó de responder (los avisos consultaban la base cada minuto y no la dejaban dormir). Los datos se pasaron a un proyecto nuevo de Neon. La **v3.21** junta las tareas de fondo cada 15 minutos para que la base duerma y avisa a Hugo por WhatsApp cuando Neon pasa las 95 horas del mes (BOT-RF-83, C-47). La **v3.23** cierra cada respuesta de Messenger, Instagram y TikTok con «Escríbenos aquí y seguimos tu conversación 👉 wa.me/…» (BOT-RF-87, C-49). La **v3.24** suma la página pública de Hugo Zuniga Automatizaciones en /automatizaciones, con su política de privacidad, para la verificación del negocio en Meta (BOT-RF-88, C-50). La **v3.25** no responde mensajes que Meta entrega más de 24 horas tarde y, si Meta avisa después que un aviso a una copia (Jorge, Hugo) no llegó, lo manda con la plantilla aviso_para_equipo (BOT-RF-89, C-51). 353 pruebas.
- Estado al 10/12/2026 (19:30): la **v3.17** trata como confirmadas, para los avisos, las citas «Por confirmar» cuyo día y hora pidió el paciente dentro del horario de atención (pedido de Hugo). Las que tienen una hora puesta por el bot no reciben avisos (BOT-RF-79, C-42). 345 pruebas.
- Estado al 10/12/2026: la **v3.16** manda **avisos de cita** (pedido de la doctora del 10/12): confirmación con cómo llegar a la sede y el mapa, recordatorio del día (o la víspera si la cita es temprano), otro una hora antes («¿ya estás en camino?»), «¿pudiste asistir?» dos horas después, y «¿quieres reagendar?» a quien no asistió o se le canceló. Dentro de las 24 horas van como mensaje normal; fuera, con plantillas de Meta de utilidad (solo las aprobadas). Respuestas con botones o con frases naturales, baja de recordatorios, sin duplicados y sin nombrar el motivo de la consulta (BOT-RF-72 a 78, C-41). 339 pruebas.
- Estado al 08/12/2026: la **v3.15** anota cada pedido de cita del bot en la agenda del negocio como **«Por confirmar»**, con el día y la hora que pidió el paciente (o una hora tentativa). No ocupa el horario; la dueña lo confirma o lo corrige desde la cita. Un botón del panel pasa los pedidos que ya estaban guardados (BOT-RF-67 a 71, C-40). 314 pruebas.
- Estado al 28/11/2026 (15:30): la **v3.8** responde UNA vez a cada ráfaga de mensajes (antes, 11 fotos recibían 11 veces «solo puedo leer texto»), deja que Claude vea las fotos, nunca repite el mismo mensaje, no dice «no tenemos» (pide llamar a la dueña), reconoce a las pacientes y pasa a Claude Sonnet 5.5 (BOT-RF-51 a 53, C-32, D-51 y D-52). 250 pruebas.
- Estado al 28/11/2026 (01:45): **el bot pasa a responder a todos** (pedido de Hugo). La **v3.7** suma la privacidad de familia y amigos, los anuncios de clic a WhatsApp, la empatía ante molestias con una guía de tratamientos, y el aprendizaje de las respuestas de la dueña (BOT-RF-48 a 50, C-30, D-50). 236 pruebas.
- Estado al 28/11/2026 (madrugada): conectado y en verde con el número del negocio. En la primera prueba el bot respondió en 3 s pero «pasó a la dueña» un pedido de cita y se calló 12 h. La **v3.6** agenda sin callarse (pide la cita y avisa), lleva a agendar, manda botones y la imagen de precios, y responde más rápido (BOT-RF-44 a 47, C-28, D-48, D-49). 229 pruebas.
- Estado al 28/11/2026: la dueña desconectó la bandeja de Business Suite y las listas automáticas, escaneó el QR y Meta dejó el WhatsApp Business del negocio en la coexistencia; la ventana cortó al final con el error 3441128 (la app y el número son del mismo portafolio). La **v3.5** conecta en ese caso con el token del sistema (C-26, D-46) y suma las **tarjetas de clientes** (BOT-RF-40 a 43, C-27, D-47). 218 pruebas.
- Estado al 27/11/2026: Meta **aprobó la revisión de la app** y está publicada. La **v3.4.4** abre el registro de Meta en la versión 5 (la que conecta números de la app WhatsApp Business) y explica los errores de Meta con lo que hay que hacer en el celular (C-25, D-45). Se quitó el WhatsApp de la página de Facebook. **Pendiente:** que la dueña desconecte la bandeja de Meta Business Suite en su app (error #3441073) y conectar el 75013150 desde el panel. 197 pruebas.
- Estado al 09/11/2026 (cierre): v3.4 en línea (CI #14, 189 pruebas). App registrada como **Tech Provider**; configuración del registro de WhatsApp creada (`29513253088365817`, token de 60 días) y dominio del bot permitido para el SDK. El primer intento de conectar el 75013150 no llegó al bot: Meta devolvió el código pero no el aviso con la cuenta de WhatsApp. La **v3.4.1** manda el código apenas llega, busca la cuenta con el token y muestra lo que avisó Meta (C-22). 192 pruebas.
- Estado al 09/11/2026 (noche): v3.3.1 en línea (CI #13 en verde, 175 pruebas). Ícono de la app subido (con fondo transparente: Meta rechazaba el fondo blanco). Messenger e Instagram conectados en Canales. La **v3.4** suma la **coexistencia** (BOT-RF-36 a 39): el bot responde en el número del WhatsApp Business del negocio sin sacarlo de la app del celular, y se calla en un chat cuando la dueña responde a mano. 189 pruebas. **Pendiente:** registrar la app como Tech Provider y crear la configuración del registro en Meta (con el OK de Hugo), conectar el 75013150 desde el panel, probar Messenger e Instagram y la revisión de la app.
- Estado al 09/11/2026 (tarde): la **v3.3** está en línea en Render (CI #12 en verde, 165 pruebas, 0 saltadas). La **v3.3.1** corrige la revisión de seguridad de la v3.3 (C-20): el bloqueo por intentos ya no se salta cambiando `X-Forwarded-For`; el token de la página no puede quedar en los registros; el webhook atiende solo los avisos del número, la página y el Instagram de la empresa; los chats de Messenger e Instagram se pueden borrar desde el panel; la privacidad nombra Messenger, Instagram y los comprobantes; y los rechazos de Meta en esos canales se explican bien (24 horas o revisión de la app). 175 pruebas. **Pendiente:** CI de la v3.3.1; el ícono de la app; conectar la página en Canales; la revisión de la app para `pages_messaging` e `instagram_manage_messages`; la coexistencia del número real.
- Estado al 09/11/2026: la **v3.3** suma Messenger e Instagram (BOT-RF-32 a 35): pantalla **Canales** en el panel que busca sola la página, su Instagram y los tokens, suscribe la página y registra el webhook en Meta. Negocio de Sentirse Única **verificado** en Meta el 08/11/2026. 165 pruebas.
- Estado al 08/11/2026: v3.1 en línea en Render con el CI en verde. El bot de Sentirse Única responde en el número de prueba y puede agendar valoraciones con adelanto (etapa 2). La **v3.1.1** corrige la revisión de seguridad de la v3.1: los comprobantes se aceptan solo si son fotos o PDF de verdad y se muestran aislados; dos reservas simultáneas ya no pueden tomar el mismo turno; los mensajes automáticos respetan el trato de usted. 144 pruebas. **Pendiente:** el CI de la v3.1.1; publicar la app en Meta (falta el ícono y la verificación del negocio); la coexistencia en el número real (D-05), que necesita la verificación y ser Tech Provider.

## 1. Qué hace

Una sola instalación atiende el WhatsApp de varias empresas. Cada empresa tiene su propia llave de Claude, su propio número de Meta y su propio manual, y sus datos no se mezclan con los de otra. Las respuestas las escribe Claude siguiendo lo que el negocio cargó. Cuando un cliente quiere comprar, reclama o pide una persona, el bot le pasa el chat al dueño y deja de responder en ese chat.

Todo se maneja desde un **panel** pensado para el celular:
- Para sumar una empresa, generas un **enlace de alta** y se lo mandas al dueño por WhatsApp.
- El dueño lo llena paso a paso. En cada paso se le explica en qué app y en qué menú está cada dato, y puede probarlo antes de seguir.
- Tú verificas y activas.
- El panel muestra si todo funciona y para cuántos días alcanza el crédito de Claude de cada empresa.

| ID | Qué hace |
|---|---|
| BOT-RF-01 | Responde los mensajes de texto con Claude, siguiendo el manual de su empresa |
| BOT-RF-02 | Recuerda la conversación: Claude recibe los últimos 20 mensajes, empezando siempre por uno del cliente |
| BOT-RF-03 | A un audio, foto o sticker le contesta con un aviso fijo, sin gastar una llamada a Claude |
| BOT-RF-04 | Pasa el chat al dueño: quita la marca `[PASAR_A_HUMANO]`, pausa ese chat 12 h y le avisa al dueño |
| BOT-RF-05 | No responde dos veces el mismo mensaje, aunque Meta lo reenvíe |
| BOT-RF-06 | Si Claude falla (sin créditos, caída), el cliente recibe una disculpa y el panel registra el error |
| BOT-RF-07 | Solo atiende avisos firmados con el App Secret de esa empresa |
| BOT-RF-08 | Verifica el webhook de cada empresa solo con su propio token, que se puede cambiar desde el panel |
| BOT-RF-09 | Ignora los avisos de enviado, entregado y leído. Si Meta avisa que no pudo entregar un mensaje, lo anota en la Actividad con el motivo |
| BOT-RF-10 | No arranca si falta una variable obligatoria, y dice cuál |
| BOT-RF-11 | Guarda todo en PostgreSQL y lo conserva aunque el servicio se reinicie |
| BOT-RF-12 | Multiempresa: cada empresa con sus llaves, su número, su manual y su webhook, sin mezclar datos |
| BOT-RF-13 | Las llaves se guardan cifradas y nunca se muestran completas |
| BOT-RF-14 | El panel pide contraseña, bloquea tras 5 intentos fallidos y protege sus formularios (CSRF) |
| BOT-RF-15 | Alta por enlace: sirve una sola vez, vence en 7 días y explica cada dato mal escrito |
| BOT-RF-16 | Verifica de verdad la llave de Claude (y el crédito), el número, el token, la app de Meta y el webhook; manda un mensaje de prueba; no deja activar si algo falla |
| BOT-RF-17 | Cuenta los tokens por día y estima el saldo y para cuántos días alcanza |
| BOT-RF-18 | En prueba, el bot solo le responde al dueño; pausado o sin datos, a nadie |
| BOT-RF-19 | No responde a los números de la lista de ignorados (familia, proveedores) |
| BOT-RF-20 | Cada empresa tiene su página pública de privacidad y de borrado de datos (las pide Meta). Un cliente que pide borrar sus datos se deriva al dueño, y desde el panel se borra su conversación |
| BOT-RF-21 | Cada negocio tiene accesos propios (dueña y asistente) a `/negocio`: contraseña temporal que hay que cambiar al entrar, guardada con hash, bloqueo tras 5 intentos, y solo ve los datos de su empresa |
| BOT-RF-22 | Agenda de semana, día y mes, con las citas y los turnos libres que salen del horario |
| BOT-RF-23 | Citas cargadas a mano: no deja dos citas en el mismo horario; se reprograman, se cancelan (liberan el horario) o se marcan atendidas con lo cobrado y cómo se pagó |
| BOT-RF-24 | Lista de pacientes con búsqueda, sus citas y cuánto pagó; un número no se repite dentro del negocio |
| BOT-RF-25 | Horario semanal por sede, duración del turno y días bloqueados (feriados, viajes) |
| BOT-RF-26 | Por WhatsApp, el bot ofrece solo turnos reales y libres de la agenda (desde 2 h después y hasta 14 días), por sede |
| BOT-RF-27 | El bot reserva la valoración de un paciente nuevo como "pendiente de pago" y le pide el adelanto (50 % del precio de su sede), con los datos de pago y el QR. Los pacientes que ya se atendieron se derivan a una persona |
| BOT-RF-28 | La foto o PDF del comprobante pasa la cita a "pago por revisar", queda guardada en el panel y se avisa a quien revisa los pagos |
| BOT-RF-29 | Si el comprobante no llega a tiempo, el horario se libera solo y el bot avisa. Reprogramar sin perder el adelanto solo hasta 24 h antes; cancelar no devuelve el adelanto |
| BOT-RF-30 | En el panel del negocio: pestaña Pagos, aprobar (confirma la cita y el bot avisa al paciente con la ubicación) o rechazar (pide otro comprobante), y la dueña configura los cobros |
| BOT-RF-31 | Cada empresa muestra su **Puesta en marcha**: llaves verificadas, webhook, lo que el bot sabe, accesos y activación (más horario y cobros, opcionales). El alta trae las direcciones para publicar la app en Meta |
| BOT-RF-32 | Recibe mensajes de Messenger (la página de Facebook) e Instagram en el mismo webhook de la empresa, firmados con el mismo App Secret; ignora los ecos de la propia página |
| BOT-RF-33 | Responde en Messenger e Instagram con el manual del negocio, por el mismo canal y partiendo los textos largos. Las reservas y los pagos siguen por WhatsApp: ahí invita a escribir al WhatsApp. Derivar avisa al dueño por WhatsApp |
| BOT-RF-34 | Cada canal se enciende y se apaga en el panel. Con la empresa en prueba, en Messenger e Instagram solo responde a las cuentas de prueba, que se marcan con un botón |
| BOT-RF-35 | Pantalla **Canales**: con el token del usuario del sistema, revisa permisos, trae las páginas y su Instagram, suscribe la página a la app y registra el webhook en Meta. El token de la página se guarda cifrado; Verificar todo revisa que siga conectada |
| BOT-RF-36 | **Coexistencia**: desde el panel se conecta el número del WhatsApp Business del negocio con el registro de Meta (QR). El bot comprueba que el número siga en la app del celular, nunca lo registra en la API, guarda el número de prueba para volver y no activa la empresa sola |
| BOT-RF-37 | Si la dueña responde a mano desde el celular, su mensaje queda en el historial y el bot se calla en ese chat durante las horas de pausa |
| BOT-RF-38 | El historial y los contactos que manda Meta se anotan en la Actividad sin guardar su contenido; si Meta desconecta el número (por ejemplo, 14 días sin abrir la app), la Actividad dice por qué |
| BOT-RF-39 | La sincronización de contactos y la del historial se piden una sola vez, en ese orden y dentro de las 24 h de la conexión |
| BOT-RF-40 | **Tarjetas de clientes**: cada persona que escribe al WhatsApp tiene una tarjeta (aunque el bot esté en prueba): nombre de perfil, nombre de la agenda del celular, fechas, cantidad de mensajes y sus últimos 12 textos. El historial de 6 meses de la coexistencia arma las tarjetas de quienes ya escribieron |
| BOT-RF-41 | La IA ordena las tarjetas con mensajes nuevos (de a pocas, cada 5 minutos): etapa (cliente potencial, cliente, frecuente, no interesado), servicio de interés y una frase de resumen. Quien tiene citas atendidas en la agenda es cliente (3 o más: frecuente). Lo que la dueña elige a mano no lo cambia nadie |
| BOT-RF-42 | A quien la dueña marca como **familia y amigos** o **proveedor u otro**, el bot no le responde y no se guardan sus mensajes. La IA solo lo sugiere |
| BOT-RF-43 | En el panel del negocio, la pestaña **Clientes** muestra las tarjetas con filtros por etapa y buscador; en cada una se cambia la etapa, el nombre, el interés y las notas, se abre el chat y se agenda una cita |
| BOT-RF-44 | **Pedir cita sin callar al bot**: en WhatsApp el bot anota el pedido de cita (nombre, motivo, sede y día u horario preferido) en la tarjeta del cliente, lo deja en la Actividad y avisa al dueño; sigue atendiendo. Ya no «pasa a la dueña» para agendar (eso lo callaba 12 h) |
| BOT-RF-45 | El bot puede mandar mensajes con hasta 3 botones (sedes, «Quiero agendar»…); lo que toca el cliente llega como texto |
| BOT-RF-46 | El bot arma y manda una **imagen de servicios y precios** (como una carta, con el nombre del negocio) con los datos del manual; se sirve en una dirección firmada y se borra a los 7 días |
| BOT-RF-47 | Velocidad: el cliente ve «escribiendo…» apenas el bot empieza; el manual va a la caché de Anthropic; en el plan gratis de Render el bot se mantiene despierto. En la tarjeta, la dueña ve los pedidos de cita y si el bot está callado, y puede reactivarlo |
| BOT-RF-48 | **Familia, amigos y trabajadores** (lista de números ignorados o tarjeta marcada a mano): el bot no les responde, no guarda lo que escriben ni lo que la dueña les contesta, y no aprende de esos chats; en Clientes salen como «Familia y amigos» |
| BOT-RF-49 | Si alguien llega desde un **anuncio de clic a WhatsApp**, Claude ve el título y el texto del anuncio; si solo escribe «info», el bot pregunta qué le interesa. Ante una molestia o un dolor responde con empatía, explica en general qué servicios se usan, nunca diagnostica y deriva lo urgente |
| BOT-RF-50 | **Aprende de la dueña**: guarda las preguntas que ella responde a mano y, con 3 o más, Claude saca datos generales (sin nada personal) que se suman al manual. En el panel se ven y se borran |
| BOT-RF-51 | **Ráfagas**: si alguien manda varios mensajes seguidos (textos, fotos, videos), el bot espera un momento (3 s; 9 s si hay fotos o videos) y responde una sola vez a todo. Claude ve las últimas 3 fotos (achicadas); sabe que no puede ver videos ni escuchar audios y lo dice una sola vez. Una reacción o un sticker solo no se responden. Nunca manda dos veces seguidas el mismo mensaje, ni la disculpa por error |
| BOT-RF-52 | **Pacientes**: Claude sabe por la tarjeta si quien escribe ya es paciente y lo reconoce por cómo escribe («soy su paciente», «hola doc»); la invita a llamar a la dueña a este mismo número y, si escribe por su tratamiento o una cita, le pasa la conversación. Si no sabe algo, nunca dice «no tenemos»: se disculpa y la invita a llamar |
| BOT-RF-53 | El modelo por defecto es **Claude Sonnet 5.5**, sin razonamiento antes de responder (`between_tools`) y con esfuerzo bajo, para que siga rápido; si Anthropic no acepta esas opciones, el bot sigue sin ellas. Ordenar tarjetas va con Haiku 5.5 |
| BOT-RF-54 | **Cada empresa elige su IA** en su formulario (enlace de alta y edición): Claude Sonnet 5.5 (recomendado), Haiku 5.5 (el más económico) u Opus 5.5 (el más inteligente), con el costo aproximado por cada 100 respuestas. Al cambiar el modelo, los precios para estimar el gasto se ponen solos |
| BOT-RF-61 | **Pacientes antiguos**: si alguien dice que ya es paciente o que ya habló o quedó en algo con la dueña («soy su paciente», «hablé con usted ayer», «como quedamos»), el bot le responde una sola vez que la dueña se comunica directamente, avisa a la dueña, marca la tarjeta como cliente y no le vuelve a escribir (la respuesta a mano de la dueña no acorta esa pausa). Se detecta por frases, sin gastar en Claude, y Claude también puede marcarlo con `[PACIENTE_ANTIGUO]`. Para que el bot vuelva a responderle, se borra ese chat en el panel, o se activa que siga si nadie le contesta (BOT-RF-118) |
| BOT-RF-62 | **Contactos guardados**: si el número está guardado en los contactos del celular del negocio (agenda de la coexistencia, `smb_app_state_sync`), el bot no le responde ni gasta en Claude; lo atiende la dueña. En modo prueba no se aplica (ahí solo escriben el dueño y los números de prueba) |
| BOT-RF-63 | **QR de pago sin agenda**: si el negocio subió su QR en Cobros (aunque no agende con adelanto), el bot lo manda cuando el cliente quiere pagar o pregunta cómo pagar, pide la foto del comprobante y, si la recibe, dice que la dueña lo revisa (y lo anota con pedir_cita). Los datos escritos de Cobros (banco, cuenta, titular) los da si los piden |
| BOT-RF-64 | **Presentación y molestias**: el bot se presenta como la asistente de la dueña, sin decir «virtual» ni «bot», pero nunca niega ser automático si se lo preguntan en serio. Ante una molestia puede dar uno o dos cuidados generales de las indicaciones del negocio (frío, calor, reposo), nunca medicamentos ni dosis. Al pasar la conversación pide llamar si en unos minutos no hay respuesta. Sin agenda, igual sabe el día y la hora para ofrecer «hoy mismo» |
| BOT-RF-65 | **Mensajes de la página web**: los botones de la web («Lo quiero» y «Mi reserva») mandan mensajes armados; el bot reconoce qué tratamiento eligió, no repite preguntas ya respondidas y sigue con el siguiente paso para agendar. Si el precio del mensaje no coincide con el manual, vale el del manual |
| BOT-RF-66 | **Escribir a un cliente desde el panel**: el admin manda un mensaje desde el número del negocio a un cliente que escribió en las últimas 24 horas; queda en la conversación para que el bot sepa qué se le dijo |
| BOT-RF-67 | **Día y hora en palabras**: del pedido se lee «el miércoles a las 18:30», «mañana a las 7 pm», «hoy 7 de diciembre», «al mediodía»; no confunde «1.59 m» ni «8 de diciembre» con una hora |
| BOT-RF-68 | **El pedido entra solo a la agenda**: cada `pedir_cita` crea (o mueve, si ya había una) una cita «Por confirmar» con el día y la hora que pidió; si no dijo, el primer turno de ese día o la próxima media hora. No ocupa el horario, no toca a quien ya tiene una cita en curso y no anota números de prueba |
| BOT-RF-69 | **Confirmar desde la cita**: la cita «Por confirmar» explica qué hacer y tiene el botón «Confirmar la cita»; al confirmarla, el pedido sale de «Pidieron cita» |
| BOT-RF-70 | **Pasar los pedidos guardados**: el admin pasa a la agenda los pedidos sin confirmar de los últimos días; «hoy» y «mañana» se leen desde el día del pedido, lo que ya pasó queda hoy, y no se duplica |
| BOT-RF-71 | **Se ve en la agenda**: la cita «Por confirmar» aparece en el día, la semana y el mes, con borde punteado |
| BOT-RF-72 | **Cuándo va cada aviso**: confirmación al confirmar la cita; recordatorio del día a las 09:00 (la víspera a las 19:00 si la cita es antes de las 11:00, y no si la confirmación salió hace menos de 6 h); otro entre 60 y 20 minutos antes; «¿pudiste asistir?» 2 h después de la cita; los que no dependen de la hora, solo de 07:30 a 21:30 (hora de Bolivia) |
| BOT-RF-73 | **Cómo se manda**: dentro de las 24 h desde el último mensaje del paciente, mensaje normal con botones; fuera, plantilla de utilidad de Meta, solo si está aprobada (el estado se revisa solo cada 30 min). Uno de cada tipo por cita; si la cita se mueve, se rehacen; queda en el historial para Claude y en la página de la cita |
| BOT-RF-74 | **A quién no**: a quien pidió «sin recordatorios», a números de prueba, a la dueña ni a familia y amigos |
| BOT-RF-75 | **Cómo llegar por sede**: en el panel, una sede por línea (nombre, otros nombres, dirección, indicaciones, Maps); cada aviso usa solo la de su sede y, si no la reconoce, no inventa datos. Nunca se nombra el motivo de la consulta |
| BOT-RF-76 | **Respuestas**: «Sí, asistiré», «Necesito reprogramar», «Sí asistí», «No pude asistir», «Necesito ayuda», «Quiero reagendar», «No, gracias» y «sin recordatorios» (botones o frases cortas) se contestan sin Claude y quedan anotadas; reprogramar, no asistió y ayuda avisan a la dueña; ayuda pausa al bot |
| BOT-RF-77 | **No asistió o cancelada**: cuando la dueña la marca así (en los últimos 2 días), se le pregunta qué pasó y si quiere reagendar, una sola vez |
| BOT-RF-78 | **Panel**: activar los avisos y las plantillas, horarios, cómo se nombra a la doctora, cómo llegar a cada sede, y crear en Meta las plantillas que falten o revisar su estado |
| BOT-RF-79 | **«Por confirmar» con la hora del paciente cuenta como confirmada**: si el día y la hora salen del pedido del paciente, todavía no pasaron y caen dentro de un turno del horario, la cita recibe todos los avisos; si la hora la puso el bot (no dijo hora, el día ya pasó o no hay atención), no recibe ninguno |
| BOT-RF-83 | **La base puede dormir y avisa antes de quedarse sin horas**: las tareas de fondo (reservas vencidas, avisos de cita, tarjetas y aprendizaje) corren juntas cada 15 minutos (`MINUTOS_TAREAS`). Con `NEON_API_KEY`, `NEON_PROYECTO` y `AVISO_NEON_NUMERO`, cada 6 horas se lee en la API de Neon cuántas horas de cómputo van en el mes; desde 95 (`AVISO_NEON_HORAS`) se avisa por WhatsApp una vez por día (texto, o la plantilla `aviso_tecnico_bot` si pasaron 24 horas) |
| BOT-RF-87 | **Las redes llevan al WhatsApp del negocio**: con el campo de admin «WhatsApp al que mandan Messenger, Instagram y TikTok» (`whatsapp_redes`), cada respuesta del bot en esos canales termina con «Escríbenos aquí y seguimos tu conversación 👉 wa.me/<número>». No se repite si el texto ya trae ese enlace y respeta el largo máximo del canal. WhatsApp no cambia |
| BOT-RF-88 | **Página del proveedor**: /automatizaciones muestra qué hace Hugo Zuniga Automatizaciones, cómo se conecta un negocio y el contacto por WhatsApp; /automatizaciones/privacidad es la política de privacidad del proveedor. La raíz sigue llevando al panel |
| BOT-RF-89 | **Avisos que no llegaron y mensajes atrasados**: si Meta acepta el aviso de paciente a una copia pero luego avisa que no lo entregó (131047, sin mensaje suyo en 24 horas), se manda de nuevo con la plantilla aprobada aviso_para_equipo. Un mensaje de WhatsApp que llega más de 24 horas después de mandado (reintentos de Meta tras una caída) no lo responde el bot (la respuesta no llegaría y gastaría Claude): queda en la Actividad con el número para que la dueña le escriba desde el celular |
| BOT-RF-90 | **Hoy**: en el negocio donde se activa, el panel abre en «Hoy»: a quién hay que escribirle o llamar (pidió cita o el bot le pasó el chat y nadie le respondió a mano), las citas por confirmar, los pagos por revisar y las citas del día. No aparecen familia ni números ignorados |
| BOT-RF-91 | **Recordatorios a la dueña**: apenas alguien pide cita, quiere hablar con ella, dice que ya es paciente o manda un comprobante; una vez más si pasó una hora (se cambia, de 15 a 720 minutos) y no le escribió, de 08:00 a 21:00; el día de hoy entre las 08:00 y las 11:00; y el de mañana desde las 19:00, con las citas por confirmar. Cada uno sale una sola vez y nunca nombra el motivo de la consulta. Con la opción de WhatsApp van también ahí; fuera de las 24 horas usan la plantilla recordatorio_agenda |
| BOT-RF-92 | **Notificaciones del panel**: cada usuario las activa en su celular (Web Push: Chrome, o en iPhone con el panel agregado a la pantalla de inicio). No pasan por Meta ni cuestan. Solo se aceptan direcciones de Google, Apple, Mozilla y Microsoft; un usuario desactivado deja de recibirlas. Cada navegador recibe los de una sola cuenta (la última que las activó), y la pantalla lo dice |
| BOT-RF-93 | **Solicitudes**: el negocio escribe qué necesita en «Pedir un cambio», o la dueña manda «Solicitud: …» desde su WhatsApp personal. Al administrador le llega el aviso y la ve en /panel/solicitudes, con «Copiar para Claude» y los estados En marcha, Lista y No se hará; el negocio ve el estado y la respuesta. Una solicitud no cambia nada sola |
| BOT-RF-94 | **Crédito a la vista del negocio**: la pestaña Crédito muestra los días y dólares que quedan, el gasto por día y por mes y los tokens de hoy; la dueña escribe el saldo cuando carga |
| BOT-RF-95 | **El negocio elige la IA**: en Crédito, la dueña cambia entre Sonnet y Haiku y ve para cuántos días alcanza con cada una (aproximado). Opus ya no se ofrece; quien lo tenga lo sigue usando |
| BOT-RF-96 | **Encuesta después de la cita**: a la hora el bot pregunta si asistió. Si fue, pide una nota del 1 al 5 y cómo se siente; si no, qué pasó y qué otro día quiere. La cita queda «Atendida» o «No asistió» sola (el cobro no se toca). Una nota de 3 o menos, o una molestia, le avisa a la dueña que lo llame hoy. No usa Claude, vence a los 3 días y se cierra si la dueña le escribe al paciente |
| BOT-RF-97 | **Historial y opiniones**: lo que contó cada paciente aparece en su ficha, cita por cita, y en la pestaña Opiniones con el promedio. Si el paciente se borra, se borra también. El enlace de Google se ofrece a todos los que terminan, con nota alta o baja |
| BOT-RF-98 | **Todo a la dueña por WhatsApp**: cada mañana, las citas de hoy con quién confirmó y el número de quien falta; cada cita nueva, con cómo le fue la última vez; de noche, una sola pregunta («¿vinieron?») por los que no contestaron, que ella responde con «sí» o «Luis no» |
| BOT-RF-99 | **Mensajes cortos**, por negocio: una idea por mensaje, con las palabras de la dueña y sin frases de robot |
| BOT-RF-100 | **Qué ve cada negocio**: el administrador marca las pestañas de su panel. Una escondida no aparece en el menú ni se abre con su dirección |
| BOT-RF-101 | **Ubicación con botón**: si preguntan dónde están, el bot manda el consultorio con su dirección, cómo llegar y el botón «Abrir en Maps» (o todos, si no eligió). Si Claude contesta sin el enlace, se manda igual |
| BOT-RF-102 | **Varios pacientes a la misma hora**: en Horario se dice cuántos entran; el turno sigue libre hasta llegar a ese número y el bot no dice que está ocupado |
| BOT-RF-103 | **Días que no se trabaja ningún año** (por ejemplo 25/06): sin turnos, y el bot no anota pedidos para ese día |
| BOT-RF-104 | **Qué conviene sugerir**, escrito por el administrador: el bot lo nombra una vez, como consejo, después de resolver la pregunta y nunca ante una urgencia |
| BOT-RF-105 | **Asistente sin dinero**, por negocio: no ve pagos, cobros, crédito ni montos, y no puede cambiarlos |
| BOT-RF-106 | **Encendido al publicar**, una sola vez y solo en el negocio de Sentirse Única (pedido de Hugo): todo automático, mensajes cortos, ubicación con mapa, 6 pacientes por horario, 25/06 cerrado y asistente sin dinero. Si no hay un WhatsApp personal de la dueña, lo automático queda apagado. Lo que después se cambie en el panel manda (`bot/encendido.py`) |
| BOT-RF-107 | **Sesiones y cobro**: cuando un paciente termina la encuesta, o la dueña dice que vino, se le pregunta a ella por WhatsApp cuántas sesiones faltan, cada cuánto y cuánto cobró (una sola pregunta para varios pacientes, de 8:00 a 22:30). Contesta con sus palabras; el modelo económico lo pasa a datos y el bot le repite lo que anotó, por si quiere corregir. Queda en la cita, en la ficha del paciente y en Pagos |
| BOT-RF-108 | **«Ya te toca»**: dos días antes de la siguiente sesión, si el paciente no tiene cita, el bot lo invita a elegir día (plantilla toca_tu_sesion fuera de las 24 horas). Una vez por sesión; no a quien pidió no recibir recordatorios |
| BOT-RF-109 | **Cuentas por WhatsApp**: de noche, quién vino, quién no, cuánto entró por consultorio, qué cobro falta anotar y quién debe; el domingo, lo mismo de la semana |
| BOT-RF-110 | **Audios**: con la clave de Groq del negocio, el audio se pasa a texto y se contesta como un mensaje escrito. Solo se guarda el texto. Los de familia, contactos ignorados y chats en pausa no se envían a Groq |
| BOT-RF-111 | **Horas libres para la web**: `/web/<número>/horas` da los días y horas con lugar de cada consultorio, sin datos de pacientes. La reserva termina en WhatsApp, así el número queda comprobado |
| BOT-RF-112 | **Enlace personal**: al confirmar la cita, el paciente recibe un enlace a la web que lo saluda por su nombre y le muestra su próxima cita. Sin contraseña, y sin apellido, teléfono ni motivo de la consulta |
| BOT-RF-113 | **Citas para dos o más**: «para mí y para mi hija» deja una ficha y una cita para cada una, a la misma hora o a la que digan. Los avisos le llegan a quien escribió |
| BOT-RF-114 | **Antes de la sesión**: la doctora escribe «Antes de láser: no tomes sol tres días antes» y el bot lo manda una vez con la confirmación o el recordatorio. Si no dijo nada, el bot no inventa |
| BOT-RF-115 | **Videos**: con la clave de Groq del negocio, el bot saca tres imágenes del video y pasa a texto lo que se oye. El video no se guarda. Los de familia, contactos ignorados y chats en pausa no se abren |
| BOT-RF-116 | **Descanso si no se entrega**: si Meta rechaza una respuesta por falta de pago, el bot no gasta en Claude hasta que se vuelva a entregar. Guarda lo pendiente, avisa a quién escribirle a mano y contesta al volver, dentro de las 24 horas. Una plantilla rechazada no lo hace descansar, y a quien llega por un anuncio le sigue contestando |
| BOT-RF-117 | **La dueña le pregunta al bot por su agenda**: en el chat consigo misma del WhatsApp del negocio (texto o audio) o en el panel. Claude solo mira la agenda con herramientas de lectura: citas por día, hora o consultorio, un paciente, o quién espera respuesta. La respuesta llega como notificación a los celulares de la dueña y queda en el panel con el botón «Escribirle» de cada paciente. No habla de dinero y no contesta las notas que ella se deja |
| BOT-RF-118 | **Que nadie quede callado**: una respuesta que sale hasta 3 segundos después del mensaje de la persona es automática (anuncio de Facebook, app WhatsApp Business): el bot no se calla, no aprende de ella y completa lo que le falte. Si contestaron a mano y la persona vuelve a escribir, el bot espera los minutos elegidos y, si nadie sigue, contesta con toda la charla a la vista; un «gracias» no lo contesta. Con «vale también…» marcado, por negocio, hace lo mismo cuando el bot pasó el chat a la dueña o la persona es paciente antigua. No aplica a quien está en los contactos, a la familia ni al equipo. En la tarjeta del cliente, «reactivar» contesta en el momento lo pendiente |
| BOT-RF-119 | **Ningún consultorio sin su Google Maps**: si preguntan dónde es, o el bot nombra un consultorio, va su mensaje con la dirección y el botón «Abrir en Maps», sin el enlace a la vista. Se manda una vez por charla y por consultorio, o cada vez que lo pidan. Si el botón falla, va el enlace en el texto |
| BOT-RF-120 | **Mandar a la página web**: a quien pregunta por precios, tratamientos, promociones o reservas, la respuesta lleva pegado el botón «Ver en la página», que abre la parte de lo que preguntó. Una vez por charla, o cuando la pidan; nunca en una urgencia, un reclamo ni a quien escribió desde la página. No suma mensajes. Si el botón falla, va la dirección en el texto |
| BOT-RF-121 | **«Está caro»**, por negocio: el bot reconoce lo que la persona siente, le dice una cosa concreta que incluye el tratamiento y ofrece un paso chico o hace una pregunta. No inventa descuentos, no asusta, no apura y no ofrece otro tratamiento a quien dijo que está caro. Lo que incluye cada tratamiento se escribe en el panel. Las fuentes están en [docs/fuentes-esta-caro.md](docs/fuentes-esta-caro.md) |
| BOT-RF-122 | **Ningún precio inventado**, por negocio: antes de mandar un texto, unos botones o la imagen de servicios, se revisa cada monto y cada descuento. Si no está en la información del negocio, en lo aprendido de la dueña o en lo que ella le escribió a esa persona, Claude lo corrige una vez; si insiste, va un aviso fijo («se lo confirma la doctora»). Queda en Actividad. Los minutos y las sesiones no cuentan como precio. No revisa que el precio sea el de ese tratamiento, solo que esté en la lista |
| BOT-RF-123 | **Reservar en la página**, por negocio: el bot manda un enlace propio de cada persona. La página muestra solo días y horas con lugar que todavía no empezaron, pide nombre y apellido (correo opcional) y aceptar los términos, y la cita entra a la agenda: confirmada en los consultorios elegidos en el panel, «Por confirmar» en los demás. El bot escribe el resumen con el mapa y, a los pacientes nuevos, manda el QR de Cobros para pagar hasta un día antes; si no paga, la cita no se cancela sola. El comprobante que manda queda en Pagos para aprobar o rechazar, sin cambiar el estado de la cita. Quien llega sin enlace termina mandando un WhatsApp ya escrito, que entra igual |
| BOT-RF-124 | **Resolver desde «Hoy»**: en cada persona se puede dejar un comentario (queda en su tarjeta), tocar «Ya la agendé» y elegir día, hora y consultorio (la cita queda confirmada, o se mueve la que tenía, y salen solos la confirmación, el recordatorio y la encuesta), tocar «Ya vino» (queda «Atendida» y se manda la encuesta una hora después, hasta 7 días atrás) o quitarla de la lista. Quien vuelve a escribir vuelve a salir. Los que habían quedado solo como «Ya le confirmé» en los últimos 14 días salen aparte, para decir qué pasó |
| BOT-RF-125 | **«Hoy» es quien viene hoy**: la pantalla muestra solo las citas del día elegido, y con las flechas se ven los demás días. En «Pendientes» están quienes esperan respuesta, las citas por confirmar, los pagos por revisar y los que quedaron a medias; los avisos de esas personas abren esa pantalla. «Canceló» libera el horario y «No vino» aparece cuando ya pasó la hora; en los dos casos el bot le ofrece otro día, si los avisos de cita están encendidos |
| BOT-RF-126 | **«Pendientes» para llamar**: quien pide que le llamen, dice que ya es paciente, quiere cambiar su cita o tiene un caso que el bot no resolvió queda en la lista, con el motivo y lo que escribió, hasta que la dueña lo resuelva (o 7 días), aunque el bot haya seguido la charla. También salen quienes escribieron que quieren venir y, una hora después, no quedaron en ningún día. Una cita cuyo día puso el bot no sale en «Hoy». Cada persona tiene «Llamar» primero y las mismas opciones que en «Hoy» |
| BOT-RF-128 | **App del negocio**: en Android, un APK propio de cada empresa que abre el panel a pantalla completa y manda las notificaciones con su nombre y su ícono; en iPhone, el panel agregado a la pantalla de inicio desde Safari. Se instala desde `/app/<negocio>`. Lo que se publica en el panel se ve en la app sin instalar nada de nuevo; el APK solo se vuelve a armar si cambian el nombre, el ícono o la dirección |
| BOT-RF-129 | **Hablarle por la app**, por negocio: la lista de la mañana, los avisos de pacientes y las preguntas del bot a la dueña salen como notificación y quedan en «Mi bot», un chat donde ella contesta, pregunta por su agenda o pide un cambio. La notificación no muestra datos del paciente que no hagan falta con el celular bloqueado. Si ningún celular de la dueña recibe el aviso, va por WhatsApp como antes. Quien tiene rol Asistente no ve en ese chat lo que era para la dueña |
| BOT-RF-130 | **Entrar con huella o cara**: después de la primera entrada con contraseña, cada persona puede activar la huella o Face ID de su celular. La huella no sale del celular: el bot guarda solo una llave pública. Con la huella activada, el panel la vuelve a pedir tras 12 horas sin uso. Hasta 5 celulares por usuario, y una contraseña nueva puesta por el administrador las borra todas |
| BOT-RF-131 | **Logo y colores de cada empresa**: el administrador sube el logo en el panel y de ahí salen los dos colores y el ícono de la app; se pueden cambiar a mano, junto con el tipo de letra. El panel y la app quedan oscuros y con la marca del negocio, desde la pantalla de entrada. El logo se ve siempre entero: si es oscuro va sobre una placa clara, y si trae un fondo oscuro se le quita. Se guarda en la base, y al cambiarlo el anterior no se borra. Los textos se aclaran solos hasta que se lean bien. Sin activarlo, el panel se ve como siempre |
| BOT-RF-132 | **«Mi bot» hace lo que se le cuenta**, por negocio: en el chat del panel agenda, cambia de día, cancela, anota quién vino y quién no, guarda comentarios, quita de pendientes, corrige un nombre o un teléfono, cierra días y manda pedidos al administrador; la dueña también puede contar cobros y sesiones. Solo toca a quien encontró en ese mismo mensaje, y si hay dudas pregunta. Debajo de cada respuesta sale lo que de verdad quedó guardado, escrito por el código. Hasta 10 cambios por mensaje. Ese chat usa Sonnet; en el chat de WhatsApp consigo misma solo mira |
| BOT-RF-133 | **Hablarle en vez de escribir**, con la clave de Groq: un micrófono en «Mi bot» y en cada persona. Lo que dice vuelve escrito, con signos y con los nombres de los pacientes bien puestos. «Enviar» lo manda directo y «Leerlo antes» deja corregirlo. Hasta 3 minutos. El audio no se guarda |
| BOT-RF-134 | **Los avisos quedan en la app**: cada notificación se guarda y, al tocarla, abre a la persona: su número, qué quiere, lo último que escribió, y «Escribirle» y «Llamar». Al abrirlo pasa a «Leídos» y se borra a los 30 días; los que no se abren siguen en «Por leer». La asistente no ve los que son de la dueña |
| BOT-RF-135 | **Una sola pantalla, «Avisos»**: reemplaza a «Pendientes» en los negocios que usan la app. Arriba va lo **Urgente** (quien pidió que le llamen o un caso que el bot no resolvió), después los **Pendientes** (falta acordar el día, citas por confirmar, pagos por revisar), los avisos por leer y los leídos. La campanita cuenta lo que falta |
| BOT-RF-136 | **«Mi bot» en cada persona**: un cuadro chiquito, con micrófono, para contar en qué quedaron sin repetir el nombre. Si con eso queda resuelta, sale de la lista ahí mismo. «Ya le llamé» lo anota y la pasa de Urgente a Pendientes hasta que acuerden un día (si ya tiene cita, sale de la lista) |
| BOT-RF-137 | **Pedidos resueltos**: en «Pedir un cambio», lo ya hecho pasa a «Ya resueltos», aparte y plegado, con la respuesta. Lo puede marcar el administrador o la dueña. De noche no suena: queda en los avisos |
| BOT-RF-138 | **Agenda en el celular**: Día, Semana y Mes juntos en «Agenda», con cuántos pacientes hay cada día |
| BOT-RF-140 | **Agendar por el chat**, por negocio: a quien quiere una cita se le ofrece la página una vez. Si sigue por el chat, el bot pregunta de a uno lo que falta (motivo, consultorio, día, hora, nombre y apellido; ni el teléfono ni el correo), ofrece solo horas libres, resume con las condiciones y, con el sí, la cita entra a la agenda igual que desde la página, con su resumen, mapa y QR. Si a los 5 minutos de recibir la página no aparece en la agenda, el bot se lo ofrece por el chat, una sola vez; no lo hace si ya se está agendando ahí, si la atiende la dueña o si WhatsApp no entrega. Lo que no entra solo (llamada, domingo, dos personas) se anota con pedir_cita |
| BOT-RF-141 | **La app del administrador, «Empresas»**: el panel donde se manejan todas las empresas, en negro y grises, con su ícono y menú abajo. Arriba, cuántas están activas, las respuestas de hoy y las solicitudes; después, cada empresa con su ícono, su estado y sus días de crédito. Se instala desde `/app/panel`: en Android con un APK firmado y en iPhone desde Safari. Los paneles de los negocios y las páginas públicas no cambian |
| BOT-RF-142 | **El administrador entra con Face ID o huella**, después de la primera vez con la contraseña. Se vuelve a pedir tras 12 horas sin uso. La de un negocio no abre este panel, ni al revés. «Quitarla de todos» borra las huellas y cierra la sesión en los otros aparatos donde se activó |
| BOT-RF-143 | **Aviso de una sede**, opcional: la sexta parte de su línea en «Cómo llegar» del panel. Va siempre que se manda esa sede: la ubicación, el resumen de la reserva, la confirmación, el recordatorio del día y el de una hora antes. En Sentirse Única avisa que el 13 C de Top Center es otro consultorio; el bot también lo aclara si le preguntan, sin opinar de ese lugar |
| BOT-RF-144 | **Días a pedido y cada consultorio en sus días**, por negocio (`agenda.a_pedido`): en los días a pedido el bot y la página no ofrecen horas; si la persona lo pide, el bot anota su pedido como «Por confirmar», le manda el QR y guarda su comprobante en esa cita, y la dueña confirma. Además, no se puede anotar ni mover una cita a un consultorio en un día que no atiende, desde ningún lado. Si la persona no dijo el día, el bot pone uno de ese consultorio. En Sentirse Única: sábado y domingo en Top Center; INCOR y CIES, lunes, miércoles y viernes |
| BOT-RF-145 | **Escribir después de las 24 horas**: en «Escribir a un cliente» del panel, una casilla manda la plantilla `consulta_pendiente` («tu mensaje quedó sin respuesta») en vez del mensaje libre. Solo funciona si Meta ya la aprobó, cuesta unos USD 0,011 y queda en la conversación para que el bot siga cuando contesten |
| BOT-RF-146 | **El bot le escribe a un paciente cuando la dueña lo pide**: «pregúntale qué se le ofrece», «dile que sí». Escribe el mensaje, lo manda una vez y muestra el texto exacto. Cuando el paciente contesta, sigue el bot (también con pacientes antiguos, chats en pausa y contactos guardados en el celular) y a ella le llega un aviso; lo que dijo queda en «Mi bot». Pasadas 24 horas desde el último mensaje del paciente, WhatsApp no deja que el bot escriba primero: ella recibe un botón que abre su WhatsApp con el mensaje ya escrito y solo le da enviar, sin costo; al mandarlo, el bot sigue la charla igual. Si Meta aprobó la plantilla `mensaje_del_consultorio`, también puede elegir que lo mande el bot, y Meta lo cobra. Nunca a familia o proveedores, ni con un precio que no esté en la lista o que ella no haya dicho. También puede leer la conversación y dejar de contestarle a alguien, o volver a hacerlo |
| BOT-RF-147 | **Recordarle si no responde**: a lo que le escribió el bot o a lo que ella le escribió a mano. Con el botón de cada persona (1, 3, 6 horas o mañana) o diciéndoselo al bot, con el texto que quiera. Sale una sola vez, de 8:00 a 21:00 y antes de que se cumplan las 24 horas de WhatsApp. No sale si la persona contestó, si ya la agendó o la quitó de Pendientes, o si pidió no recibir recordatorios |
| BOT-RF-148 | **Darle órdenes desde donde esté**: el cuadro de «Mi bot», con micrófono, está en cada persona de «Avisos» y «Hoy», en su cita, su ficha y su tarjeta, y ya sabe de quién se habla y qué conversaron. Desde el chat consigo misma de WhatsApp, escrito o por audio, también hace lo que se le pide; sus notas sueltas las deja pasar |
| BOT-RF-149 | **Preparar mensajes para todos los pendientes**: «contacta a todos los pendientes y pregúntales en qué los podemos ayudar», o a las personas que nombre. El bot lee lo que conversó cada una y escribe un mensaje distinto, con su nombre y lo que dejó a medias, sin nombrar lo íntimo. Hasta 30 por vez. Deja afuera a familia y proveedores, a quien pidió no recibir recordatorios, y a quien está «En comunicación» (BOT-RF-153). Cada mensaje va a nombre de ella, en primera persona, y busca que la persona reserve. Preparar no manda nada |
| BOT-RF-150 | **Mandarlos con un solo sí**: ella los ve en «Mi bot», quita a quien no quiera, pide cambios o dice «mándalos». Salen de a uno, de 8:00 a 21:00, con el saludo de esa hora. No se le manda a quien escribió mientras tanto o ya se resolvió. Si el servidor se reinicia, sigue con los que faltan sin repetir. A quien pasó de 24 horas se lo manda ella con un toque, desde su WhatsApp y sin costo o elige que los mande el bot y Meta los cobra. Al final le dice a cuántos les escribió, y cuando contestan sigue el bot |
| BOT-RF-151 | **Mandarlos ella, de a uno**: cada mensaje preparado tiene «Mandar», que abre su WhatsApp con el texto escrito y solo le da enviar, sin costo. Cuando WhatsApp avisa que salió, queda como «Enviado». Si la persona contesta, sigue el bot. Si ella le escribe otra cosa, queda como «Ya le escribiste» y la atiende ella. También puede decirle al bot que mande los que faltan (BOT-RF-150) |
| BOT-RF-152 | **Dar por vencido**: botón en cada persona de Pendientes y en cada mensaje preparado, o diciéndoselo al bot. La persona sale de Pendientes, no se le escribe más (ni recordatorios ni mensajes preparados), se libera la cita que nadie confirmó y queda anotado en su tarjeta. Si vuelve a escribir, el bot le contesta, y a Pendientes vuelve solo si pide algo. Con una cita ya confirmada no se puede: primero se marca «Canceló» |
| BOT-RF-153 | **«En comunicación»**: a quien ella ya le escribió, le llamó o le dejó un comentario, o el bot le escribió porque ella lo pidió, sale de Pendientes y pasa a esa lista, aparte y sin sumar al contador. Apenas la persona contesta, vuelve a Pendientes. Las listas van del último que escribió al primero |

## 2. Cómo funciona

```mermaid
flowchart LR
    C[Clientes de cada empresa] -->|mensaje| M[Meta<br/>WhatsApp Cloud API]
    M -->|aviso firmado a /webhook/empresa| B[Servicio en Render]
    B -->|manual + conversación<br/>con la llave de esa empresa| IA[Claude]
    B <-->|empresas, chats, uso<br/>llaves cifradas| DB[(PostgreSQL<br/>en Neon)]
    B -->|respuesta| M
    H[Tú en el celular] -->|/panel| B
    D[Dueño de un negocio] -->|enlace de alta| B
    G[GitHub] -->|push a main con CI en verde| B
```

- **GitHub** guarda el código y corre las pruebas en cada push. No puede tener el bot prendido: un workflow de Actions dura minutos y no tiene una dirección pública.
- **Render** corre el servicio 24/7 y se actualiza solo con cada push a `main` que pase el CI.
- **Neon (PostgreSQL)** guarda las empresas, las conversaciones, el uso y las llaves, cifradas con la `CLAVE_MAESTRA`.
- **Render solo necesita 3 variables** (`DATABASE_URL`, `ADMIN_PASSWORD`, `CLAVE_MAESTRA`). Las llaves de cada empresa se cargan desde el panel.

Detalle en [docs/arquitectura.md](docs/arquitectura.md).

**Para sumar una empresa nueva:** [docs/empresas-nuevas.md](docs/empresas-nuevas.md), con el paso a paso y los límites de los planes gratis.

## 3. Cómo se usa

| Empresas | Detalle de una empresa | Enlace de alta (paso 3) |
|---|---|---|
| ![Lista de empresas](docs/capturas/empresas.jpg) | ![Detalle con crédito y verificación](docs/capturas/detalle.jpg) | ![Paso de la llave de Claude](docs/capturas/alta.jpg) |

1. **Agregar:** en el panel escribes el nombre del negocio y tocas **Crear y generar enlace**. Aparece el enlace con un botón **Enviar por WhatsApp**.
2. **Alta:** el dueño abre el enlace y sigue 6 pasos: su negocio, lo que el bot debe saber, la llave de Claude, los datos de Meta, conectar el webhook y enviar. Cada paso dice dónde está cada dato, y los botones **Probar** lo comprueban en el momento. El paso del webhook cambia solo a **Conectado** cuando Meta lo verifica. Si prefieres, lo llenas tú desde **Editar datos y llaves**.
3. **Prueba:** al enviar, la empresa queda **En prueba** y el bot solo le responde al dueño, que le escribe al número del negocio desde su celular personal.
4. **Publicar la app en Meta** (una vez por app): en Configuración de la app → Básica pones el ícono, la categoría y las dos direcciones que muestra el panel en **Conexión** (privacidad y borrado de datos). Después la publicas. Sin esto, Meta no le entrega al bot los mensajes reales.
5. **Verificar y activar:** tocas **Verificar todo** y **Enviar mensaje de prueba**, y luego **Activar para todos**. Si algo falla, el panel no deja activar y explica qué arreglar. Si Meta acepta un mensaje pero no lo puede entregar (por ejemplo, por la regla de las 24 horas), el motivo aparece en **Actividad**.
6. **Día a día:** la lista muestra cuántos días de crédito quedan por empresa. Cuando cargues más créditos en platform.claude.com, actualiza el saldo en el panel.
7. **Agenda del negocio:** en el detalle de la empresa, sección **Agenda del negocio**, creas un acceso para la dueña y otro para su asistente. El panel muestra una contraseña temporal una sola vez, con un botón para mandarla por WhatsApp. Ellas entran en `/negocio`, eligen su contraseña, cargan el horario y desde ahí manejan citas y pacientes.
8. **Su app:** en el detalle de la empresa, sección **Logo y colores de su panel y su app**, subes su logo y le mandas la dirección `/app/<negocio>` para instalarla ([guía](docs/app-negocio.md)).

## 4. Requisitos

- **Python 3.13** (la del CI). También se probó con 3.12.
- Las dependencias de [requirements.txt](requirements.txt), con versiones exactas. `tzdata` hace falta en Windows para la zona horaria de Bolivia.
- Cuentas tuyas: GitHub, Render y Neon.
- Cada empresa trae las suyas: Anthropic (platform.claude.com, con créditos) y una app de Meta con WhatsApp.

## 5. Cómo ponerlo a andar en tu PC (Windows, PowerShell)

```powershell
cd $env:USERPROFILE\Downloads\Bot-WhatsApp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m bot
```

En el `.env` basta con `ADMIN_PASSWORD` y `CLAVE_MAESTRA`. Sin `DATABASE_URL`, todo vive en memoria y se borra al cerrar, lo que sirve para mirar el panel. Abre `http://localhost:5000/` y entra con tu contraseña. Si PowerShell bloquea `Activate.ps1`, corre antes `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`.

Para que Meta llegue a tu PC mientras pruebas: `cloudflared tunnel --url http://localhost:5000`, y pon en `URL_PUBLICA` la dirección que te da.

## 6. Cómo correr las pruebas

```powershell
python -m pytest -v
```

- **En tu PC:** 104 passed y 16 skipped. Los saltados son los de PostgreSQL, que necesitan una base de prueba.
- **En el CI:** GitHub levanta un PostgreSQL temporal y corren las 120. El CI falla si alguna se salta.

Ninguna prueba usa la red: Meta, Claude y las verificaciones se reemplazan por dobles. [docs/pruebas.md](docs/pruebas.md) relaciona cada test con su requisito.

## 7. Cómo se despliega

1. Aplicas el parche y haces push: el CI corre las pruebas.
2. En Neon creas una base y copias su cadena de conexión.
3. En Render: **New → Blueprint** con este repositorio, y pegas `DATABASE_URL` y `ADMIN_PASSWORD`. La `CLAVE_MAESTRA` la genera Render.
4. Entras a `https://<tu-servicio>.onrender.com/` y agregas la primera empresa.

Paso a paso, con una comprobación después de cada paso y los problemas frecuentes: [docs/despliegue.md](docs/despliegue.md).

## 8. Estructura del proyecto

```
bot/
  app.py            armado de la app y webhook de cada empresa (/webhook/<slug>)
  panel.py          panel del administrador (/panel)
  negocio.py        panel de cada negocio (/negocio): agenda, citas, pacientes y horario
  reservas.py       reservas por WhatsApp: turnos libres, adelanto, comprobante, vencimiento (v3.1)
  app_android.py    la app de cada negocio: su paquete, su firma y su APK (v3.45)
  huella.py         entrar con huella o cara, con WebAuthn (v3.45)
  marca.py          colores y letra de cada negocio (v3.45)
  logos.py          el logo: que se vea entero sobre lo oscuro, su ícono y sus colores (v3.45)
  ordenes.py        lo que «Mi bot» puede hacer cuando la dueña se lo cuenta (v3.46)
  tandas.py         los mensajes que el bot prepara para varios pacientes y que ella aprueba (v3.52)
  encargos.py       a quién le escribió el bot porque ella lo pidió, qué falta que conteste y cuándo recordarle (v3.51)
  bandeja.py        los avisos guardados: por leer y leídos (v3.46)
  agenda.py         accesos, citas, pacientes y horario del negocio
  alta.py           enlace de alta (/alta/<token>)
  servicios.py      atención de un mensaje de principio a fin
  reglas.py         todas las reglas; funciones puras, sin red ni base
  almacen.py        empresas, chats, uso y eventos (memoria o PostgreSQL)
  empresas.py       formularios, llaves cifradas y enlaces
  verificaciones.py pruebas reales contra Claude y Meta
  tablero.py        resumen de cada empresa para el panel
  manual.py         arma el manual de cada empresa
  cifrado.py        cifrado de llaves con la CLAVE_MAESTRA
  seguridad.py      contraseña, sesión, CSRF y límite de intentos
  whatsapp.py       envío y consultas a la Cloud API de Meta
  asistente.py      llamada a Claude (cuenta los tokens)
  config.py         variables de entorno
  formato.py        dinero, fechas y tiempos en las pantallas
  templates/        pantallas (Jinja)
  static/           estilos y JavaScript
tests/              120 tests y conftest.py con los dobles
docs/               arquitectura, despliegue, decisiones, pruebas, cambios, glosario y capturas
instrucciones.md    plantilla común del manual (vale para todas las empresas)
render.yaml         cómo Render crea y arranca el servicio
.python-version     versión de Python que usa Render (3.13, la misma del CI)
.github/workflows/ci.yml   pruebas en cada push, con PostgreSQL real
```

**Regla de arquitectura:**

- **Las rutas solo reciben:** `app.py`, `panel.py` y `alta.py` comprueban firma, sesión y CSRF, y llaman a `servicios`, `empresas` o `verificaciones`. No deciden reglas.
- **`reglas.py` es el único lugar de las reglas:** firma, recorte, pausa, estimación de crédito y formatos. Recibe datos ya leídos y no toca la red ni la base.
- **`ahora` es un parámetro** de todo lo que depende del tiempo: la app pasa la hora real y los tests, la suya.
- **Lo externo entra por parámetros:** almacén, clientes de Meta y de Claude, verificador y reloj. Así los tests usan dobles.
- **Las llaves solo existen descifradas en memoria,** en el momento de usarlas.

## 9. Lo que no se hizo o queda provisional

- **El número de tu mamá: pendiente** (D-05). Hoy cada empresa conecta un número de Meta. Para el número que ya usa la app de WhatsApp Business falta decidir entre un proveedor con coexistencia o un número aparte.
- **Neon gratis: 100 horas de cómputo por proyecto al mes** (C-47). Si se agotan, la base se apaga y el bot no responde. El bot avisa desde las 95 horas (BOT-RF-83); entonces se pasan los datos a un proyecto nuevo con «Import data» de Neon y se cambia `DATABASE_URL` en Render.
- **Saldo estimado, no leído** (D-15). Anthropic no deja leer el saldo por API en cuentas individuales. El panel cuenta los tokens y resta del saldo que cargaste; actualízalo cuando recargues.
- **Solo texto** (D-08): audios, fotos y stickers reciben un aviso fijo.
- **Las respuestas que el dueño escribe desde su celular no entran al historial.** Depende de la coexistencia (D-05).
- **Aviso al dueño [PROVISIONAL]:** WhatsApp solo deja mandar mensajes libres a quien escribió al negocio en las últimas 24 h. Si no, el aviso falla y el motivo queda en Actividad. Para que siempre llegue haría falta una plantilla aprobada por Meta.
- **El token de verificación queda en los registros de Render** (D-24): Meta lo manda dentro de la dirección. Solo sirve para verificar el webhook, no para mandar ni leer mensajes. Cámbialo desde el panel después de conectar.
- **Render gratis se duerme** tras 15 min sin tráfico: el primer mensaje después tarda alrededor de un minuto (D-02).
- **Un solo administrador** (D-20): una contraseña para todo el panel de administración. Los negocios tienen sus propios accesos, pero solo a su agenda (BOT-RF-21).
- **La agenda, etapa 1:** las citas las cargan la dueña o la asistente. Que el bot ofrezca turnos, cobre el 50% y avise a la asistente es la etapa 2 (D-27, D-28). Las cuentas por mes y los recordatorios, la etapa 3.
- **Sin notas clínicas en la agenda:** solo nombre, teléfono, servicio y pagos. Los datos de salud no se guardan aquí.
- **La app del administrador (v3.48):** falta probarla en el iPhone de Hugo, con Face ID de verdad ([guía](docs/app-panel.md)).
- **La app (v3.45):** falta probarla en un Tecno y en un iPhone de verdad. No está en Play Store ni en la App Store, y sin internet no abre ([límites](docs/app-negocio.md#límites)).
- **«Mi bot» que hace cosas (v3.46):** falta probarlo con la voz de la dueña en su celular. No le escribe a un paciente por ella ni cambia lo que dice el bot: eso lo manda como pedido al administrador.
- **Decisiones y cambios:** [docs/decisiones.md](docs/decisiones.md) y [docs/cambios.md](docs/cambios.md).

## 10. Declaración de uso de IA

Punto de partida verificable: el código, las pruebas, el diseño y esta documentación los propuso Claude (Anthropic), en claude.ai, entre el 07/11/2026 y el 08/11/2026. Lo que tú revises, cambies, pruebes y subas lo cuentas en tu párrafo, solo con lo que es cierto. Guía de qué contar:

- **Qué herramienta** usaste (nombre y, si lo sabes, el modelo).
- **Para qué parte**: código, tests, documentación, despliegue o revisión.
- **Qué hizo la IA y qué hiciste tú**: si la IA explicó, propuso o revisó, y si tú lo escribiste, lo adaptaste, lo probaste o lo subiste.
- **Que revisaste y puedes explicar** lo que lleva tu nombre.

**Hugo Zúñiga:** *(pendiente: lo escribes tú)*
