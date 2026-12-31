// Recibe las notificaciones del panel (BOT-RF-92). No guarda nada en el celular.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  let aviso = {};
  try { aviso = e.data.json(); } catch { /* aviso vacío */ }
  // v3.45: si el chat está abierto, muestra lo nuevo sin recargar
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((abiertas) => abiertas.forEach((c) => c.postMessage("aviso"))));
  e.waitUntil(self.registration.showNotification(aviso.titulo || "Tienes un aviso", {
    body: aviso.texto || "",
    icon: (aviso.enlace || "/negocio/").startsWith("/negocio") ? "/negocio/icono.png" : "/static/panel-192.png",  // el del negocio o el del administrador
    badge: "/static/icono-insignia.png",
    data: { enlace: aviso.enlace || "/negocio/" },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const destino = new URL(e.notification.data?.enlace || "/negocio/", self.location.origin);
  if (destino.origin !== self.location.origin) return;
  e.waitUntil((async () => {
    const abiertas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const seccion = "/" + destino.pathname.split("/")[1];
    const pestana = abiertas.find((c) => new URL(c.url).pathname.startsWith(seccion));
    if (pestana) {
      try { await pestana.focus(); await pestana.navigate(destino.href); return; } catch { /* se abre una nueva */ }
    }
    await self.clients.openWindow(destino.href);
  })());
});
