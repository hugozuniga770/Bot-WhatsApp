// Entrar con la huella o la cara (BOT-RF-130). El celular la comprueba y firma un reto; la huella nunca sale de él.
document.addEventListener("DOMContentLoaded", async () => {
  const caja = document.querySelector("[data-huella]");
  if (!caja) return;
  const boton = caja.querySelector("[data-tocar]");
  const estado = caja.querySelector("[data-estado]");
  const entrar = caja.dataset.huella === "entrar";
  const memoria = "huella" + (caja.dataset.memoria || ""); // la del panel del administrador se recuerda aparte
  const guardar = (clave, valor) => { try { localStorage.setItem(clave, valor); } catch { /* sin memoria: se vuelve a ofrecer */ } };
  const leer = (clave) => { try { return localStorage.getItem(clave); } catch { return null; } };

  const puede = window.PublicKeyCredential && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => false);
  if (!puede) {
    if (!entrar) { boton.hidden = true; estado.textContent = "Este aparato no tiene huella ni cara configurada. Actívala en sus ajustes y vuelve aquí."; }
    return;
  }
  if ("sugerir" in caja.dataset && leer(memoria)) return;
  caja.hidden = false;

  const aBytes = (t) => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const aTexto = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const pedir = async (url, cuerpo) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF": caja.dataset.csrf }, body: JSON.stringify(cuerpo ?? {}) });
    const datos = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(datos.error || "");
    return datos;
  };

  const activar = async () => {
    const o = await pedir(caja.dataset.opciones);
    o.challenge = aBytes(o.challenge);
    o.user.id = aBytes(o.user.id);
    o.excludeCredentials = (o.excludeCredentials || []).map((c) => ({ ...c, id: aBytes(c.id) }));
    const c = await navigator.credentials.create({ publicKey: o });
    await pedir(caja.dataset.guardar, { id: c.id, rawId: aTexto(c.rawId), type: c.type, response: {
      clientDataJSON: aTexto(c.response.clientDataJSON), attestationObject: aTexto(c.response.attestationObject) } });
    guardar(memoria, "si");
    boton.hidden = true;
    caja.querySelector("[data-despues]")?.remove();
    estado.textContent = "Listo. Desde ahora entras con tu huella o tu cara.";
  };

  const pasar = async () => {
    const o = await pedir(caja.dataset.opciones);
    o.challenge = aBytes(o.challenge);
    const c = await navigator.credentials.get({ publicKey: o });
    const r = await pedir(caja.dataset.guardar, { id: c.id, rawId: aTexto(c.rawId), type: c.type, response: {
      clientDataJSON: aTexto(c.response.clientDataJSON), authenticatorData: aTexto(c.response.authenticatorData),
      signature: aTexto(c.response.signature), userHandle: c.response.userHandle ? aTexto(c.response.userHandle) : null } });
    guardar(memoria, "si");
    location.replace(r.ir);
  };

  const tocar = async (sola) => {
    boton.disabled = true;
    estado.textContent = "";
    try {
      await (entrar ? pasar() : activar());
    } catch (e) {
      if (e.name === "InvalidStateError") { guardar(memoria, "si"); estado.textContent = "Ya está activada en este celular."; }
      else if (!sola) estado.textContent = e.name === "NotAllowedError" ? "No se completó. Toca de nuevo para intentarlo." : e.message || (entrar ? "No se pudo. Entra con tu contraseña." : "No se pudo activar. Vuelve a intentarlo.");
    } finally {
      boton.disabled = false;
    }
  };
  boton.addEventListener("click", () => tocar(false));
  caja.querySelector("[data-despues]")?.addEventListener("click", () => { guardar(memoria, "despues"); caja.hidden = true; });
  if ("sola" in caja.dataset && document.visibilityState === "visible") tocar(true); // ya la activó en este celular: se la pide al abrir
});
