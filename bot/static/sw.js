// Recibe las notificaciones del panel (BOT-RF-92). No guarda nada en el celular.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  let aviso = {};
  try { aviso = e.data.json(); } catch { /* aviso vacío */ }
  e.waitUntil(self.registration.showNotification(aviso.titulo || "Tienes un aviso", {
    body: aviso.texto || "",
    icon: "/static/icono-192.png",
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
