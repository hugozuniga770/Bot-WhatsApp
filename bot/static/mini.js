// «Mi bot» chiquito en cada persona de «Avisos» (BOT-RF-136): se le cuenta en qué quedaron, lo hace, y la persona sale de la lista.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form[data-mini]").forEach((form) => {
    const campo = form.elements.texto, boton = form.querySelector("button[type=submit]");
    const respuesta = form.nextElementSibling, tarjeta = form.closest("li");
    const decir = (texto, clase = "") => { respuesta.replaceChildren(Object.assign(document.createElement("p"), { textContent: texto, className: clase })); };

    const enviar = async () => {
      const texto = campo.value.trim();
      if (!texto || boton.disabled) return;
      const datos = new URLSearchParams(new FormData(form));
      boton.disabled = true;
      decir("Un momento…", "suave");
      let r;
      try {
        r = await (await fetch(form.action, { method: "POST", body: datos, headers: { "X-Mini": "1" } })).json();
      } catch {
        decir("No pude confirmar si se guardó. Revisa tu internet y vuelve a abrir esta pantalla antes de repetirlo.");
        boton.disabled = false;
        return;
      }
      boton.disabled = false;
      campo.value = "";
      crecer(campo);
      decir(r.respuesta);
      if (r.hechos) respuesta.insertAdjacentHTML("beforeend", r.hechos.trim()); // la plantilla del bot, con todo escapado
      if (r.pendiente === false && tarjeta && !("fija" in form.dataset)) {
        tarjeta.classList.add("resuelta");
        tarjeta.querySelectorAll("[data-por-hacer]").forEach((x) => x.remove());
        const cuenta = document.querySelector(`[data-cuenta="${tarjeta.closest("[data-zona]")?.dataset.zona}"]`);
        if (cuenta) cuenta.textContent = Math.max(0, Number(cuenta.textContent) - 1);
      }
    };

    const voz = microfono(form, { avisar: (texto) => decir(texto), enviar });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (voz?.abierto()) voz.pasar(true); else enviar();
    });
  });
});
