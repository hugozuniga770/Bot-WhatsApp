// El chat con el bot (BOT-RF-129). Sin JavaScript funciona igual, recargando la página.
document.addEventListener("DOMContentLoaded", () => {
  const chat = document.querySelector("[data-chat]");
  const form = document.querySelector("[data-escribir]");
  const campo = form.elements.texto;
  const boton = form.querySelector("button");
  const bajar = () => chat.lastElementChild?.scrollIntoView({ block: "end" });
  const poner = (html) => {
    const nuevo = new DOMParser().parseFromString(html, "text/html").querySelector("[data-chat]");
    if (!nuevo) { location.reload(); return; } // se cerró la sesión
    chat.replaceChildren(...nuevo.children);
    bajar();
  };
  const actualizar = async () => {
    if (boton.disabled) return;
    try { poner(await (await fetch(location.pathname)).text()); } catch { /* sin internet: queda lo que había */ }
  };
  const burbuja = (de, texto) => {
    const li = document.createElement("li"), p = document.createElement("p");
    li.className = de;
    p.textContent = texto;
    li.append(p);
    chat.append(li);
    bajar();
    return li;
  };

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const texto = campo.value.trim();
    if (!texto || boton.disabled) return;
    const datos = new FormData(form);
    boton.disabled = true;
    campo.value = "";
    const mia = burbuja("yo", texto), espera = burbuja("bot pensando", "Escribiendo…");
    try {
      const r = await fetch(form.action || location.pathname, { method: "POST", body: new URLSearchParams(datos) });
      if (!r.ok) throw new Error();
      poner(await r.text());
    } catch {
      mia.remove();
      espera.remove();
      campo.value = texto;
      burbuja("bot", "No se envió. Revisa tu internet y vuelve a tocar Enviar.");
    } finally {
      boton.disabled = false;
    }
  });
  navigator.serviceWorker?.addEventListener("message", actualizar);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") actualizar(); });
  if (chat.querySelector("#ultimo")) bajar();
});
