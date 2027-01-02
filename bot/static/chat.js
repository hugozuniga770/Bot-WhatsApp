// El chat con el bot (BOT-RF-129) y su micrófono (BOT-RF-133). Sin JavaScript funciona igual, recargando la página.
document.addEventListener("DOMContentLoaded", () => {
  const chat = document.querySelector("[data-chat]");
  const form = document.querySelector("[data-escribir]");
  const campo = form.elements.texto;
  const boton = form.querySelector("button[type=submit]");
  const bajar = () => chat.lastElementChild?.scrollIntoView({ block: "end" });
  const poner = (html, quieta = false) => {
    const nuevo = new DOMParser().parseFromString(html, "text/html").querySelector("[data-chat]");
    if (!nuevo) { location.reload(); return; } // se cerró la sesión
    const alto = scrollY;
    chat.replaceChildren(...nuevo.children);
    if (quieta) scrollTo(0, alto); else bajar();
  };
  const actualizar = async (quieta = false) => {
    if (boton.disabled || chat.querySelector(".de-una details[open]")) return; // está eligiendo a quién: no se le mueve nada
    try { poner(await (await fetch(location.pathname)).text(), quieta); } catch { /* sin internet: queda lo que había */ }
  };
  // v3.53: fue a WhatsApp con «Mandar». Al volver se queda donde estaba, y «Enviado» aparece cuando WhatsApp avisa que salió
  let mandando = false;
  chat.addEventListener("click", (e) => { if (e.target.closest("[data-mandar]")) mandando = true; });
  const volvio = () => {
    if (!mandando) { actualizar(); return; }
    mandando = false;
    for (const ms of [0, 3000, 8000, 20000]) setTimeout(() => { if (document.visibilityState === "visible") actualizar(true); }, ms);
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

  const enviar = async () => {
    const texto = campo.value.trim();
    if (!texto || boton.disabled) return;
    const datos = new FormData(form);
    boton.disabled = true;
    campo.value = "";
    crecer(campo);
    const mia = burbuja("yo", texto), espera = burbuja("bot pensando", "Escribiendo…");
    try {
      const r = await fetch(form.action || location.pathname, { method: "POST", body: new URLSearchParams(datos) });
      if (!r.ok) throw new Error();
      poner(await r.text());
    } catch {
      mia.remove();
      espera.remove();
      campo.value = texto;
      crecer(campo);
      burbuja("bot", "No pude confirmar si se envió. Revisa tu internet, abre otra vez esta pantalla y mira si ya está antes de volver a enviarlo.");
    } finally {
      boton.disabled = false;
    }
  };

  const voz = microfono(form, { avisar: (texto) => burbuja("bot", texto), enviar });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (voz?.abierto()) voz.pasar(true); else enviar();
  });
  campo.addEventListener("keydown", (e) => { // con teclado, Enter envía; en el celular hace otra línea
    if (e.key === "Enter" && !e.shiftKey && matchMedia("(pointer: fine)").matches) { e.preventDefault(); form.requestSubmit(); }
  });
  navigator.serviceWorker?.addEventListener("message", () => actualizar(Boolean(chat.querySelector("[data-mandar]"))));
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") volvio(); });
  if (chat.querySelector("#ultimo")) bajar();
});
