# Plan: que el bot responda en TikTok (mensajes y comentarios)

Fecha: 29/11/2026 · Estado: **código listo en la v3.22 (C-48); falta que TikTok apruebe la app** · Al 21/12/2026: perfil de desarrollador y app «Bots Hugo Zuniga» enviados, @sentirseunica en verificación. Comment-to-Message (DM a quien comenta) no está disponible en Bolivia: solo EE. UU., Vietnam, Indonesia y Tailandia · Empresa piloto: Sentirse Única (@sentirseunica)

## Resumen

Sí se puede, por la vía oficial de TikTok (TikTok API for Business). Hay dos partes con trámites distintos:

| Parte | API de TikTok | Qué permite | Trámite |
|---|---|---|---|
| **Mensajes directos** | Business Messaging API | Recibir los mensajes por webhook y responder desde el bot. También "Comment-to-Message": cuando alguien comenta con intención («info», «precio»), mandarle un mensaje directo | App aprobada + **revisión de seguridad de datos (DSPR)**. TikTok la empieza hasta 10 días hábiles después del formulario. La cuenta tiene que ser **Business verificada** o con **acceso avanzado** |
| **Comentarios** | Accounts API (Organic API) | Leer comentarios de los videos (webhook `comment.update`), responderlos (`/business/comment/reply/create/`, hasta 1200 letras) y ocultarlos | App aprobada con los permisos de comentarios y un ticket para configurar el webhook |

Bolivia entra en "resto del mundo": no hace falta la revisión extra de Estados Unidos (no se pide EE. UU. en la solicitud, así sale más rápido). Fuente: [Access to Business Messaging API](https://business-api.tiktok.com/portal/docs/access-to-business-messaging-api/v1.3).

**No se usan bots no oficiales** (navegador automático, apps que «leen» TikTok): violan las reglas de TikTok y pueden hacer que cierren la cuenta.

## Paso 0 — Hoy mismo, sin código (TikTok Business en la app)

1. En la app de TikTok de tu mamá: pasar @sentirseunica a **cuenta de empresa** (si todavía no lo es) → Ajustes → Cuenta → Cambiar a cuenta de empresa.
2. Herramientas para empresas → **Mensajes automáticos**:
   - Mensaje de bienvenida: «¡Hola! Gracias por escribir a Sentirse Única 💜 Para información, precios y agendar, escríbenos al WhatsApp 75013150: te respondemos al toque 👉 wa.me/59175013150».
   - Respuestas por palabra clave: «info», «precio», «cuánto», «dónde», «ojeras», «peso» → el mismo mensaje con el WhatsApp.
3. En la biografía, el enlace a WhatsApp.

Así, mientras TikTok aprueba la API, la gente de TikTok termina en WhatsApp, donde el bot ya responde.

## Paso 1 — Cuentas y permisos (Hugo, 1 día + espera de TikTok)

1. **Verificar la empresa** en TikTok (Ajustes → Verificación de la empresa). La API de mensajes solo funciona con cuentas Business verificadas (VBA) o con acceso avanzado.
2. Crear la **cuenta de desarrollador** en [TikTok API for Business](https://business-api.tiktok.com/portal) (con el correo de Hugo, para usarla con todas las empresas del bot).
3. Crear la **app de desarrollador** con:
   - Permisos de la Accounts API (perfil, videos, comentarios: leer, responder, ocultar).
   - Los permisos que TikTok pide para entrar a Business Messaging: "Ad Account Management", "CTX Events Management" y "Measurement".
   - Las direcciones: `https://bots-whatsapp-fbx9.onrender.com/tiktok/vuelta` (al conectar la cuenta) y `https://bots-whatsapp-fbx9.onrender.com/webhook/tiktok` (avisos).
   - La política de privacidad y la página para borrar datos que ya existen (`/privacidad/<slug>` y `/eliminar-datos/<slug>`).
4. Llenar el **formulario de acceso a Business Messaging** (sin EE. UU.) y contestar el cuestionario de seguridad que llega por correo ("TikTok/ByteDance Third-Party Due Diligence Questionnaire"). Conviene describir lo que ya hace el bot: llaves cifradas, panel con contraseña, borrado de datos a pedido y sin vender datos.
5. Pedir por ticket la configuración del webhook de comentarios (`comment.update`).

**Riesgo:** TikTok no da plazos. La parte de comentarios suele salir antes que la de mensajes.

## Paso 2 — Código (se puede hacer mientras TikTok revisa; ~1 a 2 días)

Igual que se hizo con Messenger e Instagram, TikTok entra como un canal más:

1. `bot/tiktok.py` — cliente de la API:
   - Conectar la cuenta con OAuth: código → token y renovación automática del token.
   - Mensajes: `/business/message/send/` (texto e imagen, con `direct_reply` para responder a un comentario), lista de conversaciones y mensajes, subir y bajar imágenes, `/business/message/capabilities/get/`.
   - Comentarios: `/business/comment/list/`, `/business/comment/reply/create/` y ocultar comentario.
2. **Webhook** `/webhook/tiktok`:
   - Revisar la firma de TikTok con el secreto de la app y responder 200 enseguida. TikTok reintenta hasta 72 horas, así que cada aviso se procesa una sola vez (como ya pasa con `es_nuevo`).
   - `im_receive_msg` → la misma atención que WhatsApp (ráfagas, fotos, pacientes, pedir cita, pasar a la dueña), canal `tiktok`, destino `tt:<id>`.
   - `im_receive_high_intent_comment` → mensaje directo a esa persona (Comment-to-Message).
   - `comment.update` → atención de comentarios (abajo).
3. **Comentarios públicos**, con reglas propias porque los ve todo el mundo:
   - Solo se responden los que piden información («info», «precio», «cuánto», «dónde», «quiero», una pregunta). No se responden emojis sueltos, saludos, insultos ni spam.
   - La respuesta pública es corta y nunca trae datos de salud ni precios de tratamientos médicos. Por ejemplo: «¡Hola! Te escribimos por mensaje 💬 o escríbenos al WhatsApp 75013150». El detalle va por mensaje directo (Comment-to-Message) o por WhatsApp.
   - Una respuesta por persona y por video. Nada a los comentarios de la propia cuenta. Hay un tope por hora.
   - Quedan en la Actividad del panel y se pueden apagar.
4. **Panel**:
   - En Canales, botón «Conectar TikTok» (OAuth) y estado de la conexión.
   - Interruptores «Mensajes de TikTok» y «Comentarios de TikTok».
   - La verificación del token en «¿Funciona todo?».
   - Tarjetas de clientes con el canal TikTok.
5. **Reglas**: `NOMBRES_CANAL["tiktok"] = "TikTok"`, el límite de largo por mensaje, el trato y lo que se dice en cada canal.
6. **Pruebas** con TikTok simulado (webhook, firma, ráfagas, comentarios filtrados, tope por hora) y documentación (BOT-RF nuevos, C-34, D-53).

## Paso 3 — Conectar la cuenta de tu mamá (30 minutos)

1. Con TikTok ya aprobado: en el panel → Canales → «Conectar TikTok» → tu mamá (o Hugo con su sesión) entra con @sentirseunica y acepta los permisos.
2. Configurar el webhook de mensajes desde el panel (`/business/webhook/update/`) y revisar que llegue el aviso de prueba.
3. Probar con una cuenta de prueba: un mensaje directo, un comentario «info» en un video y un comentario cualquiera, que no debe recibir respuesta.

## Paso 4 — Salir a producción y vigilar

- Primera semana: revisar la Actividad todos los días y ajustar el filtro de comentarios.
- El gasto en Claude sube con los mensajes de TikTok: revisar el saldo.
- Si TikTok rechaza Business Messaging: quedan los comentarios (Accounts API) más los mensajes automáticos del Paso 0, que mandan a WhatsApp.

## Qué necesito de Hugo

1. Que tu mamá pase @sentirseunica a cuenta de empresa y la verifique, o que me pase la sesión para hacerlo desde la compu.
2. Visto bueno para crear la cuenta de desarrollador de TikTok y mandar la solicitud a nombre de Hugo, con sus datos de contacto.
3. Visto bueno para empezar el código del Paso 2 ya, sin esperar la aprobación.

## Fuentes

- [Access to Business Messaging API](https://business-api.tiktok.com/portal/docs/access-to-business-messaging-api/v1.3): regiones, revisiones, cuentas aceptadas.
- [Business Messaging API reference](https://business-api.tiktok.com/portal/docs/business-messaging/v1.3): endpoints de mensajes, webhooks y Comment-to-Message.
- [What's New (API for Business)](https://business-api.tiktok.com/portal/docs/whats-new/v1.3): endpoints de comentarios (`/business/comment/list/`, `/business/comment/reply/create/`, webhook `comment.update`) e `im_receive_high_intent_comment`.
