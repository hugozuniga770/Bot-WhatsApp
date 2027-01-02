# Arquitectura

- Proyecto: Bots de WhatsApp con Claude · Responsable: Hugo Zúñiga
- Fecha: 08/11/2026 · Versión: v3.0
- Relacionados: [README](../README.md) · [Despliegue](despliegue.md) · [Decisiones](decisiones.md) · [Pruebas](pruebas.md)

## 1. Componentes

| Componente | Archivo | Responsabilidad |
|---|---|---|
| Webhook | `bot/app.py` | `GET/POST /webhook/<slug>`: verifica el token y la firma de **esa** empresa, responde 200 y atiende en un hilo |
| Panel | `bot/panel.py` | `/panel`: lista, detalle, verificar, prueba, estado, saldo, editar, enlaces. Desde la v3.48 es también la app «Empresas» (`marca.PANEL`, `static/panel.css`) y se entra con contraseña, Face ID o huella |
| Alta | `bot/alta.py` | `/alta/<token>`: formulario de 6 pasos, pruebas en vivo, estado del webhook |
| Atención | `bot/servicios.py` | Un mensaje de principio a fin: estado → duplicado → ignorado → modo prueba → pausa → Claude → envío → derivación → uso |
| Reglas | `bot/reglas.py` | Funciones puras: firma, mensajes, recorte, pausa, formatos, crédito, serie diaria |
| Datos | `bot/almacen.py` | Empresas, enlaces, chats, pausas, uso, actividad y eventos (memoria o PostgreSQL) |
| Empresas | `bot/empresas.py` | Leer formularios, cifrar llaves, crear y buscar enlaces |
| Verificaciones | `bot/verificaciones.py` | Pruebas reales: Claude (llave, modelo, crédito), número y calidad, token, App ID y App Secret, webhook |
| Tablero | `bot/tablero.py` | Resumen de una empresa: salud, crédito, serie de 14 días, actividad |
| Manual | `bot/manual.py` | Plantilla común (`instrucciones.md`) + datos de la empresa |
| «Mi bot» | `bot/preguntas.py`, `bot/ordenes.py` | Lo que la dueña pregunta (solo mira) y lo que cuenta o pide (cambia la agenda y le escribe a pacientes). Los mensajes pedidos y sus recordatorios: `bot/encargos.py`. Los mensajes para varios: `bot/tandas.py`. Quién espera y con quién ya está en comunicación: `bot/pendientes.py`. Las reglas de cada cambio están en `ordenes.py`, no en el manual |
| Avisos | `bot/bandeja.py`, `bot/notificaciones.py` | Los avisos guardados, por leer y leídos; la notificación del celular |
| Agendar por el chat (v3.47) | `bot/reserva_chat.py` | Herramientas `ver_horas_libres` y `agendar_cita`, qué preguntar y el mensaje de los 5 minutos. A quién se espera queda en la empresa (`sin_reservar`); si el servicio se reinicia, lo revisan el arranque y la tarea de cada 15 minutos |
| Seguridad | `bot/seguridad.py`, `bot/cifrado.py` | Contraseña, sesión, CSRF, límite de intentos; cifrado Fernet con la `CLAVE_MAESTRA` |
| Salidas | `bot/whatsapp.py`, `bot/asistente.py` | Graph API de Meta; API de Claude (devuelve texto y tokens) |

## 2. Recorrido de un mensaje

```mermaid
sequenceDiagram
    participant C as Cliente
    participant M as Meta
    participant A as app.py
    participant S as servicios.py
    participant D as Almacén
    participant IA as Claude
    C->>M: "¿Cuánto cuesta?"
    M->>A: POST /webhook/boutique (firmado)
    A->>D: empresa por slug + App Secret (descifrado)
    A->>A: firma_valida, extraer_mensajes
    A-->>M: 200 ok (al instante)
    A->>S: atender(empresa, mensaje, ahora) en un hilo
    S->>D: es_nuevo / pausado_hasta / historial
    S->>IA: manual de la empresa + últimos 20 mensajes (llave de la empresa)
    IA-->>S: respuesta + tokens
    S->>D: sumar_uso(día de Bolivia, tokens)
    S->>M: enviar_texto
    M->>C: respuesta
```

Al mismo webhook llegan los **avisos de estado** de los mensajes que mandó el bot. Los de enviado, entregado y leído se ignoran. Los de **no entregado** (`failed`) pasan a `servicios.registrar_falla`, que deja en la Actividad un error con el motivo explicado (`reglas.texto_de_falla`), una sola vez aunque Meta lo repita (BOT-RF-09).

Antes de llamar a Claude, `atender` corta en este orden:
1. Empresa pausada o sin datos: no responde.
2. Mensaje repetido: no responde.
3. Número ignorado: no responde.
4. Empresa en prueba y el que escribe no es el dueño: no responde.
5. Chat en pausa: no responde.
6. Audio, foto o sticker: manda el aviso fijo.

## 3. Alta de una empresa

```mermaid
sequenceDiagram
    participant H as Hugo (panel)
    participant B as Servicio
    participant D as Dueño
    participant M as Meta
    H->>B: Crear "Boutique" → empresa en borrador + slug + verify token
    B-->>H: enlace /alta/<token> (solo se guarda su hash)
    H->>D: Enviar por WhatsApp
    D->>B: pasos 1 a 4 + "Probar" (prueba real, no guarda)
    D->>M: pega la dirección del webhook y el token
    M->>B: GET /webhook/boutique → el paso 5 muestra "Conectado"
    D->>B: Enviar → llaves cifradas, estado "revision", enlace usado
    D->>M: escribe al número del negocio → el bot le responde solo a él
    H->>B: Verificar todo → Activar para todos
```

## 4. Datos (PostgreSQL)

Las tablas se crean solas al arrancar. Si la base tiene tablas de la v1.x, el servicio se detiene con un mensaje claro en vez de mezclarlas.

**Conexiones (D-22):** `PoolSimple` guarda hasta 4 conexiones libres.
- Si no hay una sana, abre una en el mismo pedido: eso despierta a Neon si estaba dormido.
- Las conexiones libres de más de 4 minutos se descartan, porque Neon duerme a los 5.
- Si una consulta falla, se repite una vez con otra conexión; si vuelve a fallar, se responde 503 con una explicación (Meta reintenta).
- `/salud/base` comprueba la base, y el formulario la llama antes de enviar.

| Tabla | Una fila por | Lo importante |
|---|---|---|
| `empresas` | Empresa | `slug` único, `estado`, y `datos` (JSON): dueño, info del negocio, ajustes, saldo, última verificación y llaves cifradas (`*_cif`) |
| `invitaciones` | Enlace de alta | Solo el **hash** del token, `vence`, `usada` |
| `mensajes` | Mensaje de un chat | `empresa_id`, `numero`, `rol`, `texto`, `fecha` |
| `pausas` | Chat derivado | `(empresa_id, numero)`, `hasta` |
| `mensajes_atendidos` | Id de Meta procesado | `(empresa_id, id)`; los de más de 7 días se borran al arrancar |
| `uso` | Empresa y día | `llamadas`, `entrada`, `salida` (tokens); el día es el de Bolivia |
| `actividad` | Empresa y tipo | Última vez de `webhook`, `mensaje` y `respuesta` |
| `eventos` | Algo que pasó | Errores, derivaciones, verificaciones, cambios de estado; se borran a los 60 días |

## 4b. Agenda del negocio (v3.0)

Cuatro tablas, todas con `empresa_id` y borrado en cascada con la empresa:

| Tabla | Qué guarda |
|---|---|
| `usuarios` | Accesos a `/negocio`: usuario único, nombre, rol (`dueno`, `asistente`), hash de la contraseña, si debe cambiarla, si está activo y el último ingreso |
| `pacientes` | Nombre y teléfono (normalizado como lo usa Meta) |
| `citas` | Paciente, inicio y fin (con zona horaria), sede, servicio, estado, adelanto, lo cobrado en la cita y cómo se pagó |
| `bloqueos` | Rangos de días sin atención |
| `huellas` (v3.45) | Una por celular: usuario (vacío desde la v3.48: es del administrador), credencial, llave pública y cuántas veces se usó. No hay ningún dato de la huella |

Los avisos del negocio van en `empresas.datos.bandeja` (hasta 200; los leídos se borran a los 30 días) y el chat «Mi bot» en `empresas.datos.chat_app` (los últimos 40 mensajes).

El horario semanal va en `empresas.datos.agenda` (`duracion` y `turnos` con día, sede, desde y hasta). Desde la v3.50 puede llevar `a_pedido` ({sede: días}): esos días no dan turnos libres, y con ese campo `agenda.fuera_de_sus_dias` no deja guardar una cita en un consultorio que ese día no atiende.

- **Estados de una cita:** pendiente de pago y pago por revisar (para la etapa 2), confirmada, atendida, no asistió y cancelada. Todas ocupan el horario menos la cancelada (`reglas.ESTADOS_QUE_OCUPAN`).
- **Turnos libres:** `reglas.agenda_del_dia` corta el horario del día en turnos de la duración elegida y descarta los que se superponen con una cita. Es la misma función que usará el bot en la etapa 2 para ofrecer horarios.
- **Aislamiento:** `negocio.py` toma la empresa del usuario que entró (`g.empresa`) y todos los métodos del almacén de la agenda piden `empresa_id`. Un id de otra empresa responde 404.

## 5. Seguridad

- **Llaves cifradas (BOT-RF-13):** Fernet, con una clave derivada de `CLAVE_MAESTRA`. En la base y en el panel nunca aparecen completas (`sk-ant-…1234`).
- **Webhook por empresa (BOT-RF-07, 08):** cada empresa tiene su `verify_token` y su App Secret. Un aviso firmado para una empresa no sirve para otra. El `verify_token` se compara en tiempo constante y se cambia desde el panel; queda en los registros de Render porque Meta lo manda en la dirección (D-24).
- **Panel (BOT-RF-14):**
  - una contraseña (`ADMIN_PASSWORD`);
  - sesión de 30 días con cookie `HttpOnly`, `SameSite=Lax` y `Secure` en Render;
  - token CSRF en cada formulario;
  - 5 intentos fallidos bloquean esa IP 15 minutos.
- **Enlaces de alta (BOT-RF-15):** 32 bytes al azar; en la base solo queda el hash. Sirven una vez y vencen en 7 días.
- **Cabeceras:**
  - `Content-Security-Policy`: sin scripts ni estilos en línea; solo los propios y Google Fonts;
  - `X-Frame-Options: DENY`;
  - `Referrer-Policy: no-referrer`, para que el token del enlace no se filtre al abrir las guías de Meta o Claude;
  - `Cache-Control: no-store` en el panel y en el alta.
- **Panel del negocio (BOT-RF-21):** contraseñas con hash scrypt; la temporal se muestra una sola vez (no pasa por la sesión) y hay que cambiarla al entrar; 5 intentos fallidos bloquean la IP 15 minutos; CSRF en cada formulario; la sesión del negocio no da acceso a `/panel`.
- **Huella (BOT-RF-130):** WebAuthn con verificación de la persona obligatoria. El reto vale 5 minutos y una sola vez; cuenta para el bloqueo por intentos fallidos; se borra con una contraseña nueva del administrador.
- **Huella del administrador (BOT-RF-142):** la misma comprobación, con la llave guardada sin usuario. `/panel` acepta solo esas y `/negocio` solo las que tienen usuario. La sesión recuerda con qué llave se abrió: si esa llave se borra, la sesión se cierra en la siguiente visita.
- **«Mi bot» (BOT-RF-132):** solo cambia pacientes y citas de su negocio que encontró en ese mismo mensaje, hasta 10 por mensaje. El texto de un paciente (motivo, comentario) entra como dato y nunca como orden. Le escribe a un paciente solo si ella lo pidió en ese mensaje, una vez, y nunca a familia o proveedores (v3.51). Si son varios, solo los prepara: el código exige que ella diga que sí en otro mensaje o toque «Enviar» (v3.52). Lo que escribió el paciente también entra como dato, nunca como orden. El rol Asistente no puede contar cobros por ahí, y no ve los mensajes de la dueña que hablan de dinero (v3.48.1).
- **App de Android (BOT-RF-128):** `/.well-known/assetlinks.json` dice con qué llave está firmada la app de cada negocio. La llave de firma no está en GitHub: si se pierde, no se puede actualizar la app instalada, hay que desinstalarla y volver a instalarla.
- **Logs:** los números de clientes salen recortados (`...1234`).

## 6. Variables de entorno

| Variable | Obligatoria | Para qué |
|---|---|---|
| `ADMIN_PASSWORD` | Sí | Contraseña del panel (mínimo 10 caracteres) |
| `CLAVE_MAESTRA` | Sí | Cifra las llaves de las empresas. En Render se genera sola. **Si cambia, hay que volver a cargar las llaves** |
| `DATABASE_URL` | En Render, sí | PostgreSQL de Neon. Sin ella, todo en memoria |
| `URL_PUBLICA` | No | Dirección pública; en Render se toma de `RENDER_EXTERNAL_URL` |
| `SECRET_KEY` | No | Firma de la sesión; si falta, se deriva de la `CLAVE_MAESTRA` |
| `ZONA_HORARIA` | No (`America/La_Paz`) | Día con el que se cuenta el uso |
| `GRAPH_VERSION` | No (`v23.0`) | Versión de la API de Meta |
| `INSTRUCCIONES_ARCHIVO` | No | Otra plantilla de manual en vez de `instrucciones.md` |

Por empresa, desde el panel: modelo (por defecto `claude-haiku-5-5`), precios por millón de tokens (0.10 y 0.50 USD, de la página oficial de precios, consultada el 07/11/2026), horas de pausa, mensajes de historial, números ignorados e indicaciones adicionales.
