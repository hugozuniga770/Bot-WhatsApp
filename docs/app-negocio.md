# La app de cada negocio

- Proyecto: Bots de WhatsApp con Claude · Responsable: Hugo Zúñiga · Versión: v3.46 (31/12/2026)
- Requisitos: BOT-RF-128 a 138 ([README](../README.md#1-qué-hace)) · Cambios: C-78 a C-87 · Decisiones: D-59 a D-69
- El armado del APK está en el repositorio privado `app-negocios`
- La del administrador, donde se manejan todas las empresas, es otra: [app-panel.md](app-panel.md)

La app es el panel del negocio (`/negocio`) puesto en el celular, con su logo, sus colores, su ícono y sus notificaciones.
**Lo que se publica en el bot aparece solo en la app**, sin instalar nada de nuevo.

![Entrar, Hoy, Mi bot y Agenda, con datos inventados](capturas/app.jpg)

## Instalarla

La dirección es siempre `/app/<negocio>`. Para Sentirse Única: https://bots-whatsapp-fbx9.onrender.com/app/sentirse-unica

| | Android | iPhone |
|---|---|---|
| 1 | Abrir la dirección en Chrome y tocar **Bajar la app** | Abrir la dirección en **Safari** (iOS 16.4 o más nuevo) |
| 2 | Abrir el archivo y permitir instalar desde Chrome | Tocar **Compartir → Agregar a inicio** |
| 3 | **Instalar** y abrir la app | Abrirla desde ese ícono, no desde Safari |
| 4 | Entrar con usuario y contraseña | Igual |
| 5 | En «Hoy»: **Activar** (huella) y **Activar notificaciones** | Igual, con Face ID |

![La página para instalar, en Android y en iPhone](capturas/app-instalar.jpg)

## Qué hace

- **Hoy, Agenda, Mi bot y Pacientes** abajo; lo demás está en **Más**. Las pestañas escondidas para ese negocio tampoco salen aquí.
- **Mi bot:** el chat donde el bot le habla a la dueña. Ahí contesta («5 más, cada semana, 250 por QR»), pregunta por su agenda o
  pide un cambio («Solicitud: …»). Se guardan los últimos 40 mensajes.
- **Avisos:** salen como notificación del celular. Si no le llegó a **ningún** celular de la dueña, el aviso va por WhatsApp como
  antes. Los mensajes a los pacientes no cambian.
- **La campanita**, arriba, cuenta lo que falta atender y abre «Avisos».
- **Copias:** los avisos de pacientes siguen llegando por WhatsApp a las personas de la lista de copias.

## Contarle a «Mi bot»

Desde la v3.46, en **Mi bot** se le cuenta lo que pasó, como a una asistente, y él lo anota.

![Hablarle, leerlo antes de mandar y ver lo que quedó hecho, con datos inventados](capturas/app-mi-bot.jpg)

1. Toca el **micrófono** y habla. La primera vez el celular pide permiso: **Permitir**.
2. Toca **Enviar**. Si quieres revisarlo primero, toca **Leerlo antes**, corrige y envía. La **X** lo descarta.
3. Debajo de la respuesta, con una marca verde, sale **lo que quedó guardado de verdad**. **Ver** abre la cita.

| Se le dice | Qué hace |
|---|---|
| «Llamé a Ana y quedamos el lunes a las seis y media» | Agenda, o cambia la cita que tenía. A Ana le llega la confirmación |
| «Luis no vino», «Marta canceló», «Rita sí vino» | Lo marca en la agenda |
| «Ana está de viaje, vuelve el martes» | Lo guarda como comentario en su tarjeta |
| «El viernes no atiendo» | Cierra ese día y dice quiénes ya tenían cita |
| «¿Quién viene mañana?» | Contesta |
| «Escríbele a Ana y pregúntale qué se le ofrece» | Le escribe, sigue la charla y avisa cuando Ana contesta |
| «Contacta a todos los pendientes y ofréceles ayuda» | Lee cada conversación y prepara un mensaje para cada uno |
| «Si Ana no responde, recuérdale en tres horas» | Le manda un recordatorio, una sola vez |
| «¿Qué dijo Ana?» | Le cuenta la conversación |
| «A Ana le contesto yo» | El bot se calla con ella |
| «Que el bot ya no ofrezca láser» | Se lo manda como pedido al administrador |

Si falta el día o hay dos personas con un nombre parecido, pregunta antes de hacer nada. Llamar sí es cosa de ella.
En el chat de WhatsApp consigo misma también hace lo que se le pide, escrito o por audio, y la respuesta le llega como notificación.

**A varios a la vez.** Los mensajes salen en una lista, en «Mi bot», a nombre de ella y con la idea de que la persona reserve. Son hasta 30 por vez.

1. Toca **Mandar** en el primero: se abre su WhatsApp Business con el texto escrito, y le da enviar.
2. Vuelve a la app: ese mensaje dice **Enviado**, y sigue con el próximo.
3. Cuando la persona contesta, sigue el bot.

Si no quiere ir de a uno, toca **Que los mande tu bot** o le dice «mándalos»: salen solos, de 8:00 a 21:00. Para cambiar uno: «el de Ana que diga…».

![Los mensajes preparados, con datos inventados](capturas/app-contactar-pendientes.jpg)

**Pasadas 24 horas** desde el último mensaje del paciente, WhatsApp no deja que el bot le escriba primero. Lo manda ella con
**Mandar** (o **Mandarlo yo, gratis**, si pidió uno solo), sin costo. Si lo cambia por otra cosa, la atiende ella. La otra opción es **Que lo mande el bot**: Meta cobra de 1 a 7 centavos de dólar por mensaje. Sale solo si ella lo elige.

## Avisos

Todo lo que suena en el celular queda también aquí, y al tocar la notificación se abre la persona. Reemplaza a «Pendientes».

![Avisos, una persona resuelta, un aviso abierto y la semana, con datos inventados](capturas/app-avisos.jpg)

- **Urgente: llámales:** quien pidió que le llamen, o un caso que el bot no pudo resolver.
- **Pendientes:** quien quiere venir y no quedó en un día, las citas por confirmar y los pagos por revisar. Primero, el último que escribió.
- **En comunicación:** a quien ya le escribió, le llamó o le dejó un comentario. No cuenta como pendiente. Cuando la persona contesta, vuelve sola a Pendientes.
- **Por leer** y **Leídos:** al abrir un aviso pasa a «Leídos», y ahí se queda 30 días. El que no se abre sigue en «Por leer».

En cada persona está qué quiere, **Llamar**, **Escribirle** y **Cuéntame o pídeme**, que es «Mi bot» en chiquito: se le cuenta o se le pide ahí mismo,
sin decir el nombre, y si quedó resuelto sale de la lista. Si se le pide que escriba, debajo se ve qué mandó y si ya contestaron.
**Recordarle si no responde** deja puesto un recordatorio. El mismo cuadro está en «Hoy», en la cita, en la ficha y en la tarjeta.

![Pedirle que le escriba, y el recordatorio, con datos inventados](capturas/app-escribirle.jpg)

**Ya le llamé** la pasa a «En comunicación» hasta que acuerden un día. En **Más opciones** siguen los botones de antes.

**Dar por vencido** es para quien no está interesado: sale de Pendientes y no se le escribe más. Si vuelve a escribir, el bot le contesta, y a Pendientes
vuelve solo si pide algo.

![Pendientes, En comunicación y Dar por vencido, con datos inventados](capturas/app-en-comunicacion.jpg)

## Agenda

**Día**, **Semana** y **Mes** están juntos arriba. Semana y Mes muestran cuántos pacientes hay cada día; al tocar un día se ve quiénes son.

## Pedir un cambio

Cuando un pedido está hecho pasa a **Ya resueltos**, abajo, con la respuesta. También se puede marcar a mano con **Ya está resuelto**.

## Sumar la app a otra empresa

1. En el panel, abre la empresa y ve a **Logo y colores de su panel y su app**.
2. Marca **Usar su logo y sus colores**, sube el logo (PNG, JPG o WEBP, hasta 2 MB) y guarda. De ahí salen los dos colores y el ícono.
3. Toca **Ver cómo queda**. Si quieres, cambia los colores o la letra a mano.
4. En **Recordatorios a la dueña y solicitudes**, marca que le hable por la app. Con eso «Pendientes» pasa a ser «Avisos».
   Para que «Mi bot» también haga cambios, marca **En ese chat del panel, el bot también hace lo que le pide**. El micrófono sale si la
   empresa tiene su clave de Groq.
5. **iPhone:** ya está. Mándale la dirección `/app/<negocio>`.
6. **Android:** arma su APK como dice el README de `app-negocios`, fírmalo, guárdalo en `bot/static/app/<negocio>.apk` y agrega su
   paquete y su firma en `bot/app_android.py`. Mientras no tenga APK, la página enseña a agregar el panel desde Chrome.

![Tres empresas inventadas: el mismo diseño con otro logo y otros colores](capturas/app-otras-empresas.jpg)

### Qué pasa con el logo

| Cómo es el logo | Cómo se ve |
|---|---|
| Claro, con fondo transparente | Directo sobre el fondo oscuro |
| Oscuro (negro, azul marino), con fondo transparente | Entero, sobre una placa clara |
| Con fondo blanco o de color | Entero, sobre una placa de ese color |
| Con fondo oscuro propio | Se le quita el fondo para que no quede un recuadro |

Se guarda en la base de datos, no en el disco de Render, que se borra en cada publicación. Al cambiarlo, el anterior no se borra.
El logo de Sentirse Única es el de su página web y viene con el bot (`bot/static/marcas/`).

## Seguridad

- **Huella y Face ID:** la huella no sale del celular. El bot guarda solo una llave pública, que no sirve para entrar en otro lado.
- **12 horas:** con la huella activada, el panel la pide de nuevo si nadie lo usó en 12 horas.
- **Si se pierde el celular:** en el panel, dale a esa persona una contraseña nueva. Eso borra todas sus huellas.
  Si todavía tiene otro celular con la app, puede quitarlas ella misma en **Más → Contraseña y huella**.
- **Celular bloqueado:** la notificación no muestra montos ni la nota de la encuesta; eso se ve al abrir la app.
- **Rol Asistente:** en «Mi bot» no ve lo que era solo para la dueña.
- **Lo que se le dicta:** el audio va a Groq para pasarlo a texto, junto con los nombres de los pacientes cercanos para escribirlos bien.
  El bot no guarda el audio.
- **La llave con la que se firma el APK no está en GitHub.** Si se pierde, no se puede actualizar la app instalada: hay que
  desinstalarla e instalar otra.

## Cuándo hay que instalar de nuevo

| Cambio | ¿Instalar otra vez? |
|---|---|
| Pantallas, textos, colores, logo de adentro, avisos | No |
| Nombre o ícono en el celular | Sí, en Android con un APK nuevo; en iPhone, borrar el ícono y agregarlo otra vez |
| Dirección del bot | Sí, y además hay que volver a activar huellas y notificaciones |

## Problemas frecuentes

| Qué pasa | Qué hacer |
|---|---|
| En Android sale la barra del navegador arriba | Abrir la app con internet y esperar unos segundos. Si sigue, revisar que la firma del APK esté en `bot/app_android.py` |
| El micrófono no aparece o no graba | Sin clave de Groq no aparece. Si no graba: Ajustes → Aplicaciones → Chrome → Permisos → **Micrófono**; en iPhone, Ajustes → Safari → **Micrófono** |
| «Mi bot» dice que no cambió nada | Decirlo otra vez con el nombre, el día y la hora. Nada queda a medias: lo que se guardó sale con la marca verde |
| No llegan los avisos | En «Hoy», **Activar notificaciones**. En Android, además: Ajustes → Aplicaciones → la app y Chrome → Batería → **Sin restricciones** (los Tecno cierran las apps de fondo) |
| Le siguen llegando por WhatsApp | Ningún celular de la dueña tiene las notificaciones activadas, o el que las tenía ya no las recibe |
| No ofrece la huella | El celular tiene que tener una huella, cara o PIN de bloqueo. En iPhone, abrir la app desde el ícono |
| Android no deja instalar | Permitir **Instalar apps desconocidas** a Chrome |

## Límites

- **iPhone sin App Store:** se instala desde Safari y no vence. Una app en la App Store cuesta USD 99 al año y pasa por la revisión de Apple.
- **Android sin Play Store:** Google va a pedir que quien publica apps por fuera esté verificado, empezando por algunos países.
  Hay que revisarlo antes de sumar otra empresa.
- **Sin internet no abre:** la agenda está en el bot, no en el celular.
