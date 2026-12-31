// Botón «Activar notificaciones» (BOT-RF-92). La caja trae la clave pública y a dónde guardar la suscripción.
document.addEventListener("DOMContentLoaded", async () => {
  const caja = document.querySelector("[data-notificaciones]");
  if (!caja) return;
  const boton = caja.querySelector("[data-activar]");
  const quitar = caja.querySelector("[data-quitar]");
  const estado = caja.querySelector("[data-estado]");
  const mostrarCaja = (si) => { if ("sugerir" in caja.dataset) caja.hidden = !si; };
  const decir = (texto) => { estado.textContent = texto; };

  const esIPhone = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const instalada = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    boton.hidden = true;
    mostrarCaja(esIPhone);
    decir(esIPhone && !instalada
      ? "En iPhone: toca Compartir, luego «Agregar a inicio», abre el panel desde ese ícono y vuelve a esta pantalla."
      : "Este navegador no recibe notificaciones. Prueba con Chrome.");
    return;
  }

  const clave = () => {
    const texto = caja.dataset.clave.replace(/-/g, "+").replace(/_/g, "/");
    return Uint8Array.from(atob(texto + "=".repeat((4 - (texto.length % 4)) % 4)), (c) => c.charCodeAt(0));
  };
  const mandar = async (suscripcion, pedido) => {
    const r = await fetch(caja.dataset.guardar, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF": caja.dataset.csrf },
      body: JSON.stringify({ ...pedido, suscripcion }),
    });
    if (!r.ok) throw new Error("no se guardó");
    return r.json();
  };
  const mostrar = (activa) => {
    boton.hidden = activa;
    quitar.hidden = !activa;
    decir(activa ? "Este celular ya recibe los avisos." : "");
  };

  const registro = await navigator.serviceWorker.register("/sw.js");
  let actual = await registro.pushManager.getSubscription();
  mostrar(false);
  if (actual && Notification.permission === "granted") {
    // El navegador tiene una sola suscripción para todo el sitio: puede ser de otra cuenta
    try {
      const { activa } = await mandar(actual.toJSON(), { consultar: true });
      mostrar(activa);
      if (!activa) decir("Este celular no recibe los avisos de esta cuenta. Si los activas aquí, deja de recibir los de otra.");
    } catch {
      decir("No se pudo revisar si este celular recibe los avisos.");
    }
  }

  mostrarCaja(quitar.hidden);

  boton.addEventListener("click", async () => {
    boton.disabled = true;
    try {
      if ((await Notification.requestPermission()) !== "granted") {
        decir("El celular no dio permiso. Actívalo en los ajustes del navegador, en Notificaciones.");
        return;
      }
      await navigator.serviceWorker.ready;
      if (actual) await actual.unsubscribe(); // por si la clave del bot cambió
      actual = await registro.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: clave() });
      await mandar(actual.toJSON(), { activa: true });
      mostrar(true);
      decir("Listo. Te mandamos una de prueba.");
    } catch {
      decir("No se pudo activar. Revisa tu internet y vuelve a tocar el botón.");
    } finally {
      boton.disabled = false;
    }
  });

  quitar.addEventListener("click", async () => {
    try {
      if (actual) { await mandar(actual.toJSON(), { activa: false }); await actual.unsubscribe(); }
      actual = null;
      mostrar(false);
      decir("Este celular ya no recibe avisos.");
    } catch {
      decir("No se pudo quitar. Vuelve a intentarlo.");
    }
  });
});
