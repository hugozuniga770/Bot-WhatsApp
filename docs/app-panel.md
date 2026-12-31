# La app del administrador: Empresas

- Proyecto: Bots de WhatsApp con Claude · Responsable: Hugo Zúñiga · Versión: v3.48.1 (31/12/2026)
- Requisitos: BOT-RF-141 y 142 ([README](../README.md#1-qué-hace)) · Cambios: C-91 a C-93 · Decisiones: D-72 a D-75
- La app de cada negocio es otra: [app-negocio.md](app-negocio.md)

Es el panel donde Hugo maneja todas las empresas (`/panel`), puesto en el celular con su ícono, en negro y grises.
**Lo que se publica en el bot aparece solo en la app**, sin instalar nada de nuevo.

![Entrar, las empresas, el crédito y las pestañas de una empresa, con datos inventados](capturas/app-panel.jpg)

## Instalarla

La dirección es https://bots-whatsapp-fbx9.onrender.com/app/panel

| | iPhone | Android |
|---|---|---|
| 1 | Abrir la dirección en **Safari** (iOS 16.4 o más nuevo) | Abrir la dirección en Chrome y tocar **Bajar la app** |
| 2 | **Compartir → Agregar a inicio** | Abrir el archivo y permitir instalar desde Chrome |
| 3 | Abrir **Empresas** desde ese ícono, no desde Safari | **Instalar** y abrir la app |
| 4 | Entrar con la contraseña de siempre | Igual |
| 5 | Arriba, **Activar** (Face ID) y **Activar notificaciones** | Igual, con la huella |

## Qué hay

| Abajo | Qué muestra |
|---|---|
| **Empresas** | Cuántas están activas, cuántas respuestas dio el bot hoy y cuántas solicitudes faltan. Después, cada empresa con su ícono, si todo va bien y los días de crédito |
| **Solicitudes** | Lo que piden los negocios. El número dice cuántas faltan |
| **Nueva** | Agregar una empresa y sacar su enlace de alta |
| **Más** | Face ID y notificaciones, Instalar la app y Salir |

Dentro de una empresa, la fila de arriba salta a cada parte (Crédito, Salud, Logo y colores…) y se queda a la vista al bajar.

## Seguridad

- **Face ID o huella:** no sale del celular; el bot guarda solo una llave pública. Se activa hasta en 5 aparatos.
- **12 horas:** donde está activada, se vuelve a pedir si nadie usó el panel en 12 horas.
- **Separadas:** la huella de un negocio no abre este panel, ni la de este panel abre un negocio.
- **Si se pierde el celular:** desde otro aparato, **Más → Face ID y notificaciones → Quitarla de todos**. Se borran las huellas y se cierra
  la sesión en los aparatos donde se activó, aunque la última vez se haya entrado con la contraseña. Donde se entró solo con la contraseña y nunca se activó la huella, la sesión
  sigue abierta hasta 30 días: por eso conviene activarla.
- **La contraseña** se cambia en Render, en la variable `ADMIN_PASSWORD`.
- **Cinco intentos fallidos** bloquean la entrada 15 minutos, con contraseña o con huella.

## Cambiar algo

| Qué | Dónde | ¿Instalar otra vez? |
|---|---|---|
| Colores y letra | `PANEL` en `bot/marca.py`; lo demás, en `bot/static/panel.css` | No |
| Dibujo de adentro (HZ) | `bot/templates/_monograma.html` | No |
| Nombre o ícono en el celular | `bot/marca.py`, `bot/static/panel-192.png` y `panel-512.png`; en Android, `empresas/panel` de `app-negocios` | Sí |

El APK se arma y se firma como dice el README de `app-negocios`, con la llave `panel.jks`, que no está en GitHub.

## Problemas frecuentes

| Qué pasa | Qué hacer |
|---|---|
| Sale el ícono verde de antes | Borrar ese ícono del celular y agregar la app otra vez |
| No ofrece Face ID | En iPhone, abrirla desde el ícono. El celular tiene que tener Face ID, huella o PIN |
| Pide la huella y no reconoce | Se eligió la llave de un negocio: tocar otra vez y elegir **administrador**, o entrar con la contraseña |
| Android muestra la barra del navegador | Abrirla con internet y esperar unos segundos |
| Un mismo Android tiene esta app y la de un negocio | Funcionan las dos, pero las notificaciones pueden salir con el ícono de la última que se abrió |
