// El cuadro para escribirle o hablarle al bot (BOT-RF-133): crece con el texto y, si el negocio tiene la clave, graba la voz.
function crecer(campo) {
  campo.style.height = "auto";
  campo.style.height = `${campo.scrollHeight + campo.offsetHeight - campo.clientHeight}px`;
}

// Graba, y al tocar «Enviar» (o «Leerlo antes») lo pasa a texto. Si se corta el internet, el audio no se pierde: se puede tocar otra vez.
// `avisar(texto)` muestra un problema; `enviar()` manda lo que quedó escrito.
function microfono(form, { avisar, enviar }) {
  const campo = form.elements.texto;
  campo.addEventListener("input", () => crecer(campo));
  const hablar = form.querySelector("[data-hablar]"), panel = form.querySelector("[data-grabando]");
  if (!hablar || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return null;
  const tiempo = panel.querySelector("[data-tiempo]"), leer = panel.querySelector("[data-leer]"), boton = form.querySelector("button[type=submit]");
  const maximo = Number(panel.dataset.segundos);
  let grabadora = null, partes = [], reloj = null, desde = 0, pasando = false, vez = 0;
  hablar.hidden = false;

  const mostrar = (si) => {
    panel.hidden = !si;
    campo.hidden = hablar.hidden = si;
    form.classList.toggle("oyendo", si);
    campo.required = !si;
  };
  const marcar = () => {
    const s = Math.floor((Date.now() - desde) / 1000);
    tiempo.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    if (s >= maximo) pasar(false);
  };
  const parar = () => new Promise((listo) => {
    clearInterval(reloj);
    if (!grabadora || grabadora.state === "inactive") { listo(); return; }
    grabadora.addEventListener("stop", listo, { once: true });
    grabadora.stop();
    grabadora.stream.getTracks().forEach((t) => t.stop());
  });
  const cerrar = async () => {
    vez += 1;
    await parar();
    grabadora = null;
    partes = [];
    pasando = false;
    leer.disabled = boton.disabled = false;
    panel.classList.remove("quieto");
    mostrar(false);
  };

  const pasar = async (mandar) => {
    if (pasando || !grabadora) return;
    pasando = true;
    const esta = vez;
    leer.disabled = boton.disabled = true;
    await parar();
    panel.classList.add("quieto");
    tiempo.textContent = "Escribiendo lo que dijiste…";
    const tipo = (grabadora.mimeType || "audio/webm").split(";")[0];
    const datos = new FormData();
    datos.append("csrf", form.elements.csrf.value);
    datos.append("audio", new Blob(partes, { type: tipo }), "dictado");
    let r, dicho = null;
    try {
      r = await fetch(panel.dataset.voz, { method: "POST", body: datos });
      dicho = await r.json();
    } catch { /* sin internet, o se cerró la sesión */ }
    if (esta !== vez) return; // lo borró mientras tanto
    if (dicho?.texto) {
      const antes = campo.value.trim();
      await cerrar();
      campo.value = antes ? `${antes} ${dicho.texto}` : dicho.texto;
      crecer(campo);
      if (mandar) enviar(); else campo.focus();
      return;
    }
    if (dicho?.error) {
      await cerrar();
      avisar(dicho.error);
      return;
    }
    if (r?.redirected) { location.reload(); return; }
    pasando = false;
    leer.disabled = boton.disabled = false;
    tiempo.textContent = "Sin internet. Toca Enviar otra vez";
  };

  hablar.addEventListener("click", async () => {
    let microfono;
    hablar.disabled = true;
    try {
      microfono = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch (e) {
      avisar(e.name === "NotFoundError" ? "Este equipo no tiene micrófono." : "El celular no me dejó usar el micrófono. Dale permiso en los ajustes y vuelve a tocar el botón.");
      return;
    } finally {
      hablar.disabled = false;
    }
    const tipo = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t));
    grabadora = new MediaRecorder(microfono, { ...(tipo && { mimeType: tipo }), audioBitsPerSecond: 32000 });
    partes = [];
    grabadora.addEventListener("dataavailable", (e) => { if (e.data.size) partes.push(e.data); });
    grabadora.start(1000);
    desde = Date.now();
    marcar();
    reloj = setInterval(marcar, 500);
    mostrar(true);
  });
  panel.querySelector("[data-borrar]").addEventListener("click", cerrar);
  leer.addEventListener("click", () => pasar(false));
  window.addEventListener("pagehide", cerrar);
  return { abierto: () => !panel.hidden, pasar };
}
