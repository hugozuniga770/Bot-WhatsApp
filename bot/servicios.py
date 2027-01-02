"""Atencion de un mensaje, de principio a fin, para una empresa.

Lee y guarda con el almacen, decide con `reglas` y habla con WhatsApp y con
el asistente de esa empresa. No decide reglas por su cuenta.
"""
import copy
import io
import logging
import re
import secrets
import threading
import time
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone

from . import agenda as agenda_negocio
from . import (aprendizaje, audios, avisos, bandeja, canales, clientes, coexistencia, consejos, descanso, encargos, encuesta, notificaciones, ordenes, pendientes, precios, preguntas, reglas, reservas, retomar, sesiones, solicitudes, tandas,
               ventas, videos, vigilancia)
from .reglas import EcoDelNegocio, FallaDeEntrega, MensajeEntrante, ocultar_numero
from . import pagina, reserva_chat, reserva_web
from .web_publica import enlace_personal, horas_libres

log = logging.getLogger(__name__)

# v3.8: ya no se manda «solo puedo leer texto» (salía una vez por cada foto de una ráfaga). Las fotos,
# videos y audios quedan en el historial y Claude responde una sola vez a toda la ráfaga.
AVISO_SIN_CREDITO = ("⚠️ Bot de {negocio}: se acabó el crédito de Claude y el bot dejó de responder (a los clientes no les "
                     "escribe nada). Gasto de los últimos 7 días: US$ {semana:.2f}; al mes sale unos US$ {mes:.2f}. "
                     "Carga saldo en platform.claude.com → Facturación y actualiza el saldo en el panel.")
AVISO_POCO_CREDITO = ("⚠️ Bot de {negocio}: le quedan unos US$ {restante:.2f} de crédito de Claude, alcanza para {dias} día(s). "
                      "Al mes sale unos US$ {mes:.2f}. Carga saldo en platform.claude.com → Facturación y actualízalo en el panel.")
PLAZO_RESPALDO = timedelta(minutes=15)  # cuánto después puede avisar Meta que no entregó un aviso
ESPERA_RAFAGA = (3.0, 9.0)  # segundos que espera el bot por más mensajes: solo texto / con fotos o videos
MAX_VIDEOS = 2              # videos de la ráfaga que se abren (los últimos)
MAX_FOTOS_CLAUDE = 3        # fotos de la ráfaga que ve Claude (las últimas)
LADO_FOTO = 1280            # las fotos se achican a este lado máximo antes de mandarlas a Claude
RESPUESTA_ERROR = "Disculpe, tuve un problema para responder. En un momento le contestamos."
AVISO_DUENO = "🔔 El cliente {cliente} necesita atención personal. El bot no le va a responder durante {horas:g} horas."
# v3.10: quien dice que ya es paciente (o que ya habló con la dueña) recibe esto y el bot no le vuelve a escribir
AVISO_PACIENTE = {
    "usted": "¡Qué gusto saludarle! 💜 Perfecto, {dueno} se va a comunicar directamente con usted por aquí.",
    "tu": "¡Qué gusto saludarte! 💜 Perfecto, {dueno} se va a comunicar directamente contigo por aquí.",
}
AVISO_DUENO_PACIENTE = "🔔 {cliente} dice que ya es paciente o que ya habló contigo. El bot ya no le responde: escríbele tú."
# v3.40: si nadie le contesta en unos minutos, sigue el bot
AVISO_DUENO_SIGUE = "🔔 El cliente {cliente} necesita atención personal: escríbele tú. Si nadie le contesta en {minutos} minutos, sigue el bot."
AVISO_DUENO_PACIENTE_SIGUE = "🔔 {cliente} dice que ya es paciente o que ya habló contigo: escríbele tú. Si nadie le contesta en {minutos} minutos, sigue el bot."

# Resultados posibles de atender(); sirven para los logs y para los tests.
DUPLICADO = "duplicado"
INACTIVA = "inactiva"
IGNORADO = "ignorado"
EN_REVISION = "en_revision"
SEDES_CON_BOTON = 4  # v3.36: hasta cuántos consultorios se mandan uno por uno, cada cual con su botón de Maps
PAUSADO = "pausado"
PENDIENTE = "pendiente"        # v3.36: contestaron a mano; si nadie sigue en unos minutos, contesta el bot
AUTOMATICA = "automatica"      # v3.36: una respuesta automática que no es del bot ni de la dueña: el bot no se calla
AGRUPADO = "agrupado"            # v3.8: llegó otro mensaje enseguida; responde el último por todos
SIN_RESPUESTA = "sin_respuesta"  # v3.8: una reacción o solo stickers: no hace falta responder
RAPIDA = "rapida"                # v3.9: respuesta fija por palabra clave, sin llamar a Claude
SIN_CREDITO = "sin_credito"      # v3.8.5: se acabó el saldo de Claude: no se responde y se avisa al dueño
REPETIDO = "repetido"            # v3.8: la respuesta era igual a la anterior: no se manda dos veces
RESPONDIDO = "respondido"
DERIVADO = "derivado"
ERROR = "error"
VACIO = "vacio"
FALLA_REGISTRADA = "falla_registrada"
AVISO_RESCATADO = "aviso_rescatado"  # v3.25: el aviso a una copia no llegó como texto y se mandó con plantilla
COMPROBANTE = "comprobante"
COMPROBANTE_FALLIDO = "comprobante_fallido"
CANAL_APAGADO = "canal_apagado"
ECO = "eco"        # v3.4: la dueña respondió a mano desde el celular
AVISO = "aviso"    # v3.4: historial, contactos o aviso de la cuenta (coexistencia)
SIN_BOT = "sin_bot"  # v3.5: la tarjeta dice familia o proveedor: el bot no le responde
EN_AGENDA = "en_agenda"  # v3.10: está guardado en los contactos del celular del negocio: el bot no le responde
DESCANSO = "descanso"    # v3.34: Meta no entrega por falta de pago: queda en espera, sin llamar a Claude
VIEJO = "viejo"          # v3.25: Meta lo entregó más de 24 horas tarde: la respuesta ya no llegaría
ENCUESTA = "encuesta"    # v3.27: el paciente respondió la encuesta de después de la cita
SESIONES = "sesiones"    # v3.29: la dueña contó cuántas sesiones faltan y cuánto cobró
ASISTENCIA = "asistencia"  # v3.27: la dueña respondió si vinieron los pacientes que no contestaron
PREGUNTA = "pregunta"    # v3.35: la dueña preguntó por su agenda y la respuesta le llegó al celular
PREGUNTA_SIN_CELULAR = "pregunta_sin_celular"  # se contestó, pero ella no activó las notificaciones: solo está en el panel
NOTA = "nota"            # v3.35: algo que la dueña se escribió a sí misma y no era una pregunta
CONSEJO = "consejo"      # v3.32: la dueña dijo qué hacer antes de una sesión
SOLICITUD = "solicitud"  # v3.26: la dueña le pidió algo a quien administra el bot («Solicitud: …»)
PACIENTE = "paciente"    # v3.10: dijo que ya es paciente: se le avisa que la dueña le escribe y el bot se calla para siempre

# v3.3: en Messenger e Instagram el bot conversa, pero las reservas y los pagos siguen por WhatsApp.
EXTRA_SOCIAL = {
    "usted": ("\n\n# Canal de esta conversación\nEsta conversación es por {canal}, no por WhatsApp. Responda igual, "
              "con la información del negocio. Para agendar una cita o mandar un comprobante de pago, pídale con amabilidad "
              "que escriba al WhatsApp del negocio, porque por {canal} no se pueden reservar turnos."),
    "tu": ("\n\n# Canal de esta conversación\nEsta conversación es por {canal}, no por WhatsApp. Responde igual, "
           "con la información del negocio. Para agendar una cita o mandar un comprobante de pago, pídele con amabilidad "
           "que escriba al WhatsApp del negocio, porque por {canal} no se pueden reservar turnos."),
}

# Mensajes automáticos a pacientes, según el trato que eligió el negocio (usted o tú)
RESPUESTA_COMPROBANTE = {
    "usted": "¡Gracias, {nombre}! Recibimos su comprobante. Lo revisamos y le confirmamos la cita del {dia} a las {hora} en {sede} por este chat.",
    "tu": "¡Gracias, {nombre}! Recibimos tu comprobante. Lo revisamos y te confirmamos la cita del {dia} a las {hora} en {sede} por este chat.",
}
RESPUESTA_COMPROBANTE_AGENDADA = {  # v3.39: reservó en la página y su cita ya estaba agendada
    "usted": "¡Gracias, {nombre}! Recibimos su comprobante y lo revisamos. Su cita sigue agendada: {dia} a las {hora} en {sede}.",
    "tu": "¡Gracias, {nombre}! Recibimos tu comprobante y lo revisamos. Tu cita sigue agendada: {dia} a las {hora} en {sede}.",
}
RESPUESTA_COMPROBANTE_ERROR = {
    "usted": "No pude abrir el archivo 😕 ¿Me lo reenvía como foto, por favor?",
    "tu": "No pude abrir el archivo 😕 ¿Me lo reenvías como foto, por favor?",
}
RESPUESTA_COMPROBANTE_TIPO = {
    "usted": "Ese archivo no lo puedo recibir como comprobante. ¿Me manda una foto o captura del comprobante, o el PDF del banco, por favor?",
    "tu": "Ese archivo no lo puedo recibir como comprobante. ¿Me mandas una foto o captura del comprobante, o el PDF del banco, por favor?",
}
AVISO_COMPROBANTE = ("🧾 Comprobante por revisar: {nombre} ({telefono}) mandó el adelanto de Bs {monto:g} para la "
                     "valoración del {dia} a las {hora} en {sede}. Revísalo y apruébalo en el panel: {enlace}")
AVISO_VENCIDA = {
    "usted": "Se liberó su horario del {dia} a las {hora} en {sede}, porque no recibimos el comprobante a tiempo. Si quiere, escríbame y le busco otro turno.",
    "tu": "Se liberó tu horario del {dia} a las {hora} en {sede}, porque no recibimos el comprobante a tiempo. Si quieres, escríbeme y te busco otro turno.",
}


def achicar_foto(contenido: bytes) -> tuple[bytes, str]:
    """(JPEG, "image/jpeg") con el lado más largo en LADO_FOTO como mucho: menos tokens y más rápido."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(contenido)) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((LADO_FOTO, LADO_FOTO))
        salida = io.BytesIO()
        img.save(salida, format="JPEG", quality=80)
    return salida.getvalue(), "image/jpeg"


def quien_escribe(tarjeta: dict | None, dueno: str) -> str:
    """v3.8: lo que el bot sabe de quien escribe, según su tarjeta (si ya es paciente y cómo se llama)."""
    if not tarjeta:
        return ""
    etapa = clientes.etapa_efectiva(tarjeta)
    nombre = (tarjeta.get("nombre") or tarjeta.get("nombre_agenda") or "").strip()
    partes = []
    if nombre:
        partes.append(f"Se llama {nombre}.")
    if etapa in ("cliente", "frecuente"):
        partes.append(f"Según las tarjetas de clientes, ya es paciente de {dueno}"
                      + (" y viene seguido." if etapa == "frecuente" else "."))
    return ("\n\n# Quién te escribe\n" + " ".join(partes) + "\n") if partes else ""


class _Buzon:
    """v3.45: junta lo que el bot le contesta a la dueña cuando ella escribe en la app, en vez de mandarlo por WhatsApp."""

    def __init__(self):
        self.textos: list[str] = []

    def enviar_texto(self, numero: str, texto: str) -> bool:
        self.textos.append(texto)
        return True


class Servicios:
    """`fabrica_whatsapp(empresa)` y `fabrica_asistente(empresa)` devuelven los clientes
    de esa empresa (con sus llaves ya descifradas). En los tests son dobles."""

    def __init__(self, almacen, fabrica_whatsapp, fabrica_asistente, zona_horaria="America/La_Paz", url_base="",
                 fabrica_clasificador=None, firmar=None, espera_rafaga=(0.0, 0.0), dormir=None,
                 fabrica_economica=None, notificador=None, fabrica_transcriptor=None, fabrica_agenda=None, programar=None, fabrica_ordenes=None, reloj=None):
        self._almacen = almacen
        self._reloj = reloj or (lambda: datetime.now(timezone.utc))
        self._url_base = (url_base or "").rstrip("/")
        self._whatsapp = fabrica_whatsapp
        self._asistente = fabrica_asistente
        # v3.5: la IA que ordena las tarjetas de clientes (un asistente con instrucciones cortas)
        self._clasificador = fabrica_clasificador or fabrica_asistente
        # v3.8.3: aprender de las respuestas de la dueña va con el modelo económico (con el mismo manual)
        self._economica = fabrica_economica or fabrica_asistente
        self._agenda = fabrica_agenda or self._economica  # v3.35: contesta a la dueña sobre su agenda
        self._ordena = fabrica_ordenes or self._agenda  # v3.46: además hace lo que le pide, en «Mi bot»
        self._pedidas: dict[int, list[datetime]] = {}  # cuándo preguntó cada negocio en la última hora
        self._dictados: dict[int, list[datetime]] = {}  # y cuándo le habló al micrófono
        self._transcriptor = fabrica_transcriptor  # v3.30: pasa los audios a texto (None si el negocio no tiene clave)
        # v3.6: firma las direcciones de las imágenes que arma el bot (/img/<slug>/<id>?f=…)
        self._firmar = firmar
        self._imagenes: dict[tuple, int] = {}  # misma imagen en el mismo día: se reusa
        # v3.25: el último aviso de paciente mandado como texto a cada copia, por si Meta avisa después
        # que no lo entregó (código 131047) y hay que mandarlo con la plantilla aviso_para_equipo.
        self._ultimo_aviso: dict[tuple, str] = {}
        # v3.26: notificaciones del panel, y los mensajes a la dueña o al administrador que Meta podría rechazar
        # después (131047): qué plantilla mandar en su lugar
        self._notificador = notificador
        self._respaldos: dict[tuple, tuple[datetime, str, list[str]]] = {}
        self._zona = zona_horaria
        self._locks: dict[tuple, threading.Lock] = {}
        self._guardia = threading.Lock()
        # v3.8: ráfagas. Si alguien manda varios mensajes seguidos (por ejemplo, 11 fotos), el bot espera
        # un momento y responde UNA vez, con el último, a todo lo que llegó. La app usa ESPERA_RAFAGA.
        self._espera_texto, self._espera_media = espera_rafaga
        self._dormir = dormir or time.sleep
        self._rafagas: dict[tuple, dict] = {}
        # v3.34: lo último que se les mandó a los pacientes, por si Meta avisa que no lo entregó por falta de pago
        self._mandados: dict[tuple, tuple[str, list]] = {}
        self._puede_descansar = True
        # v3.36: cuándo escribió cada persona, para reconocer las respuestas automáticas, y cuándo se contestó a mano
        self._llegadas: dict[tuple, list[int]] = {}
        self._a_mano: dict[tuple, int] = {}
        self._programar = programar
        self._en_fondo = lambda funcion, *datos: threading.Thread(target=funcion, args=datos, daemon=True).start()  # v3.52: las tandas de mensajes

    def _lock_de(self, empresa_id: int, numero: str) -> threading.Lock:
        with self._guardia:
            return self._locks.setdefault((empresa_id, numero), threading.Lock())

    def atender(self, empresa: dict, msg: MensajeEntrante, ahora: datetime) -> str:
        resultado = self._atender(empresa, msg, ahora)
        if resultado == DESCANSO:
            self._probar_entrega(empresa["id"], ahora)
        return resultado

    def _atender(self, empresa: dict, msg: MensajeEntrante, ahora: datetime) -> str:
        eid = empresa["id"]
        if empresa.get("estado") not in ("activa", "revision"):
            return INACTIVA
        if not self._almacen.es_nuevo(eid, msg.id, ahora):
            return DUPLICADO
        self._almacen.marcar_actividad(eid, "mensaje", ahora)
        self._anotar_llegada(eid, msg, ahora)
        # v3.5: toda persona que escribe tiene su tarjeta (aunque el bot no le responda)
        tarjeta = self._anotar_entrante(empresa, msg, ahora)
        canal = reglas.canal_de(msg.numero)
        if canal == "whatsapp" and msg.tipo == "audio" and msg.numero == pendientes.numero_de_la_duena(empresa) \
                and self._se_espera_a_la_duena(empresa, ahora):  # sin una pregunta abierta, su audio sigue el camino de todos
            msg = self._oir(empresa, msg, ahora)
            if msg.tipo == "audio" and self._pregunta_de_sesiones(empresa, ahora):
                self._whatsapp(empresa).enviar_texto(msg.numero, "No pude escuchar el audio. ¿Me lo escribes?")
                return SESIONES
        if canal == "whatsapp" and (pedido := self._es_solicitud(empresa, msg)) is not None:
            return self._recibir_solicitud(empresa, msg, pedido, ahora)
        if canal == "whatsapp" and msg.numero == pendientes.numero_de_la_duena(empresa) and msg.tipo == "text" \
                and pendientes.config(empresa)["activo"] and (dicho := consejos.leer_mensaje(msg.texto)):
            nuevos, respuesta = consejos.anotar(empresa.get("consejos") or "", *dicho)
            self._almacen.actualizar_empresa(eid, {"consejos": nuevos}, ahora)
            self._whatsapp(empresa).enviar_texto(msg.numero, respuesta)
            return CONSEJO
        if canal == "whatsapp" and (resultado := self._respuesta_de_sesiones(empresa, msg, ahora) or self._respuesta_de_la_duena(empresa, msg, ahora)):
            return resultado
        if canal != "whatsapp" and not canales.canal_encendido(empresa, canal):
            return CANAL_APAGADO
        if canal == "whatsapp" and reglas.es_mensaje_viejo(msg, ahora):
            # La respuesta del bot ya no llegaría, pero la dueña sí puede escribirle desde la app del celular
            # (coexistencia): queda en la Actividad para que nadie se quede sin respuesta.
            if self._almacen.es_nuevo(eid, f"viejo:{msg.numero}:{reglas.dia_local(ahora, self._zona)}", ahora):
                nombre = ((tarjeta or {}).get("nombre") or msg.nombre or "").strip()
                quien = f"{nombre} ({reglas.etiqueta_contacto(msg.numero)})" if nombre else reglas.etiqueta_contacto(msg.numero)
                self._almacen.registrar_evento(eid, "derivado", f"{quien} escribió hace más de 24 horas y el mensaje llegó "
                                               "tarde. WhatsApp ya no deja que el bot le responda: escríbele tú desde el celular.", ahora)
            return VIEJO
        if msg.numero in reglas.lista_de_numeros(empresa.get("numeros_ignorados", "")):
            return IGNORADO
        if tarjeta and tarjeta.get("etapa_manual") and tarjeta.get("etapa") in clientes.ETAPAS_SIN_BOT:
            return SIN_BOT
        # En revision el bot ya funciona, pero solo le responde al dueño (para probar).
        # En Messenger e Instagram no hay número: responde a las cuentas marcadas como de prueba.
        if empresa["estado"] == "revision":
            if canal == "whatsapp" and msg.numero != empresa.get("dueno_numero") \
                    and msg.numero not in canales.config_de(empresa)["probadores"]:
                # v3.6.1: queda como candidato (sin aviso en la Actividad: con la coexistencia escriben
                # todos los clientes) para que el admin lo marque «para probar» en Canales.
                self._anotar_candidato(empresa, msg.numero, ahora, aviso=False)
                return EN_REVISION
            if canal != "whatsapp" and msg.numero not in canales.config_de(empresa)["probadores"]:
                self._anotar_candidato(empresa, msg.numero, ahora)
                return EN_REVISION

        if canal == "whatsapp":
            self._contesto_el_encargo(empresa, msg, tarjeta, ahora)
        if canal == "whatsapp" and msg.tipo == "audio" and pendientes.config(empresa)["automatico"] and self._almacen.seguimiento_abierto(
                eid, reglas.normalizar_numero(msg.numero), encuesta.ABIERTOS, ahora - encuesta.VIGENCIA):
            msg = self._oir(empresa, msg, ahora)
        # v3.27: la encuesta va antes: la responden los pacientes que la dueña tiene en sus contactos o con el chat en pausa
        if canal == "whatsapp" and (resultado := self._responder_encuesta(empresa, msg, tarjeta, ahora)):
            return resultado

        # v3.10: a quien está guardado en los contactos del celular del negocio lo atiende la dueña (sin gastar
        # en Claude). En modo prueba no: ahí solo escriben el dueño y los números marcados para probar.
        # v3.51: salvo que ella le haya pedido al bot que le escriba: ahí contesta él
        if canal == "whatsapp" and empresa["estado"] != "revision" and tarjeta and tarjeta.get("en_agenda") and not encargos.atiende(empresa, msg.numero, ahora):
            return EN_AGENDA

        if reservas.activo(empresa):
            self.vencer_reservas(empresa, ahora)
        if canal == "whatsapp" and msg.tipo == "audio" and not reglas.esta_pausado(self._almacen.pausado_hasta(eid, msg.numero), ahora):
            msg = self._oir(empresa, msg, ahora)  # solo los que el bot va a contestar: los de familia y los que atiende ella no salen de WhatsApp

        clave = (eid, msg.numero)
        with self._lock_de(eid, msg.numero):
            if reglas.esta_pausado(self._almacen.pausado_hasta(eid, msg.numero), ahora):
                return self._dejar_pendiente(empresa, msg, ahora)

            whatsapp = self._whatsapp(empresa)
            usa_agenda = reservas.activo(empresa) and canal == "whatsapp"
            if msg.tipo in ("image", "document") and msg.media_id and canal == "whatsapp" and (usa_agenda or reserva_web.activa(empresa) or reserva_chat.activa(empresa)):
                resultado = self._recibir_comprobante(empresa, msg, whatsapp, ahora)
                if resultado:
                    return resultado
            ve_video = msg.tipo == "video" and bool(msg.media_id) and canal == "whatsapp" and self._transcriptor_de(empresa) is not None
            entrada = reglas.entrada_de(msg.tipo, msg.texto, ve_video)
            if entrada is None:
                return SIN_RESPUESTA  # una reacción (👍) o un mensaje vacío
            if msg.voz:
                entrada = f"[Audio, pasado a texto] {entrada}"
            # v3.7: si llegó desde un anuncio de clic a WhatsApp, Claude sabe de qué anuncio
            entrada = retomar.con_anuncio(msg.anuncio, entrada)
            # v3.36: la pausa terminó con algo suyo sin contestar: se contesta todo junto
            previo = self.olvidar_pendiente(eid, msg.numero, ahora) if msg.numero in retomar.estado(empresa)["esperando"] else None
            self._almacen.agregar(eid, msg.numero, "user", entrada, ahora)
            with self._guardia:
                rafaga = self._rafagas.setdefault(clave, {"ultimo": "", "tipos": [], "fotos": [], "videos": [], "textos": [], "paciente": False})
                if previo:
                    rafaga.update({k: rafaga[k] + previo[k] for k in ("fotos", "videos", "textos")})
                    rafaga.update({k: previo[k] for k in descanso.DE_LA_CHARLA if previo.get(k)})
                rafaga["ultimo"] = msg.id
                rafaga["tipos"].append(msg.tipo)
                rafaga["textos"] += [msg.texto] if msg.texto else []
                if msg.tipo == "text" and reglas.dice_paciente_antiguo(msg.texto):
                    rafaga["paciente"] = True
                if msg.tipo == "image" and msg.media_id and canal == "whatsapp":
                    rafaga["fotos"] = (rafaga["fotos"] + [msg.media_id])[-MAX_FOTOS_CLAUDE:]
                if ve_video:
                    rafaga["videos"].append(msg.media_id)
                con_media = any(t not in ("text", "sticker") for t in rafaga["tipos"])
            if msg.tipo != "sticker":
                self._mostrar_escribiendo(whatsapp, canal, msg)

        # v3.8: espera por si llegan más mensajes; si llega otro, ese responde por todos
        espera = self._espera_media if con_media else self._espera_texto
        if espera:
            self._dormir(espera)
        with self._guardia:
            if self._rafagas.get(clave, {}).get("ultimo") != msg.id:
                return AGRUPADO

        with self._lock_de(eid, msg.numero):
            with self._guardia:
                rafaga = self._rafagas.get(clave)
                if not rafaga or rafaga["ultimo"] != msg.id:
                    return AGRUPADO
                del self._rafagas[clave]
            # Si la dueña respondió a mano mientras tanto, el chat ya quedó en pausa
            if reglas.esta_pausado(self._almacen.pausado_hasta(eid, msg.numero), ahora):
                with self._guardia:
                    contestaron = self._a_mano.get(clave, 0)
                return self._dejar_pendiente(empresa, msg, ahora, rafaga) if msg.enviado > contestaron else PAUSADO
            if all(t == "sticker" for t in rafaga["tipos"]):
                return SIN_RESPUESTA
            if canal == "whatsapp" and empresa.get("descansar") and self._puede_descansar:
                if self._dejar_en_espera(empresa, msg, rafaga, tarjeta, ahora):
                    return DESCANSO
                if previo := self._sacar_de_espera(eid, msg.numero, ahora):  # ya se entrega y seguía en la fila: todo junto
                    rafaga = descanso.con_mensaje(previo, msg, rafaga)
                    if not self._repetir_envios(empresa, msg.numero, rafaga, ahora):
                        return DESCANSO
            return self._responder(empresa, msg, rafaga, tarjeta, canal, ahora)

    def _responder(self, empresa: dict, msg: MensajeEntrante, rafaga: dict, tarjeta: dict | None, canal: str, ahora: datetime) -> str:
        """Contesta lo que escribió la persona. Se llama con el candado de ese chat tomado."""
        eid = empresa["id"]
        whatsapp = self._whatsapp_de(empresa, msg.numero, ahora)
        por_chat = canal == "whatsapp" and reserva_chat.activa(empresa)  # v3.47: agenda el bot, aquí mismo
        usa_agenda = reservas.activo(empresa) and canal == "whatsapp" and not por_chat
        # v3.10: dijo que ya es paciente o que ya habló con la dueña: aviso fijo y el bot no vuelve a escribir
        # v3.40: a la paciente ya se le avisó y nadie siguió: la atiende el bot, sin volver a decirle lo mismo
        encargo = encargos.de(empresa, msg.numero, ahora) if encargos.atiende(empresa, msg.numero, ahora) else None  # v3.51: la dueña pidió que le escriba
        avisada = canal == "whatsapp" and (bool(encargo) or bool(empresa.get("retomar_siempre")) and (bool(rafaga.get("retomado")) or self._ya_se_le_aviso(empresa, msg.numero)))
        if rafaga.get("paciente") and not avisada:
            return self._cerrar_paciente(empresa, msg, whatsapp, tarjeta, canal, ahora, rafaga)
        # v3.16: respuesta a un aviso de cita («Sí asistí», «Necesito reprogramar», «sin recordatorios»…)
        if rafaga["tipos"] == ["text"] and canal == "whatsapp":
            resultado = self._respuesta_a_aviso(empresa, msg, whatsapp, ahora)
            if resultado:
                return resultado
        # v3.39: eligió día y hora en la página y lo mandó por WhatsApp: entra directo a la agenda
        if rafaga["tipos"] == ["text"] and canal == "whatsapp" and reserva_web.activa(empresa) \
                and (pedido := reserva_web.leer_mensaje(msg.texto, empresa, self._zona)):
            if self._reservar_en_la_web(empresa, msg.numero, pedido, ahora, whatsapp)["ok"]:
                return RESPONDIDO  # si no se pudo (se llenó, ya tenía cita), lo resuelve Claude
        reserva = {"nombre": pagina.RESERVAR, "ruta": enlace, "palabras": []} if canal == "whatsapp" and (
            enlace := reserva_web.ruta(self._firmar, empresa, tarjeta)) else None
        cita = reserva_web.cita_en_curso(self._almacen, eid, msg.numero, ahora) if reserva or por_chat else None
        con_cita = not (reserva or por_chat) or cita is not None
        # v3.9: respuesta rápida (sin Claude) si el mensaje es solo una palabra clave
        if rafaga["tipos"] == ["text"] and not msg.anuncio:
            fija = reglas.respuesta_rapida(msg.texto, reglas.leer_respuestas_rapidas(empresa.get("respuestas_rapidas")))
            if fija and empresa.get("mapa_siempre") and self._le_falta_el_mapa(empresa, fija, avisos.pide_ubicacion(msg.texto)):
                fija = None  # v3.36: la contesta Claude, que manda el consultorio con su mapa
            if fija:
                fija = fija.replace("$dueno", empresa.get("dueno_nombre") or "la doctora")
                parte = pagina.que_mandar(empresa, msg.texto, fija, self._almacen.historial(eid, msg.numero), reserva, con_cita, por_chat) if canal == "whatsapp" else None
                envio, dicho = pagina.mandar(whatsapp, msg.numero, empresa, fija, parte, True) if parte else (whatsapp.enviar_texto(msg.numero, fija), fija)
                if envio:
                    self._almacen.agregar(eid, msg.numero, "assistant", dicho, ahora)
                    self._almacen.marcar_actividad(eid, "respuesta", ahora)
                    self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="bot",
                                        lineas_despues=[("bot", fija[:reglas.LARGO_LINEA])])
                    if por_chat:
                        self._vigilar_reserva(eid, msg.numero, bool(parte) and parte["nombre"] == pagina.RESERVAR, reserva_chat.ya_pregunto(fija), ahora)
                return RAPIDA
        del_video = self._ver_videos(empresa, whatsapp, msg.numero, rafaga["videos"], ahora) if rafaga["videos"] else []
        limite = int(empresa.get("historial_limite") or 20)
        historial = reglas.recortar_historial(self._almacen.historial(eid, msg.numero), limite)
        automaticas = []  # v3.36: lo que WhatsApp contestó solo a este mensaje va aparte, para que la charla termine en la persona
        while historial and historial[-1]["role"] == "assistant" and historial[-1]["content"].startswith(retomar.PREFIJO):
            automaticas.insert(0, historial.pop()["content"][len(retomar.PREFIJO):])
        if historial and historial[-1]["role"] == "assistant":  # v3.49.2: también al volver del descanso, si un aviso salió después de su mensaje
            historial = [*historial, {"role": "user", "content": retomar.NADIE_SIGUIO}]  # v3.40: Claude contesta a la persona, no a lo que ya se le dijo
        anterior = next((m["content"] for m in reversed(historial) if m["role"] == "assistant"), "")
        imagenes = self._fotos_para_claude(empresa, whatsapp, msg.numero, rafaga["fotos"][-MAX_FOTOS_CLAUDE:], ahora) if rafaga["fotos"] else []
        imagenes = del_video + imagenes  # en el orden que se le cuenta a Claude: primero las del video

        enviar_qr, notas, con_ubicacion, de_la_web, agendada, en_marcha = [], [], False, [], [], []
        con_pagina = canal == "whatsapp" and pagina.activa(empresa)
        # v3.38: los montos que este mensaje puede nombrar (None: el negocio no lo activó)
        permitidos = precios.de_la_empresa(empresa) | precios.de_la_duena(tarjeta) if empresa.get("cuidar_precios") else None

        def ejecutar(nombre, entrada):
            if nombre == pagina.NOMBRE:
                if not con_pagina:
                    return {"ok": False, "motivo": "sin_pagina"}
                parte = pagina.parte_de(empresa, str((entrada or {}).get("parte") or ""), reserva)
                if por_chat:
                    parte = pagina.las_dos(parte) if parte is reserva else pagina.para_mostrar(parte)
                de_la_web[:] = [parte]
                return {"ok": True, "nota": "El botón sale pegado a tu respuesta: escríbela ahora, sin la dirección."}
            if por_chat and nombre in reserva_chat.NOMBRES:
                en_marcha.append(nombre)
                return self._agendar_por_chat(empresa, msg.numero, nombre, entrada or {}, ahora, whatsapp, agendada)
            if nombre in ventas.NOMBRES:
                if malos := self._precios_inventados(nombre, entrada, permitidos):
                    return {"ok": False, "motivo": "precio_fuera_de_lista", "no_estan_en_la_lista": malos,
                            "que_hacer": "No se mandó. Repítelo solo con precios de la lista; si uno no está, déjalo vacío."}
                return self._herramienta_de_venta(empresa, msg.numero, nombre, entrada, whatsapp, ahora, notas)
            r = reservas.ejecutar_herramienta(nombre, entrada, self._almacen, empresa, msg.numero, ahora, self._zona)
            if nombre == "reservar_turno" and r.get("ok") and r.get("se_envia_qr"):
                enviar_qr.append(True)
            if permitidos is not None:
                permitidos.update(precios.numeros(str(r)))
            return r

        try:
            fotos = {"imagenes": imagenes} if imagenes else {}
            if canal != "whatsapp":
                extra = EXTRA_SOCIAL[reglas.trato(empresa)].format(canal=reglas.NOMBRES_CANAL[canal])
                respuesta = self._asistente(empresa).responder(historial, extra_sistema=extra)
            else:
                # v3.6: en WhatsApp siempre hay herramientas de venta (pedir cita, botones, imagen de
                # precios). Con la agenda activa, la cita se reserva con las de la agenda.
                dueno = empresa.get("dueno_nombre") or "la dueña"
                # v3.11: con un QR subido en Cobros (y sin agenda con adelanto), el bot lo manda a quien quiera pagar
                cobro = reservas.cobro(empresa)
                con_ubicacion = bool(empresa.get("ubicacion_boton") and avisos.con_mapa(empresa))
                con_qr = bool(cobro.get("qr_id")) and not usa_agenda and bool(self._url_base)
                # v3.12: sin agenda, igual sabe el día y la hora (para ofrecer «hoy mismo» si todavía hay horario)
                extra = (reservas.instrucciones(empresa, ahora, self._zona) if usa_agenda else reservas.ahora_es(ahora, self._zona)) \
                    + ventas.instrucciones(dueno, con_pedido=not usa_agenda and not por_chat, con_qr=con_qr,
                                           datos_pago=(cobro.get("instrucciones") or "").strip(), con_ubicacion=con_ubicacion) + (pagina.instrucciones(bool(reserva), con_cita, por_chat) if con_pagina else "") \
                    + (reserva_chat.instrucciones(empresa, cita, bool(self._url_base) and reserva_chat.paga_antes(self._almacen, empresa, msg.numero), self._zona, bool(reserva) and con_pagina) if por_chat else "") + quien_escribe(tarjeta, dueno) + (retomar.NOTA_PACIENTE if avisada else "") + (encargos.nota(encargo, dueno) if encargo else "") + retomar.nota_automatica(automaticas) + rafaga.get("charla", "") + rafaga.get("nota", "")
                herramientas = (reservas.HERRAMIENTAS if usa_agenda else []) + ventas.herramientas(con_pedido=not usa_agenda, con_qr=con_qr, con_ubicacion=con_ubicacion) \
                    + ([pagina.herramienta(empresa, bool(reserva), por_chat)] if con_pagina else [])
                if por_chat:
                    herramientas = reserva_chat.HERRAMIENTAS + [reserva_chat.pedir_cita(h) if h["name"] == "pedir_cita" else h for h in herramientas]
                respuesta = self._asistente(empresa).responder(historial, extra_sistema=extra, herramientas=herramientas,
                                                               ejecutar=ejecutar, **fotos)
        except Exception as e:
            log.exception("Fallo el asistente de %s para %s", empresa.get("slug"), ocultar_numero(msg.numero))
            if "credit balance" in str(e).lower():
                # v3.8.5: sin saldo en Anthropic el bot NO le escribe nada al cliente (ni la disculpa) y le
                # avisa al dueño una vez por día, con lo que se gastó y lo que sale el mes
                self._avisar_sin_credito(empresa, whatsapp, ahora)
                return SIN_CREDITO
            else:
                self._almacen.registrar_evento(eid, "error", f"Claude no respondió: {e.__class__.__name__}", ahora)
            if reglas.normalizar_texto(anterior) != reglas.normalizar_texto(RESPUESTA_ERROR):
                whatsapp.enviar_texto(msg.numero, RESPUESTA_ERROR)
                self._almacen.agregar(eid, msg.numero, "assistant", RESPUESTA_ERROR, ahora)
            return ERROR

        self._almacen.sumar_uso(eid, reglas.dia_local(ahora, self._zona), respuesta.entrada, respuesta.salida,
                               getattr(respuesta, "costo", None))
        if getattr(respuesta, "costo", None):
            self._avisar_poco_credito(empresa, whatsapp, ahora)
        if rafaga.get("retomado") and retomar.NADA in respuesta.texto:
            return VACIO  # v3.36: lo último era un «gracias»: no hace falta contestar
        texto, es_paciente = reglas.separar_paciente(respuesta.texto)
        if es_paciente and not (avisada and texto):
            return self._cerrar_paciente(empresa, msg, whatsapp, tarjeta, canal, ahora, rafaga)
        texto, pide_humano = reglas.separar_marca(texto)
        if permitidos is not None:
            texto = self._con_precios_de_la_lista(empresa, texto, permitidos, historial, ahora)
        texto = reglas.cierre_redes(texto, empresa, canal)  # v3.23: siempre manda al WhatsApp del negocio
        if texto and not notas and reglas.normalizar_texto(texto) == reglas.normalizar_texto(pagina.sin_nota(anterior)):
            # v3.8: nunca el mismo mensaje dos veces seguidas
            log.warning("[%s] respuesta igual a la anterior para %s: no se manda", empresa.get("slug"), ocultar_numero(msg.numero))
            return REPETIDO
        pidio_la_web = bool(de_la_web)
        if con_pagina and texto and not pide_humano and not de_la_web:
            # v3.37: preguntó por precios, tratamientos o reservas y Claude no mandó la página: va igual, una vez por charla
            preguntado = " ".join(rafaga.get("textos") or [msg.texto])
            de_la_web = [p for p in [pagina.que_mandar(empresa, preguntado, texto, historial, reserva, con_cita, por_chat)] if p]
        if pide_humano or (notas and not texto):
            de_la_web = []
        if notas and not texto:
            # Solo mandó botones o una imagen: queda anotado para que Claude sepa qué mostró
            self._almacen.agregar(eid, msg.numero, "assistant", " ".join(notas), ahora)
            self._almacen.marcar_actividad(eid, "respuesta", ahora)
        if texto or de_la_web:
            if de_la_web:
                envio, guardado = pagina.mandar(whatsapp, msg.numero, empresa, texto, de_la_web[0], not pidio_la_web)
                texto = texto or pagina.invita(de_la_web[0])
            else:
                envio, guardado = whatsapp.enviar_texto(msg.numero, texto), texto
            if envio:
                self._almacen.agregar(eid, msg.numero, "assistant", " ".join(notas + [guardado]), ahora)
                self._almacen.marcar_actividad(eid, "respuesta", ahora)
                self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="bot",
                                    lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
            else:
                # En Messenger e Instagram el motivo explica qué falta (revisión de la app, 24 horas, token)
                motivo = f": {envio.detalle}" if canal != "whatsapp" and envio.detalle else ""
                self._almacen.registrar_evento(eid, "error", f"Meta no aceptó la respuesta (código {envio.codigo}){motivo}.", ahora)
        if por_chat:
            con_enlace = bool(de_la_web) and de_la_web[0]["nombre"] == pagina.RESERVAR and bool(texto)
            self._vigilar_reserva(eid, msg.numero, con_enlace, bool(en_marcha or pide_humano) or reserva_chat.ya_pregunto(texto or ""), ahora)
        if enviar_qr and self._url_base:
            qr = reservas.cobro(empresa)["qr_id"]
            envio = whatsapp.enviar_imagen(msg.numero, f"{self._url_base}/pago/{empresa['slug']}/qr?v={qr}", "QR para pagar el adelanto")
            if not envio:
                self._almacen.registrar_evento(eid, "error", f"No se pudo mandar el QR de cobro (código {envio.codigo}).", ahora)
                self._dejar_listo(eid, {numero: texto}, quien, ahora)

        pregunto, extra_notas = " ".join(rafaga.get("textos") or [msg.texto]), []
        pide = rafaga.get("ubicacion") or avisos.pide_ubicacion(pregunto)
        dicho = " ".join([texto or "", *notas])
        enlaces = [s["mapa"] for s in avisos.con_mapa(empresa)] if empresa.get("mapa_siempre") else ["https://"]
        if con_ubicacion and pide and not any(x in dicho for x in (*enlaces, "[Mandaste la ubicación]")):
            # v3.28: preguntó dónde es y la respuesta no llevaba el mapa: se manda igual
            self._mandar_ubicacion(empresa, msg.numero, self._sede_nombrada(empresa, f"{pregunto} {texto or ''}"), whatsapp, extra_notas)
        if empresa.get("mapa_siempre"):
            # v3.36: ningún consultorio se nombra sin su mapa (una vez por charla, para no repetirlo en cada mensaje)
            ya = " ".join([dicho, *agendada, *extra_notas, *(m["content"] for m in historial if m["role"] == "assistant")])
            for sede in self._sedes_nombradas(empresa, dicho):  # también si lo nombra en unos botones
                if sede["mapa"].startswith("https://") and sede["mapa"] not in ya:
                    self._mandar_ubicacion(empresa, msg.numero, sede, whatsapp, extra_notas)
        if extra_notas:
            self._almacen.agregar(eid, msg.numero, "assistant", " ".join(extra_notas), ahora)
            notas += extra_notas

        escrito = " ".join(rafaga.get("textos") or [msg.texto or ""])
        cerrado = ((self._almacen.contacto_por_numero(eid, msg.numero) or {}).get("cerrado") if rafaga.get("retomado") else None)
        ya_resuelto = bool(cerrado and rafaga.get("ultimo") and cerrado >= datetime.fromisoformat(rafaga["ultimo"]))  # la dueña lo cerró mientras tanto
        if (pide_humano or pendientes.pide_llamada(escrito)) and not ya_resuelto:
            self._marcar_llamada(empresa, msg.numero, "Pidió que le llames" if pendientes.pide_llamada(escrito) else "El bot te pasó este chat", ahora, escrito)
        if pide_humano:
            horas = float(empresa.get("pausa_horas") or 12)
            self._pausar(eid, msg.numero, reglas.fin_de_pausa(ahora, horas))
            # En Messenger e Instagram va la cuenta completa (fb:… / ig:…; no es un teléfono): es lo
            # que el admin copia para borrar los datos si esa persona lo pide (BOT-RF-20, C-20).
            quien = f"...{msg.numero[-4:]}" if canal == "whatsapp" else f"de {reglas.NOMBRES_CANAL[canal]} {msg.numero}"
            self._almacen.registrar_evento(eid, "derivado", f"Chat {quien} pasado a {empresa.get('dueno_nombre') or 'la dueña'}.", ahora)
            sigue = self._esperar_a_la_duena(empresa, msg, rafaga, ahora)
            self._avisar_del_paciente(empresa, whatsapp, (AVISO_DUENO_SIGUE if sigue else AVISO_DUENO).format(
                cliente=reglas.etiqueta_contacto(msg.numero), horas=horas, minutos=retomar.minutos(empresa)), msg.numero, ahora)
            self._notificar_paciente(empresa, tarjeta, msg.numero, "quiere hablar contigo")
            return DERIVADO

        return RESPONDIDO if texto or notas or agendada else VACIO

    # ------------------------------------------------------------ ningún precio inventado (v3.38)
    @staticmethod
    def _precios_inventados(nombre: str, entrada: dict | None, permitidos: set | None) -> list[str]:
        """Los precios fuera de la lista que irían en unos botones o en la imagen de servicios."""
        if permitidos is None or nombre not in ("enviar_botones", "enviar_imagen_servicios"):
            return []
        e = entrada or {}
        items = [i for i in (e.get("items") or []) if isinstance(i, dict)]
        dicho = "\n".join(str(x or "") for x in (e.get("texto"), *(e.get("opciones") or []), e.get("titulo"), e.get("pie"),
                                                 *(v for i in items for v in (i.get("nombre"), i.get("detalle")))))
        columna = "\n".join(precios.con_moneda(str(i.get("precio") or "")) for i in items)
        return precios.fuera_de_lista(f"{dicho}\n{columna}", permitidos)

    def _con_precios_de_la_lista(self, empresa: dict, texto: str, permitidos: set, historial: list, ahora: datetime) -> str:
        """El mismo texto si sus precios están en la lista. Si no, Claude lo corrige una vez; si insiste, va un aviso fijo."""
        malos = precios.fuera_de_lista(texto, permitidos)
        if not malos:
            return texto
        eid, dueno = empresa["id"], empresa.get("dueno_nombre") or "la dueña"
        nuevo = ""
        try:  # sin herramientas: lo que tenía que anotar o mandar ya se hizo
            r = self._asistente(empresa).responder(historial, extra_sistema=precios.CORREGIR.format(
                texto=texto, montos=", ".join(malos), dueno=dueno))
            self._almacen.sumar_uso(eid, reglas.dia_local(ahora, self._zona), r.entrada, r.salida, getattr(r, "costo", None))
            nuevo = reglas.separar_marca(reglas.separar_paciente(r.texto)[0])[0]
        except Exception:
            log.exception("[%s] no se pudo corregir un precio", empresa.get("slug"))
        corregido = bool(nuevo) and not precios.fuera_de_lista(nuevo, permitidos)
        self._almacen.registrar_evento(eid, "aviso", f"El bot iba a decir un precio que no está en la lista ({', '.join(malos)}) y no se mandó. "
                                       + ("Lo corrigió solo." if corregido else f"Le dijo que se lo confirma {dueno}."), ahora)
        return nuevo if corregido else precios.RESPALDO[reglas.trato(empresa)].format(dueno=dueno)

    def _pausar(self, eid: int, numero: str, hasta: datetime) -> None:
        """Pausa el chat hasta `hasta`, sin acortar una pausa más larga (v3.10: la de un paciente es para siempre)."""
        try:
            actual = self._almacen.pausado_hasta(eid, numero)
        except Exception:
            actual = None
        if actual is None or actual < hasta:
            self._almacen.pausar(eid, numero, hasta)

    def _ya_se_le_aviso(self, empresa: dict, numero: str) -> bool:
        aviso = AVISO_PACIENTE[reglas.trato(empresa)].format(dueno=empresa.get("dueno_nombre") or "la dueña")
        return any(m["role"] == "assistant" and m["content"] == aviso for m in self._almacen.historial(empresa["id"], numero))

    def _cerrar_paciente(self, empresa: dict, msg: MensajeEntrante, whatsapp, tarjeta: dict | None, canal: str,
                         ahora: datetime, rafaga: dict | None = None) -> str:
        """v3.10: ya es paciente (o ya habló con la dueña): se le dice que ella le escribe, el chat queda en
        pausa «para siempre» (se reactiva borrando el chat en el panel) y se avisa a la dueña."""
        eid = empresa["id"]
        dueno = empresa.get("dueno_nombre") or "la dueña"
        texto = AVISO_PACIENTE[reglas.trato(empresa)].format(dueno=dueno)
        if whatsapp.enviar_texto(msg.numero, texto):
            self._almacen.agregar(eid, msg.numero, "assistant", texto, ahora)
            self._almacen.marcar_actividad(eid, "respuesta", ahora)
            self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
        self._pausar(eid, msg.numero, ahora + timedelta(days=reglas.DIAS_PACIENTE))
        if tarjeta and tarjeta.get("id") and not tarjeta.get("etapa_manual"):
            try:
                self._almacen.actualizar_contacto(eid, tarjeta["id"], {"etapa": "cliente", "etapa_manual": True, "sugerencia": ""})
            except Exception:
                log.exception("No se pudo marcar la tarjeta como paciente")
        quien = f"...{msg.numero[-4:]}" if canal == "whatsapp" else f"de {reglas.NOMBRES_CANAL[canal]} {msg.numero}"
        sigue = self._esperar_a_la_duena(empresa, msg, rafaga, ahora)
        self._almacen.registrar_evento(eid, "derivado", f"Chat {quien}: dice que ya es paciente. Pasó a {dueno} y " + (
            f"el bot sigue si nadie le contesta en {retomar.minutos(empresa)} minutos." if sigue else
            "el bot ya no le responde (para que vuelva a responder, borra ese chat en el panel)."), ahora)
        self._avisar_del_paciente(empresa, whatsapp, (AVISO_DUENO_PACIENTE_SIGUE if sigue else AVISO_DUENO_PACIENTE).format(
            cliente=reglas.etiqueta_contacto(msg.numero), minutos=retomar.minutos(empresa)), msg.numero, ahora)
        self._marcar_llamada(empresa, msg.numero, "Dice que ya es tu paciente", ahora, " ".join((rafaga or {}).get("textos") or [msg.texto or ""]))
        self._notificar_paciente(empresa, tarjeta, msg.numero, "dice que ya es tu paciente")
        return PACIENTE

    def simulador(self, capturador) -> "Servicios":
        """v3.9.1: la misma atención del bot, pero lo que «manda» queda en `capturador` (para probar desde el panel)."""
        copia = Servicios(self._almacen, lambda e: capturador, self._asistente, self._zona, self._url_base,
                          fabrica_clasificador=self._clasificador, fabrica_economica=self._economica, firmar=self._firmar)
        copia._puede_descansar = False
        return copia

    def resumen_gasto(self, empresa: dict, ahora: datetime) -> dict:
        """Crédito y gasto de la empresa (lo mismo que muestra el panel)."""
        hoy = reglas.dia_local(ahora, self._zona)
        desde = empresa.get("saldo_desde")
        if isinstance(desde, str) and desde:
            desde = date.fromisoformat(desde[:10])
        elif isinstance(desde, datetime):
            desde = desde.date()
        uso = self._almacen.uso(empresa["id"], min(hoy - timedelta(days=7), desde or hoy))
        pe = float(empresa.get("precio_entrada") or 0)
        ps = float(empresa.get("precio_salida") or 0)
        cr = reglas.resumen_credito(empresa.get("saldo_usd"), desde, uso, hoy, pe, ps)
        semana = sum(reglas.costo_del_dia(u, pe, ps) for u in uso if u["dia"] > hoy - timedelta(days=7))
        return {"credito": cr, "semana": semana, "mes": semana / 7 * 30}

    def _avisar_del_paciente(self, empresa: dict, whatsapp, texto: str, paciente: str, ahora: datetime, aviso: tuple[str, str] | None = None) -> None:
        """Avisos de pacientes (pedido de cita, quiere hablar con la doctora…): a la dueña y a las copias (v3.19).

        A las copias se les agrega «llámale a … y avísale». Si no escribieron al negocio en 24 horas, Meta no deja
        mandarles texto libre: entonces va la plantilla aviso_para_equipo, si está aprobada.
        """
        dueno = empresa.get("dueno_numero")
        if self._por_la_app(empresa, texto, ahora, aviso):
            dueno = ""  # v3.45: ella lo tiene en su app; si su número también es una copia, le llega como copia
        elif pendientes.config(empresa)["automatico"]:
            # v3.27: tiene que llegarle aunque no le haya escrito al negocio en 24 horas
            dueno = pendientes.numero_de_la_duena(empresa)
            if dueno and dueno != paciente:
                self._escribir_a_la_duena(empresa, texto, ahora)
        elif dueno and dueno != paciente:
            whatsapp.enviar_texto(dueno, texto)
        estados = (empresa.get("avisos_plantillas") or {}).get("estados") or {}
        for copia in avisos.copias(empresa):
            if copia["numero"] in (paciente, dueno):
                continue
            try:
                self._ultimo_aviso[(empresa["id"], copia["numero"])] = texto
                self._respaldos.pop((empresa["id"], copia["numero"]), None)
                envio = whatsapp.enviar_texto(copia["numero"], avisos.texto_para_copia(copia, texto))
                if not envio and envio.codigo == 131047 and (plantilla := avisos.plantilla_aprobada("equipo", estados)):
                    envio = self._aviso_con_plantilla(whatsapp, copia, plantilla, texto)
                if not envio:
                    self._almacen.registrar_evento(empresa["id"], "error", f"No se pudo pasar el aviso a {copia['nombre']} "
                                                   f"(código {envio.codigo}): si no le escribió al negocio en 24 horas, "
                                                   "hace falta la plantilla aviso_para_equipo aprobada.", ahora)
            except Exception:
                log.exception("No se pudo pasar el aviso a una copia de %s", empresa.get("slug"))

    @staticmethod
    def _aviso_con_plantilla(whatsapp, copia: dict, plantilla: str, texto: str):
        return whatsapp.enviar_plantilla(copia["numero"], plantilla, "es", [
            avisos.limpiar_parametro(copia["nombre"]), avisos.limpiar_parametro(texto),
            avisos.limpiar_parametro(copia["llamar"])])

    def _rescatar_aviso(self, empresa: dict, falla: FallaDeEntrega, ahora: datetime) -> bool:
        """v3.25: Meta suele aceptar el texto y avisar DESPUÉS que no lo entregó (131047: la copia no le
        escribió al negocio en 24 horas). Entonces el aviso va de nuevo con la plantilla aviso_para_equipo."""
        if falla.codigo != 131047:
            return False
        mandado, *respaldo = self._respaldos.pop((empresa["id"], falla.numero), None) or (None,)
        if mandado and ahora - mandado <= PLAZO_RESPALDO:
            return self._mandar_respaldo(empresa, self._whatsapp(empresa), falla.numero, *respaldo)
        texto = self._ultimo_aviso.pop((empresa["id"], falla.numero), None)
        copia = next((c for c in avisos.copias(empresa) if c["numero"] == falla.numero), None)
        estados = (empresa.get("avisos_plantillas") or {}).get("estados") or {}
        plantilla = avisos.plantilla_aprobada("equipo", estados)
        if not (texto and copia and plantilla):
            return False
        try:
            return bool(self._aviso_con_plantilla(self._whatsapp(empresa), copia, plantilla, texto))
        except Exception:
            log.exception("No se pudo mandar con plantilla el aviso de %s", empresa.get("slug"))
            return False

    # ------------------------------------------------------------------ avisos a la dueña y solicitudes (v3.26)
    def notificar(self, empresa: dict | None, titulo: str, texto: str, enlace: str = pendientes.ENLACE, numeros=(), citas=()) -> int:
        """Notificación del panel en los celulares del negocio (o del administrador, con `None`).
        `numeros` y `citas`: de quién habla, para abrir a esa persona al tocarla."""
        enlace = self._a_la_bandeja(empresa, titulo, texto, enlace, numeros, citas)
        return notificaciones.avisar(self._almacen, self._notificador, empresa["id"] if empresa else None, titulo, texto, enlace)

    def _a_la_bandeja(self, empresa: dict | None, titulo: str, texto: str, enlace: str, numeros=(), citas=(), privado: bool = False) -> str:
        """v3.46: guarda el aviso en la app y devuelve a dónde lleva la notificación. Si falla, la notificación sale igual."""
        if not empresa or not pendientes.config(empresa)["por_app"]:
            return enlace
        try:
            with self._lock_de(empresa["id"], "bandeja"):
                ahora = self._reloj()
                antes = (self._almacen.empresa(empresa["id"]) or {}).get("bandeja") or []
                nueva = bandeja.con_uno_mas(antes, titulo, texto, enlace, ahora, numeros, citas, privado)
                self._almacen.actualizar_empresa(empresa["id"], {"bandeja": nueva}, ahora)
            return bandeja.enlace_de(nueva[-1])
        except Exception:
            log.exception("No se pudo guardar en la app una notificación de %s", empresa.get("slug"))
            return enlace

    def leer_avisos(self, empresa: dict, usuario_id: int, ids: list[int], ahora: datetime, leidos: bool = True) -> None:
        """Los marca como leídos por esta persona, o los devuelve a los pendientes."""
        with self._lock_de(empresa["id"], "bandeja"):
            avisos_ = (self._almacen.empresa(empresa["id"]) or {}).get("bandeja") or []
            if any(a["id"] in ids and (usuario_id in a["vistos"]) != leidos for a in avisos_):
                self._almacen.actualizar_empresa(empresa["id"], {"bandeja": [
                    {**a, "vistos": [u for u in a["vistos"] if u != usuario_id] + [usuario_id] * leidos} if a["id"] in ids else a for a in avisos_]}, ahora)

    def _marcar_llamada(self, empresa: dict, numero: str, motivo: str, ahora: datetime, dicho: str = "") -> None:
        """v3.43: queda en «Pendientes», con el motivo, hasta que la dueña lo resuelva. Si falla, la charla sigue igual."""
        if agenda_negocio._es_numero_de_prueba(numero):
            return
        try:
            tarjeta = self._almacen.anotar_contacto(empresa["id"], numero, ahora)
            desde = tarjeta.get("llamar")
            if not desde or agenda_negocio.ya_le_llamo(tarjeta) or ahora - desde > timedelta(hours=24):  # si insiste el mismo día, no se le recuerda dos veces a la dueña
                desde = ahora
            dicho = reglas.recortar(dicho, pendientes.LARGO_MOTIVO)
            self._almacen.actualizar_contacto(empresa["id"], tarjeta["id"], {"llamar": desde, "llamar_por": f"{motivo}. Dijo: «{dicho}»" if dicho else f"{motivo}."})
        except Exception:
            log.exception("No se pudo dejar en Pendientes a %s", ocultar_numero(numero))

    def _notificar_paciente(self, empresa: dict, tarjeta: dict | None, numero: str, que: str) -> None:
        if pendientes.config(empresa)["activo"]:
            nombre = clientes.nombre_de(tarjeta or {}) or reglas.etiqueta_contacto(numero)
            self.notificar(empresa, f"{nombre} {que}", "El bot ya no le responde: escríbele o llama lo antes posible.", pendientes.ENLACE_PENDIENTES, [numero])

    def _mandar_respaldo(self, empresa: dict, whatsapp, numero: str, tipo: str, params: list[str]) -> bool:
        """El último dato de la plantilla es el texto: si no entra en una, va en varias (la lista de la mañana puede ser larga)."""
        plantilla = avisos.plantilla_aprobada(tipo, (empresa.get("avisos_plantillas") or {}).get("estados") or {})
        if not plantilla:
            return False
        fijos = [avisos.limpiar_parametro(p) for p in params[:-1]]
        try:
            return all([bool(whatsapp.enviar_plantilla(numero, plantilla, "es", [*fijos, avisos.limpiar_parametro(parte)]))
                        for parte in avisos.en_partes(params[-1])])
        except Exception:
            log.exception("No se pudo mandar la plantilla %s de %s", plantilla, empresa.get("slug"))
            return False

    def _escribir_con_respaldo(self, empresa: dict, numero: str, texto: str, tipo: str, params: list[str], ahora: datetime) -> bool:
        """Un WhatsApp a la dueña o al administrador. Si pasaron 24 horas desde que escribió, va con la plantilla:
        Meta lo dice en el momento o después (entonces lo manda _rescatar_aviso)."""
        whatsapp = self._whatsapp(empresa)
        try:
            self._respaldos[(empresa["id"], numero)] = (ahora, tipo, params)
            envio = whatsapp.enviar_texto(numero, texto)
        except Exception:
            log.exception("No se pudo escribir un aviso de %s", empresa.get("slug"))
            return False
        if envio:
            return True
        self._respaldos.pop((empresa["id"], numero), None)
        if envio.codigo == 131047 and self._mandar_respaldo(empresa, whatsapp, numero, tipo, params):
            return True
        self._almacen.registrar_evento(empresa["id"], "error", f"WhatsApp no aceptó un aviso para ...{numero[-4:]} (código {envio.codigo}).", ahora)
        return False

    def enviar_recordatorios(self, empresa: dict, ahora: datetime) -> list[tuple[str, str]]:
        """Los recordatorios a la dueña que tocan en esta vuelta. Los corre la tarea de fondo."""
        cfg, largos, de_quien = pendientes.config(empresa), {}, {}
        hechos = pendientes.recordar(self._almacen, empresa, ahora, self._zona, largos, de_quien)
        for titulo, texto in hechos:
            self.notificar(empresa, titulo, texto, pendientes.enlace_de(titulo, reglas.dia_local(ahora, self._zona)), **de_quien.get(titulo, {}))
            if cfg["whatsapp"]:
                self._escribir_a_la_duena(empresa, largos.get(titulo) or f"🔔 {titulo}. {texto}", ahora)
            else:
                self._por_la_app(empresa, f"{titulo}. {texto}", ahora, None)
        if citas := pendientes.sin_saber_si_vinieron(self._almacen, empresa, ahora, self._zona):
            texto = encuesta.texto_vinieron(citas, self._zona, ahora)
            self.notificar(empresa, "¿Vinieron tus pacientes?" if len(citas) > 1 else "¿Vino tu paciente?", texto,
                           preguntas.ENLACE if cfg["por_app"] and empresa.get("preguntas_duena") else pendientes.ENLACE, citas=[c["id"] for c in citas])
            self._escribir_a_la_duena(empresa, texto, ahora)
            self._almacen.actualizar_empresa(empresa["id"], {"pregunta_duena": {"citas": [c["id"] for c in citas], "fecha": ahora.isoformat()}}, ahora)
            hechos.append(("¿Vinieron?", texto))
        if cfg["sesiones"]:
            hechos += self._seguir_sesiones(empresa, ahora)
        return hechos

    # ------------------------------------------------------------------ sesiones y cobro (v3.29)
    def _seguir_sesiones(self, empresa: dict, ahora: datetime) -> list[tuple[str, str]]:
        """Le pregunta a la dueña por los que vinieron, invita a los pacientes a los que ya les toca y manda las cuentas."""
        eid, hechos = empresa["id"], []
        fallo = empresa.get("pregunta_sesiones_fallo")  # si WhatsApp no la aceptó, se prueba de nuevo una vez por hora
        espera = fallo and ahora - datetime.fromisoformat(fallo) < timedelta(hours=1)
        antes, listas = self._pregunta_de_sesiones(empresa, ahora), (empresa.get("pregunta_sesiones") or {}).get("listas") or []
        sin_contestar = [i for i in antes if i not in listas]
        lugar = sesiones.MAXIMO - len(sin_contestar)  # si no caben más, los nuevos esperan: no se pierde ninguno de los que faltan
        if nuevos := [] if espera else sesiones.por_preguntar(self._almacen, empresa, ahora, self._zona)[:lugar]:
            planes = {}
            for s in nuevos:
                cambios = planes[s["id"]] = {}
                visitas = ({**a, **planes.get(a["id"], {})} for a in self._almacen.seguimientos(eid, s["paciente_id"]))  # con lo de esta misma tanda
                plan = next((a for a in visitas if a["inicio"] < s["inicio"] and a["faltan"] is not None), None)
                if plan and plan["faltan"] and s["faltan"] is None:  # venía de un plan: esta fue una de esas sesiones
                    cambios.update(faltan=plan["faltan"] - 1, cada_dias=plan["cada_dias"])
            texto = sesiones.texto_pregunta([{**s, **planes[s["id"]]} for s in nuevos], self._zona)
            nombres = pendientes._juntar([s["paciente_nombre"] for s in nuevos])
            if self._escribir_a_la_duena(empresa, texto, ahora, (f"¿Cómo quedó {nombres}?" if len(nuevos) == 1 else f"¿Cómo quedaron {nombres}?",
                                                                 "Cuéntame cuántas sesiones faltan y cuánto cobraste.")):
                for s in nuevos:
                    self._almacen.actualizar_seguimiento(eid, s["id"], {**planes[s["id"]], "preguntado": ahora}, ahora)
                self._almacen.actualizar_empresa(eid, {"pregunta_sesiones_fallo": None, "pregunta_sesiones": {
                    "citas": ([i for i in antes if i in listas] + sin_contestar + [s["cita_id"] for s in nuevos])[-sesiones.MAXIMO:],
                    "ultimas": [s["cita_id"] for s in nuevos], "fecha": ahora.isoformat(), "listas": listas if antes else []}}, ahora)
                hechos.append(("Sesiones y cobro", texto))
            else:
                self._almacen.actualizar_empresa(eid, {"pregunta_sesiones_fallo": ahora.isoformat()}, ahora)
        cfg_avisos = avisos.config(empresa)
        for s in sesiones.les_toca(self._almacen, empresa, ahora, self._zona) if cfg_avisos["activo"] else []:
            if not self._almacen.es_nuevo(eid, f"sesion:{s['cita_id']}:{reglas.dia_local(ahora, self._zona)}", ahora):
                continue  # si Meta todavía no aprobó la plantilla, se prueba otra vez mañana
            resultado = self._avisar(empresa, cfg_avisos, self._almacen.cita(eid, s["cita_id"]), "sesion", self._whatsapp(empresa), ahora)
            if resultado == ahora.isoformat():
                # con «proxima», el día que conteste queda anotado y le llega a la dueña
                self._almacen.actualizar_seguimiento(eid, s["id"], {"avisado": ahora, "paso": "proxima"}, ahora)
            hechos.append(("Ya le toca", s["paciente_nombre"]))
        for clave, texto in sesiones.resumenes(self._almacen, empresa, ahora, self._zona):
            if self._escribir_a_la_duena(empresa, texto, ahora, ("Tus cuentas están listas", "Ábrelas para ver los montos.")):  # si no salió, se prueba en la vuelta siguiente
                ya = self._almacen.empresa(eid).get("cuentas_enviadas") or []
                self._almacen.actualizar_empresa(eid, {"cuentas_enviadas": [*ya, clave][-6:]}, ahora)
                hechos.append(("Cuentas", texto))
        return hechos

    @staticmethod
    def _pregunta_de_sesiones(empresa: dict, ahora: datetime) -> list[int]:
        """Las citas por las que se le preguntó hace poco (también las ya contestadas, por si corrige algo)."""
        pregunta = empresa.get("pregunta_sesiones") or {}
        vigente = pregunta.get("citas") and ahora - datetime.fromisoformat(pregunta["fecha"]) <= sesiones.VIGENCIA
        return list(pregunta["citas"]) if vigente else []

    def _respuesta_de_sesiones(self, empresa: dict, msg: MensajeEntrante, ahora: datetime, whatsapp=None) -> str | None:
        """«Ana 5 más, cada semana, 250»: lo que contesta la dueña, en sus palabras. None: el mensaje era para otra cosa."""
        if msg.tipo != "text" or not pendientes.config(empresa)["sesiones"] or msg.numero != pendientes.numero_de_la_duena(empresa):
            return None
        ids, eid = self._pregunta_de_sesiones(empresa, ahora), empresa["id"]
        if not ids or not sesiones.parece_respuesta(msg.texto):
            return None
        if msg.enviado and msg.enviado < int(datetime.fromisoformat(empresa["pregunta_sesiones"]["fecha"]).timestamp()) - 3600:
            return None  # llegó tarde: es de antes de la pregunta
        todos = {s["cita_id"]: s for s in self._almacen.seguimientos(eid, limite=400)}
        lista = [todos[i] for i in ids if i in todos]
        if not lista:  # se borraron esos pacientes: ya no hay nada que preguntar
            self._almacen.actualizar_empresa(eid, {"pregunta_sesiones": {}}, ahora)
            return None
        whatsapp = whatsapp or self._whatsapp(empresa)
        leidos: list[dict] | None = []
        try:
            r = self._economica(empresa).responder([{"role": "user", "content": sesiones.para_leer(msg.texto, lista, ahora, self._zona, empresa["pregunta_sesiones"].get("ultimas"))}], extra_sistema=sesiones.SISTEMA)
            self._almacen.sumar_uso(eid, reglas.dia_local(ahora, self._zona), r.entrada, r.salida, getattr(r, "costo", None))
            leidos = sesiones.leer(r.texto, len(lista))
        except Exception:
            log.exception("No se pudo leer lo que contó la dueña de %s", empresa.get("slug"))
        if leidos is None:
            return None
        if not leidos:
            if (empresa.get("pregunta_duena") or {}).get("citas"):
                return None  # puede estar contestando «¿vinieron?»
            whatsapp.enviar_texto(msg.numero, sesiones.NO_ENTENDI.format(nombre=avisos.primer_nombre(lista[-1]["paciente_nombre"])))
            return SESIONES
        anotados = []
        for dicho in leidos:
            s = lista[dicho["n"] - 1]
            plan = {k: dicho[k] for k in ("faltan", "cada_dias", "saldo", "indicacion") if k in dicho}
            if plan.get("faltan") == 0:
                plan["cada_dias"] = None
            nuevo = self._almacen.actualizar_seguimiento(eid, s["id"], plan, ahora)
            cita = self._almacen.cita(eid, s["cita_id"])
            cobro = {k: dicho[k] for k in ("cobrado", "metodo_pago") if k in dicho}
            if "cobrado" in cobro and "metodo_pago" not in cobro and not cita["metodo_pago"]:
                cobro["metodo_pago"] = "otro"
            if cobro:
                cita = self._almacen.actualizar_cita(eid, cita["id"], cobro, ahora)
            anotados.append({**nuevo, "cobrado": cita["cobrado"], "metodo_pago": cita["metodo_pago"]})
            todos[s["cita_id"]] = nuevo
        self._almacen.actualizar_empresa(eid, {"pregunta_sesiones": {
            **empresa["pregunta_sesiones"], "listas": sorted({*(empresa["pregunta_sesiones"].get("listas") or []), *(a["cita_id"] for a in anotados)})}}, ahora)
        listas = self._almacen.empresa(eid)["pregunta_sesiones"]["listas"]
        faltan = [s["paciente_nombre"] for s in lista if s["cita_id"] not in listas]
        whatsapp.enviar_texto(msg.numero, sesiones.texto_anotado(anotados, faltan))
        return SESIONES

    # ------------------------------------------------------------ la app de la dueña (v3.45)
    def _anotar_en_la_app(self, eid: int, ahora: datetime, *mensajes: dict) -> None:
        """Suma al chat de la app. Cada mensaje: {«de»: «bot» o «yo», «texto», «personas», «privado»: solo lo ve la dueña}."""
        with self._lock_de(eid, "chat_app"):
            antes = (self._almacen.empresa(eid) or {}).get("chat_app") or []
            nuevos = [{"personas": [], "privado": False, **m, "fecha": ahora.isoformat()} for m in mensajes]
            self._almacen.actualizar_empresa(eid, {"chat_app": [*antes, *nuevos][-preguntas.CHAT:]}, ahora)

    def _tiene_la_app(self, empresa: dict) -> bool:
        """Si algún celular de la dueña recibe las notificaciones: sin eso, lo que se le mande por la app no lo ve nadie."""
        return any((self._almacen.usuario(s["usuario_id"]) or {}).get("rol") == "dueno" for s in self._almacen.suscripciones(empresa["id"]))

    def _por_la_app(self, empresa: dict, texto: str, ahora: datetime, aviso: tuple[str, str] | None) -> bool:
        """El texto entero va al chat de la app. `aviso`: lo que se lee con el celular bloqueado (None: ya le sonó otra notificación).
        False: no le llegó a ningún celular suyo, y va por WhatsApp como siempre."""
        if not pendientes.config(empresa)["por_app"] or not self._tiene_la_app(empresa):
            return False
        if aviso and not self._notificar_a_la_duena(empresa, *aviso):
            return False
        try:
            self._anotar_en_la_app(empresa["id"], ahora, {"de": "bot", "texto": texto, "privado": True})
        except Exception:
            log.exception("No se pudo guardar en la app un aviso de %s", empresa.get("slug"))
            return bool(aviso)
        return True

    def conversar(self, empresa: dict, texto: str, ahora: datetime, de_la_duena: bool = True, quien: str = "") -> None:
        """Lo que escriben en el chat de la app: contesta lo que preguntó el bot, pide un cambio, anota un consejo o pregunta por la agenda.
        La asistente solo pregunta por la agenda."""
        eid, texto = empresa["id"], texto.strip()[:preguntas.LARGO]
        numero = pendientes.numero_de_la_duena(empresa)
        if de_la_duena:
            buzon, msg = _Buzon(), MensajeEntrante(f"app-{ahora.timestamp()}", numero, "text", texto)
            hecho = False
            if pendientes.config(empresa)["activo"]:
                if (pedido := solicitudes.leer_mensaje(texto)) is not None:
                    hecho = self._recibir_solicitud(empresa, msg, pedido, ahora, buzon, "panel")
                elif dicho := consejos.leer_mensaje(texto):
                    nuevos, respuesta = consejos.anotar(empresa.get("consejos") or "", *dicho)
                    self._almacen.actualizar_empresa(eid, {"consejos": nuevos}, ahora)
                    hecho = buzon.enviar_texto(numero, respuesta)
                elif not (ordenes.activas(empresa) and ordenes.es_para_hacer(empresa, texto, ahora)):  # v3.46: un pedido no es la respuesta a lo que el bot preguntó
                    hecho = self._respuesta_de_sesiones(empresa, msg, ahora, buzon) or self._respuesta_de_la_duena(empresa, msg, ahora, buzon)
                    if hecho and ordenes.activas(empresa) and buzon.textos and buzon.textos[-1].startswith(sesiones.NO_ENTENDI.split("{")[0]):
                        hecho = False  # no era eso: que lo vea quien también hace
            if hecho:
                self._anotar_en_la_app(eid, ahora, {"de": "yo", "texto": texto, "privado": True},
                                       *({"de": "bot", "texto": t, "privado": True} for t in buzon.textos))
                return
        if not self.preguntar(empresa, texto, ahora, de_la_duena, quien, en_la_app=True):
            privado = de_la_duena and ordenes.habla_de_dinero(texto)
            self._anotar_en_la_app(eid, ahora, {"de": "yo", "texto": texto, "privado": privado}, {"de": "bot", "texto": preguntas.NO_ENTENDI, "privado": privado})

    def _escribir_a_la_duena(self, empresa: dict, texto: str, ahora: datetime, aviso: tuple[str, str] | None = None) -> bool:
        if self._por_la_app(empresa, texto, ahora, aviso):
            return True
        numero = pendientes.numero_de_la_duena(empresa)
        if not numero:
            return False
        nombre = avisos.primer_nombre(empresa.get("dueno_nombre") or "")
        sin_saludo = re.sub(r"^Buenos días[^\n]*\n+", "", texto).removeprefix("🔔 ")  # la plantilla ya saluda
        return self._escribir_con_respaldo(empresa, numero, texto, "duena", [nombre, sin_saludo], ahora)

    # ------------------------------------------------------------------ encuesta después de la cita (v3.27)
    def _ultima_vez(self, empresa: dict, numero: str) -> str:
        """« La última vez, el lunes 14, puso 4 de 5 y dijo «…».», para el aviso de una cita nueva."""
        if not pendientes.config(empresa)["automatico"]:
            return ""
        paciente = self._almacen.paciente_por_telefono(empresa["id"], reglas.normalizar_numero(numero))
        contados = [s for s in self._almacen.seguimientos(empresa["id"], paciente["id"], 10) if encuesta.resumen(s)] if paciente else []
        return f" La última vez, el {reservas.texto_dia(contados[0]['inicio'], self._zona)}, {encuesta.resumen(contados[0])}." if contados else ""

    def _marcar_asistencia(self, empresa: dict, cita_id: int, vino: bool, quien: str, ahora: datetime) -> dict | None:
        """La cita queda «Atendida» o «No asistió» sin que nadie toque el panel (si ya estaba cerrada, no se cambia)."""
        cita = self._almacen.cita(empresa["id"], cita_id)
        if not cita or cita["estado"] not in encuesta.SIN_CERRAR:
            return cita
        estado = {**avisos.estado_avisos(cita), "respuesta": "asistio" if vino else "no_asistio"}
        self._almacen.registrar_evento(empresa["id"], "cita", f"{quien} dijo que {cita['paciente_nombre']} {'vino' if vino else 'no vino'} "
                                       f"a su cita del {reservas.resumen(cita, self._zona)['dia']}.", ahora)
        return self._almacen.actualizar_cita(empresa["id"], cita_id, {"estado": "atendida" if vino else "no_asistio", "avisos": estado}, ahora)

    def _responder_encuesta(self, empresa: dict, msg: MensajeEntrante, tarjeta: dict | None, ahora: datetime) -> str | None:
        """El paciente contesta la encuesta. None: el mensaje sigue su camino normal (Claude, o la dueña a mano)."""
        cfg = pendientes.config(empresa)
        if not cfg["automatico"] or msg.tipo != "text":
            return None
        eid = empresa["id"]
        with self._lock_de(eid, msg.numero):
            s = self._almacen.seguimiento_abierto(eid, reglas.normalizar_numero(msg.numero), encuesta.ABIERTOS, ahora - encuesta.VIGENCIA)
            if not s or (msg.enviado and msg.enviado < int(s["creada"].timestamp())):  # lo escribió antes de la encuesta y llegó tarde
                return None
            if s["inicio"] > s["actualizada"]:  # la cita se movió para después de la encuesta: esa pregunta ya no vale
                self._almacen.actualizar_seguimiento(eid, s["id"], {"paso": "fin"}, ahora)
                return None
            whatsapp = self._whatsapp(empresa)
            if avisos.leer_respuesta(msg.texto, {"ayuda"}):  # «necesito ayuda» o «sin recordatorios»
                self._almacen.actualizar_seguimiento(eid, s["id"], {"paso": "fin"}, ahora)
                return self._respuesta_a_aviso(empresa, msg, whatsapp, ahora)
            nombre, doctora = avisos.primer_nombre(s["paciente_nombre"]), avisos.config(empresa)["doctora"]
            paso = encuesta.responder(s, msg.texto, nombre, doctora, cfg["google"])
            if not paso:
                return None
            cambios = {**paso.cambios, "alerta": True} if paso.alerta else paso.cambios
            nuevo = self._almacen.actualizar_seguimiento(eid, s["id"], cambios, ahora)
            if s["paso"] == "asistio" and nuevo["asistio"] is not None:
                self._marcar_asistencia(empresa, s["cita_id"], nuevo["asistio"], "El paciente", ahora)
            if paso.alerta:
                self._alertar(empresa, nuevo, msg.numero, ahora)
            falto = nuevo["asistio"] is False and bool(nuevo["motivo"]) and nuevo["paso"] == "fin"
            if falto:
                r = reservas.resumen(self._almacen.cita(eid, s["cita_id"]), self._zona)
                self._escribir_a_la_duena(empresa, f"📅 {s['paciente_nombre']} no fue a su cita del {r['dia']} a las {r['hora']}. "
                                          f"Dijo: «{nuevo['motivo'][:200]}». 👉 {reglas.etiqueta_contacto(msg.numero)}", ahora,
                                          (f"{s['paciente_nombre']} no fue a su cita", "Ábrelo para ver qué pasó."))
            respuesta = paso.respuesta
            if paso.seguir:
                # El bot no atiende a quien está en los contactos de la dueña o con el chat en pausa: se deja anotado y se le avisa
                callado = bool(tarjeta and tarjeta.get("en_agenda")) or reglas.esta_pausado(self._almacen.pausado_hasta(eid, msg.numero), ahora)
                if "?" in msg.texto and not callado:
                    return None  # pregunta algo: lo responde Claude, con la encuesta en el historial
                datos = {"nombre": nombre, "doctora": doctora}
                if encuesta.pide_un_dia(msg.texto, reglas.dia_local(ahora, self._zona)):
                    pedido = self._herramienta_de_venta(empresa, msg.numero, "pedir_cita", {
                        "nombre": s["paciente_nombre"], "motivo": s["servicio"] or "próxima sesión", "sede": s["sede"],
                        "preferencia": msg.texto[:120]}, whatsapp, ahora, [])
                    if pedido.get("ok"):
                        respuesta = encuesta.TEXTOS["anotada"].format(**datos, texto=msg.texto.strip()[:120])
                    else:  # un día que no se atiende: no se anotó nada, así que se espera otro
                        self._almacen.actualizar_seguimiento(eid, s["id"], {"paso": "proxima"}, ahora)
                        respuesta = encuesta.TEXTOS["cerrado"].format(**datos)
                elif falto:
                    respuesta = encuesta.TEXTOS["pasado" if callado else "otro_dia"].format(**datos)
                else:
                    return None
            self._almacen.agregar(eid, msg.numero, "user", msg.texto, ahora)
            if whatsapp.enviar_texto(msg.numero, respuesta):
                self._almacen.agregar(eid, msg.numero, "assistant", respuesta, ahora)
                self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", respuesta[:reglas.LARGO_LINEA])])
            return ENCUESTA

    def _alertar(self, empresa: dict, s: dict, numero: str, ahora: datetime) -> None:
        """Nota baja o una molestia: que la dueña lo llame hoy."""
        self._almacen.registrar_evento(empresa["id"], "derivado", f"{s['paciente_nombre']} necesita que lo llames: mira su historial.", ahora)
        self.notificar(empresa, f"Llama a {s['paciente_nombre']}", "Respondió la encuesta y necesita que le hables.", numeros=[numero])
        self._escribir_a_la_duena(empresa, f"⚠️ Llama hoy a {s['paciente_nombre']} 👉 {reglas.etiqueta_contacto(numero)}. "
                                  f"Después de su cita {encuesta.resumen(s) or 'contó que algo no estuvo bien'}.", ahora)

    def _se_espera_a_la_duena(self, empresa: dict, ahora: datetime) -> bool:
        """Si hay una pregunta del bot que la dueña todavía puede contestar (sesiones y cobro, o «¿vinieron?»)."""
        cfg, pregunta = pendientes.config(empresa), empresa.get("pregunta_duena") or {}
        return bool(cfg["sesiones"] and self._pregunta_de_sesiones(empresa, ahora)) or bool(
            cfg["automatico"] and pregunta.get("citas") and ahora - datetime.fromisoformat(pregunta["fecha"]) <= timedelta(hours=20))

    def _respuesta_de_la_duena(self, empresa: dict, msg: MensajeEntrante, ahora: datetime, whatsapp=None) -> str | None:
        """«sí», «Luis no»: lo que contesta la dueña a «¿vinieron?»."""
        pregunta = empresa.get("pregunta_duena") or {}
        if not pregunta.get("citas") or msg.tipo != "text" or msg.numero != pendientes.numero_de_la_duena(empresa) \
                or not pendientes.config(empresa)["automatico"] or ahora - datetime.fromisoformat(pregunta["fecha"]) > timedelta(hours=20):
            return None
        if msg.enviado and msg.enviado < int(datetime.fromisoformat(pregunta["fecha"]).timestamp()):
            return None  # lo escribió antes de esta pregunta y llegó tarde: contesta otra cosa
        eid, whatsapp = empresa["id"], whatsapp or self._whatsapp(empresa)
        citas = [c for c in (self._almacen.cita(eid, i) for i in pregunta["citas"]) if c and c["estado"] in encuesta.SIN_CERRAR and c["inicio"] < ahora]
        dicho = encuesta.leer_vinieron(msg.texto, citas) if citas else None
        if dicho == {}:
            whatsapp.enviar_texto(msg.numero, "¿Quién no vino? Dímelo con nombre y apellido, por ejemplo "
                                  f"«{citas[-1]['paciente_nombre']} no».")
            return ASISTENCIA
        if not dicho:
            if citas and encuesta.duda(msg.texto):
                whatsapp.enviar_texto(msg.numero, "No pasa nada, lo dejo sin marcar.")
                return ASISTENCIA
            return None
        quien = empresa.get("dueno_nombre") or "La dueña"
        for c in citas:
            if c["id"] in dicho:
                self._marcar_asistencia(empresa, c["id"], dicho[c["id"]], quien, ahora)
                s = self._almacen.crear_seguimiento(eid, c["paciente_id"], c["id"], "fin", ahora)
                if s["asistio"] is None:
                    self._almacen.actualizar_seguimiento(eid, s["id"], {"asistio": dicho[c["id"]]}, ahora)
        faltan = [c["id"] for c in citas if c["id"] not in dicho]
        self._almacen.actualizar_empresa(eid, {"pregunta_duena": {**pregunta, "citas": faltan}}, ahora)
        vinieron, no = ([c["paciente_nombre"] for c in citas if dicho.get(c["id"]) is v] for v in (True, False))
        partes = [f"{'vino' if len(g) == 1 else 'vinieron'} {pendientes._juntar(g)}" for g in (vinieron,) if g] \
            + [f"{'no vino' if len(g) == 1 else 'no vinieron'} {pendientes._juntar(g)}" for g in (no,) if g]
        texto = f"Anotado: {' y '.join(partes)}."
        if faltan:
            texto += f" ¿Y {pendientes._juntar([c['paciente_nombre'] for c in citas if c['id'] in faltan])}?"
        whatsapp.enviar_texto(msg.numero, texto)
        return ASISTENCIA

    def _cerrar_encuesta(self, empresa: dict, numero: str, ahora: datetime) -> None:
        """La dueña le escribió a mano: lo que conteste el paciente ya es para ella."""
        if pendientes.config(empresa)["automatico"]:
            s = self._almacen.seguimiento_abierto(empresa["id"], reglas.normalizar_numero(numero), encuesta.ABIERTOS, ahora - encuesta.VIGENCIA)
            if s:
                self._almacen.actualizar_seguimiento(empresa["id"], s["id"], {"paso": "fin"}, ahora)

    @staticmethod
    def _es_solicitud(empresa: dict, msg: MensajeEntrante) -> str | None:
        """El pedido, si la dueña escribe «Solicitud: …» desde su WhatsApp personal (None si es otra cosa)."""
        if not pendientes.config(empresa)["activo"] or msg.tipo != "text" \
                or msg.numero not in (empresa.get("dueno_numero"), pendientes.config(empresa)["numero"]):
            return None
        return solicitudes.leer_mensaje(msg.texto)

    def _recibir_solicitud(self, empresa: dict, msg: MensajeEntrante, pedido: str, ahora: datetime, whatsapp=None, origen: str = "whatsapp") -> str:
        whatsapp = whatsapp or self._whatsapp(empresa)
        if not pedido:
            whatsapp.enviar_texto(msg.numero, "Escríbelo todo en un mensaje que empiece así: «Solicitud: quiero que…».")
            return SOLICITUD
        s = self.crear_solicitud(empresa, empresa.get("dueno_nombre") or "La dueña", pedido, False, origen, ahora)
        whatsapp.enviar_texto(msg.numero, f"✅ Anotado: es tu solicitud n.º {s['id']}. En tu panel, en «Pedir un cambio», ves cuándo está resuelta.")
        return SOLICITUD

    def crear_solicitud(self, empresa: dict, autor: str, texto: str, urgente: bool, origen: str, ahora: datetime) -> dict:
        """Guarda lo que pide el negocio y le avisa a quien administra el bot (notificación y WhatsApp)."""
        s = self._almacen.crear_solicitud(empresa["id"], autor, texto, urgente, origen, ahora)
        self._almacen.registrar_evento(empresa["id"], "solicitud", f"{autor} pidió un cambio (n.º {s['id']}).", ahora)
        titulo, cuerpo = solicitudes.texto_de_aviso(s, empresa)
        self.notificar(None, titulo, cuerpo, solicitudes.ENLACE_ADMIN)
        numero = vigilancia.numero_tecnico()
        if numero and numero != empresa.get("dueno_numero"):
            self._escribir_con_respaldo(empresa, numero, f"📝 {titulo}: {cuerpo}", "tecnico", ["Hugo", f"{titulo}: {cuerpo}"], ahora)
        return s

    def avisar_de_la_solicitud(self, empresa: dict, solicitud: dict, ahora: datetime) -> None:
        """El negocio se entera de cómo va lo que pidió. v3.46: de noche no suena, queda en los avisos de la app."""
        titulo, texto = solicitudes.texto_de_estado(solicitud)
        if pendientes.config(empresa)["por_app"] and not avisos.en_horario_amable(ahora, self._zona):
            self._a_la_bandeja(empresa, titulo, texto, solicitudes.ENLACE_NEGOCIO)
        else:
            self.notificar(empresa, titulo, texto, solicitudes.ENLACE_NEGOCIO)

    def _avisar_al_dueno(self, empresa: dict, whatsapp, clave: str, texto: str, ahora: datetime) -> None:
        dueno = empresa.get("dueno_numero")
        if dueno and self._almacen.es_nuevo(empresa["id"], clave, ahora):
            try:
                whatsapp.enviar_texto(dueno, texto)
            except Exception:
                log.exception("No se pudo avisar al dueño de %s", empresa.get("slug"))

    def _avisar_sin_credito(self, empresa: dict, whatsapp, ahora: datetime) -> None:
        eid, dia = empresa["id"], reglas.dia_local(ahora, self._zona)
        if self._almacen.es_nuevo(eid, f"sin-credito-evento:{dia}", ahora):
            self._almacen.registrar_evento(eid, "error", "Se acabó el crédito de Claude: el bot no responde (no les escribe nada "
                                           "a los clientes). Hay que cargar saldo en platform.claude.com.", ahora)
        g = self.resumen_gasto(empresa, ahora)
        self._avisar_al_dueno(empresa, whatsapp, f"sin-credito:{dia}", AVISO_SIN_CREDITO.format(
            negocio=empresa.get("nombre") or "tu negocio", semana=g["semana"], mes=g["mes"]), ahora)

    def _avisar_poco_credito(self, empresa: dict, whatsapp, ahora: datetime) -> None:
        """v3.8.5: una vez por día, si al ritmo actual el saldo alcanza para menos de 5 días."""
        try:
            g = self.resumen_gasto(empresa, ahora)
        except Exception:
            return
        cr = g["credito"]
        if cr.get("estado") in ("poco", "agotado") and (cr.get("dias") is None or cr["dias"] < 5):
            self._avisar_al_dueno(empresa, whatsapp, f"poco-credito:{reglas.dia_local(ahora, self._zona)}",
                                  AVISO_POCO_CREDITO.format(negocio=empresa.get("nombre") or "tu negocio",
                                                            restante=cr.get("restante", 0), dias=cr.get("dias") or 0,
                                                            mes=g["mes"]), ahora)

    def _mostrar_escribiendo(self, whatsapp, canal: str, msg: MensajeEntrante) -> None:
        """v3.6: el cliente ve «escribiendo…» mientras el bot prepara la respuesta."""
        if canal == "whatsapp" and hasattr(whatsapp, "marcar_escribiendo"):
            try:
                whatsapp.marcar_escribiendo(msg.numero, msg.id)
            except Exception:
                log.warning("No se pudo mostrar «escribiendo…» a %s", ocultar_numero(msg.numero))

    def _oir(self, empresa: dict, msg: MensajeEntrante, ahora: datetime) -> MensajeEntrante:
        """v3.30: el mismo mensaje con lo que dice el audio, o igual que llegó si no se pudo (o el negocio no tiene clave)."""
        texto = self._texto_del_audio(empresa, msg.media_id, msg.numero)
        if not texto:
            return msg
        self._anotar_lo_dicho(empresa, msg.numero, texto, ahora)
        return replace(msg, tipo="text", texto=texto, voz=True)

    def _texto_del_audio(self, empresa: dict, media_id: str, numero: str) -> str:
        transcriptor = self._transcriptor_de(empresa)
        if not transcriptor or not media_id:
            return ""
        try:
            ok, datos = self._whatsapp(empresa).descargar_media(media_id)
            return transcriptor.texto(*datos) if ok else ""
        except Exception:
            log.exception("Falló un audio de %s", ocultar_numero(numero))
            return ""

    def _transcriptor_de(self, empresa: dict):
        return self._transcriptor(empresa) if self._transcriptor else None

    def _anotar_lo_dicho(self, empresa: dict, numero: str, texto: str, ahora: datetime) -> None:
        if not self.es_privado(empresa, numero):  # la tarjeta de Clientes ya contó el mensaje, pero sin lo que decía
            self._anotar_seguro(empresa["id"], numero, ahora, fecha=ahora, de="cliente", sumar=0,
                                lineas_despues=[("cliente", texto[:reglas.LARGO_LINEA])], por_clasificar=True)

    def _ver_videos(self, empresa: dict, whatsapp, numero: str, media_ids: list[str], ahora: datetime) -> list[tuple]:
        """v3.33: las imágenes de los últimos videos de la ráfaga. Lo que dicen queda escrito en la conversación.

        Se llama solo cuando el bot va a contestar: los videos de familia o de un chat en pausa no salen de WhatsApp."""
        todas = []
        if sobran := len(media_ids[:-MAX_VIDEOS]):
            self._almacen.agregar(empresa["id"], numero, "user", f"[Mandó {sobran} video{'s' if sobran > 1 else ''} más; no puedes verlo{'s' if sobran > 1 else ''}]", ahora)
        for media_id in media_ids[-MAX_VIDEOS:]:
            imagenes, dicho = [], ""
            try:
                ok, datos = whatsapp.descargar_media(media_id, maximo=videos.MAXIMO)
                if ok:
                    imagenes, sonido = videos.abrir(datos[0])
                    dicho = self._transcriptor_de(empresa).texto(*sonido) if sonido else ""
            except Exception:
                log.exception("Falló un video de %s", ocultar_numero(numero))
            if dicho:
                self._anotar_lo_dicho(empresa, numero, dicho, ahora)
            self._almacen.agregar(empresa["id"], numero, "user", reglas.nota_de_video(len(imagenes), dicho), ahora)
            todas += imagenes
        return todas

    def _fotos_para_claude(self, empresa: dict, whatsapp, numero: str, media_ids: list[str], ahora: datetime) -> list[tuple]:
        """v3.8: baja las últimas fotos de la ráfaga y las achica, para que Claude las vea.

        Si una no se puede bajar o no es una foto, se salta: Claude igual sabe que mandó una foto."""
        if not hasattr(whatsapp, "descargar_media"):
            return []
        fotos = []
        for media_id in media_ids[-MAX_FOTOS_CLAUDE:]:
            try:
                ok, datos = whatsapp.descargar_media(media_id)
                if not ok:
                    log.warning("No se pudo bajar una foto de %s: %s", ocultar_numero(numero), datos[1])
                    continue
                contenido = datos[0]
                if reglas.tipo_de_archivo(contenido) not in ("image/jpeg", "image/png", "image/webp"):
                    continue
                fotos.append(achicar_foto(contenido))
            except Exception:
                log.exception("Falló una foto de %s", ocultar_numero(numero))
        return fotos

    # ------------------------------------------------------------ herramientas de venta (v3.6)
    def _herramienta_de_venta(self, empresa: dict, numero: str, nombre: str, entrada: dict, whatsapp, ahora: datetime,
                              notas: list) -> dict:
        eid = empresa["id"]
        if nombre == "pedir_cita":
            p = ventas.resumen_pedido(entrada or {})
            faltan = [c for c in ("nombre", "motivo", "preferencia") if not p[c]]
            if faltan:
                return {"ok": False, "motivo": "faltan_datos", "faltan": faltan}
            dia = agenda_negocio.dia_pedido(p, reglas.dia_local(ahora, self._zona))
            if dia and reglas.cerrado_siempre(dia, empresa.get("agenda") or {}):
                return {"ok": False, "motivo": "ese_dia_no_se_atiende", "que_decir": "Ese día no se atiende: pide que elija otro."}
            if dia and (problema := agenda_negocio.fuera_de_sus_dias(empresa, dia, p["sede"])):  # v3.50
                return {"ok": False, "motivo": "ese_consultorio_no_atiende_ese_dia", "que_decir": f"{problema} No se anotó: ofrécele uno de esos días u otro consultorio."}
            tarjeta = self._almacen.anotar_contacto(eid, numero, ahora)
            con = ventas.texto_acompanantes(p)
            texto = " · ".join(x for x in (p["motivo"], p["sede"], p["preferencia"], p["notas"], con) if x)
            cambios = {"pedido": f"{p['nombre']}: {texto}", "pedido_fecha": ahora}
            if not tarjeta.get("nombre"):
                cambios["nombre"] = p["nombre"]
            if not tarjeta.get("interes"):
                cambios["interes"] = p["motivo"][:80]
            self._almacen.actualizar_contacto(eid, tarjeta["id"], cambios)
            self._almacen.registrar_evento(eid, "pedido", f"📅 Pedido de cita de {p['nombre']} (...{numero[-4:]}): {texto}.", ahora)
            try:  # v3.15: también queda en la agenda como «Por confirmar» (si falla, el pedido igual quedó anotado)
                agenda_negocio.cita_de_pedido(self._almacen, empresa, numero, p, ahora, self._zona)
            except Exception:
                log.exception("No se pudo pasar a la agenda el pedido de %s", ocultar_numero(numero))
            ultima = self._ultima_vez(empresa, numero)
            self._avisar_del_paciente(empresa, whatsapp, ventas.AVISO_PEDIDO.format(
                nombre=p["nombre"], telefono=reglas.etiqueta_contacto(numero), motivo=p["motivo"],
                sede=f"Sede: {p['sede']}. " if p["sede"] else "", preferencia=p["preferencia"],
                notas=(f" Nota: {p['notas']}." if p["notas"] else "") + (f" {con[0].upper()}{con[1:]}." if con else "")) + ultima, numero, ahora)
            if pendientes.config(empresa)["activo"]:
                atendidas = self._almacen.citas_por_telefono(eid, ahora).get(numero, {}).get("atendidas", 0)
                self.notificar(empresa, *pendientes.texto_paciente_nuevo(p["nombre"], p["preferencia"], p["sede"], not atendidas), enlace=pendientes.ENLACE_PENDIENTES, numeros=[numero])
            notas.append(f"[Anotaste el pedido de cita: {texto}]")
            quien = empresa.get("dueno_nombre") or "la dueña"
            return {"ok": True, "registrado": True,
                    "que_decir": f"Su pedido quedó registrado; {quien} le confirma el día y la hora por este chat. No confirmes tú la cita."}
        if nombre == "enviar_botones":
            opciones = ventas.botones_validos((entrada or {}).get("opciones"))
            texto = ventas._limpio((entrada or {}).get("texto"), 1000)
            if not texto or not opciones:
                return {"ok": False, "motivo": "faltan_texto_u_opciones"}
            if hasattr(whatsapp, "enviar_botones"):
                envio = whatsapp.enviar_botones(numero, texto, opciones)
            else:
                envio = whatsapp.enviar_texto(numero, texto + "\n" + "\n".join(f"• {o}" for o in opciones))
            if not envio:
                return {"ok": False, "motivo": "meta_no_lo_acepto"}
            notas.append(f"{texto} [Botones: {' / '.join(opciones)}]")
            return {"ok": True, "enviado": True, "nota": "Ya se mandó el mensaje con los botones: no escribas nada más."}
        if nombre == "enviar_imagen_servicios":
            if not (self._url_base and self._firmar):
                return {"ok": False, "motivo": "imagenes_no_disponibles"}
            e = entrada or {}
            items = [i for i in (e.get("items") or []) if isinstance(i, dict)]
            if not items:
                return {"ok": False, "motivo": "sin_servicios"}
            clave = (eid, reglas.dia_local(ahora, self._zona), repr((e.get("titulo"), items, e.get("pie"))))
            aid = self._imagenes.get(clave)
            if aid is None:
                png = ventas.imagen_servicios(empresa.get("nombre", ""), e.get("titulo") or "Servicios", items, e.get("pie") or "")
                aid = self._almacen.guardar_archivo(eid, "imagen_bot", "image/png", png, ahora)
                self._imagenes[clave] = aid
            enlace = f"{self._url_base}/img/{empresa['slug']}/{aid}?f={self._firmar(f'{eid}:{aid}')}"
            envio = whatsapp.enviar_imagen(numero, enlace, "")
            if not envio:
                return {"ok": False, "motivo": "meta_no_lo_acepto"}
            notas.append(ventas.descripcion_imagen(e.get("titulo") or "Servicios", items))
            return {"ok": True, "enviada": True}
        if nombre == "enviar_ubicacion":
            if not self._mandar_ubicacion(empresa, numero, avisos.sede_de(empresa, ventas._limpio((entrada or {}).get("sede"), 60)), whatsapp, notas):
                return {"ok": False, "motivo": "no_se_pudo", "que_decir": "Escribe tú la dirección y el enlace de Maps del manual."}
            return {"ok": True, "enviada": True, "nota": "Ya se mandó: no repitas la dirección."}
        if nombre == "enviar_qr_pago":
            qr = reservas.cobro(empresa).get("qr_id")
            if not (qr and self._url_base):
                return {"ok": False, "motivo": "sin_qr"}
            envio = whatsapp.enviar_imagen(numero, f"{self._url_base}/pago/{empresa['slug']}/qr?v={qr}", "QR para pagar")
            if not envio:
                return {"ok": False, "motivo": "meta_no_lo_acepto"}
            notas.append("[Mandaste el QR de pago]")
            return {"ok": True, "enviado": True, "que_decir": "Ya se mandó el QR: dile en una frase que, cuando pague, mande la foto del comprobante por este chat."}
        return {"ok": False, "motivo": "herramienta_desconocida"}

    # ------------------------------------------------ v3.47: agendar por el chat
    def _vigilar_reserva(self, eid: int, numero: str, con_enlace: bool, sigue_aqui: bool, ahora: datetime) -> None:
        """Se le mandó la página para reservar: si en unos minutos no aparece en la agenda, se le pregunta. `sigue_aqui`: ya se
        está agendando por el chat (o lo atiende una persona), así que no hace falta."""
        if not con_enlace and numero not in (self._almacen.empresa(eid).get("sin_reservar") or {}):
            return
        with self._lock_de(eid, "sin_reservar"):
            esperan = dict(self._almacen.empresa(eid).get("sin_reservar") or {})
            if con_enlace or not sigue_aqui:
                esperan[numero] = ahora.isoformat()
            else:
                esperan.pop(numero, None)
            self._almacen.actualizar_empresa(eid, {"sin_reservar": esperan}, ahora)
        if numero in esperan and self._programar:
            self._programar(reserva_chat.ESPERA, eid, numero, "preguntar_por_la_reserva")

    def preguntar_por_la_reserva(self, eid: int, numero: str, ahora: datetime) -> bool:
        """Pasaron los minutos y no reservó en la página: el bot le ofrece hacerlo por el chat, una sola vez. True si se le escribió."""
        with self._lock_de(eid, numero):
            empresa = self._almacen.empresa(eid)
            desde = (empresa.get("sin_reservar") or {}).get(numero)
            toca = reserva_chat.toca_preguntar(desde, ahora) if desde else None
            if toca is None:
                return False  # ya se resolvió, o siguió la charla y hay otra espera en camino
            with self._lock_de(eid, "sin_reservar"):
                esperan = dict(self._almacen.empresa(eid).get("sin_reservar") or {})
                esperan.pop(numero, None)
                self._almacen.actualizar_empresa(eid, {"sin_reservar": esperan}, ahora)
            if not toca or empresa.get("estado") not in ("activa", "revision") or not reserva_chat.activa(empresa) \
                    or reglas.esta_pausado(self._almacen.pausado_hasta(eid, numero), ahora) or not self._lo_atiende_el_bot(empresa, numero) \
                    or empresa.get("descansar") and descanso.descansa(empresa) or reserva_web.cita_en_curso(self._almacen, eid, numero, ahora):
                return False
            texto = reserva_chat.pregunta(empresa, self._almacen.contacto_por_numero(eid, numero))
            envio = self._whatsapp_de(empresa, numero, ahora).enviar_texto(numero, texto)
            if not envio:
                self._almacen.registrar_evento(eid, "error", f"No se le pudo preguntar por su reserva a ...{numero[-4:]} (código {envio.codigo}).", ahora)
                return False
            self._almacen.agregar(eid, numero, "assistant", texto, ahora)
            self._almacen.marcar_actividad(eid, "respuesta", ahora)
            self._anotar_seguro(eid, numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
            log.info("[%s] no reservó en la página: se le ofrece por el chat a %s", empresa.get("slug"), ocultar_numero(numero))
            return True

    def _agendar_por_chat(self, empresa: dict, numero: str, nombre: str, entrada: dict, ahora: datetime, whatsapp, agendada: list) -> dict:
        eid = empresa["id"]
        if nombre == reserva_chat.VER:
            return reserva_chat.horas(horas_libres(self._almacen, empresa, ahora, self._zona), empresa, entrada)
        pedido, falta = reserva_chat.leer(empresa, entrada)
        if falta:
            return reserva_chat.resultado({"ok": False, "motivo": falta})
        if agendada:
            return {"ok": False, "motivo": "ya_se_anoto", "que_hacer": "Ya la anotaste en este mensaje: no la repitas."}
        r = self._reservar_en_la_web(empresa, numero, pedido, ahora, whatsapp, acepto=True, por_chat=True)
        if r["ok"] and r["whatsapp"]:
            sede = avisos.sede_de(empresa, r["cita"]["sede"])
            agendada.append(sede["mapa"] if sede and sede["mapa"] else r["cita"]["sede"])  # el resumen ya llevó el mapa
        return reserva_chat.resultado(r)

    # ------------------------------------------------ v3.39: reservar en la página web
    def reservar_en_la_web(self, empresa: dict, numero: str, datos: dict, ahora: datetime) -> dict:
        """Lo que mandó el cuestionario de la página. Devuelve lo que la página muestra."""
        pedido, falta = reserva_web.leer(datos)
        if falta:
            return {"ok": False, "motivo": falta}
        if self.es_privado(empresa, numero):
            return {"ok": False, "motivo": "no_disponible"}
        return self._reservar_en_la_web(empresa, numero, pedido, ahora, self._whatsapp_de(empresa, numero, ahora), acepto=True)

    def _reservar_en_la_web(self, empresa: dict, numero: str, pedido: dict, ahora: datetime, whatsapp, acepto: bool = False, por_chat: bool = False) -> dict:
        eid = empresa["id"]
        r = reserva_web.guardar(self._almacen, empresa, numero, pedido, ahora, self._zona)
        if not r["ok"]:
            return r
        cita, c = r["cita"], reserva_web.para_mostrar(r["cita"], self._zona)
        reserva_web.anotar_correo(self._almacen, eid, numero, pedido["correo"])
        confirmada = cita["estado"] != agenda_negocio.POR_CONFIRMAR
        tarjeta = self._almacen.contacto_por_numero(eid, numero)
        if confirmada and tarjeta and tarjeta.get("pedido"):
            self._almacen.actualizar_contacto(eid, tarjeta["id"], {"pedido": ""})  # lo que pidió por el chat ya quedó resuelto
        cuando, donde = f"{c['dia']} a las {c['hora']}", "por el chat" if por_chat else "desde la página web"
        self._almacen.registrar_evento(eid, "reserva", f"{'Reserva' if r['nueva'] else 'Cambio de cita'} {donde}: {cita['paciente_nombre']}, {cuando} en {c['sede']}"
                                       f"{'' if confirmada else ' (por confirmar)'}.{(' Aceptó las condiciones.' if por_chat else ' Aceptó los términos.') if acepto else ''}", ahora)
        llego = False
        try:
            llego = self._escribir_la_reserva(empresa, numero, r, ahora, whatsapp, reserva_chat.NOTA if por_chat else reserva_web.NOTA)
        except Exception:
            log.exception("[%s] No se pudo escribir la reserva a %s", empresa.get("slug"), ocultar_numero(numero))
        try:
            self._avisar_del_paciente(empresa, whatsapp, f"📅 {'Reserva' if r['nueva'] else 'Cambio de cita'} {donde}: {cita['paciente_nombre']} "
                                      f"({reglas.etiqueta_contacto(numero)}), {cuando} en {c['sede']}. Motivo: {cita['servicio']}. "
                                      + ("Ya está en la agenda." if confirmada else "Falta que la confirmes."), numero, ahora)
            if pendientes.config(empresa)["activo"]:
                self.notificar(empresa, f"{'Reserva' if r['nueva'] else 'Cambio de cita'}: {cita['paciente_nombre']}",
                               f"{cuando} en {c['sede']}. {'Ya está en la agenda.' if confirmada else 'Falta que la confirmes.'}", citas=[cita["id"]])
        except Exception:
            log.exception("[%s] No se pudo avisar de una reserva de la web", empresa.get("slug"))
        return {"ok": True, "cita": c, "confirmada": confirmada, "whatsapp": llego}

    def _escribir_la_reserva(self, empresa: dict, numero: str, r: dict, ahora: datetime, whatsapp, nota: str = reserva_web.NOTA) -> bool:
        """El resumen con el botón del mapa y, si le toca pagar, el QR. True si WhatsApp lo aceptó."""
        eid, cita = empresa["id"], r["cita"]
        qr = reservas.cobro(empresa)["qr_id"] if self._url_base else None
        texto = reserva_web.texto(empresa, r, ahora, self._zona, bool(qr))
        sede = avisos.sede_de(empresa, cita["sede"])
        mapa = sede["mapa"] if sede and sede["mapa"].startswith("https://") else ""
        if sede and sede["aviso"]:
            texto = f"{texto}\n\n{sede['aviso']}"  # v3.49
        envio = whatsapp.enviar_enlace(numero, texto, "Abrir en Maps", mapa) if mapa and hasattr(whatsapp, "enviar_enlace") else None
        a_la_vista = f"{texto}\n\n📍 {mapa}" if mapa else texto
        envio = envio or whatsapp.enviar_texto(numero, a_la_vista)
        if not envio:
            self._almacen.registrar_evento(eid, "error", f"No se le pudo escribir por WhatsApp a {cita['paciente_nombre']} por su reserva (código {envio.codigo}).", ahora)
            return False
        estado = avisos.estado_avisos(cita)
        estado["enviados"]["confirmacion"] = ahora.isoformat()  # ya lo sabe: no va otra confirmación
        self._almacen.actualizar_cita(eid, cita["id"], {"avisos": estado}, ahora)
        notas = [nota, a_la_vista]
        if qr and r["paga"]:
            foto = whatsapp.enviar_imagen(numero, f"{self._url_base}/pago/{empresa['slug']}/qr?v={qr}", "QR para pagar")
            if foto:
                notas.append("[Mandaste el QR de pago]")
                self._almacen.actualizar_cita(eid, cita["id"], {"avisos": {**estado, "pago": "esperando"}}, ahora)
            else:
                self._almacen.registrar_evento(eid, "error", f"No se pudo mandar el QR a {cita['paciente_nombre']} (código {foto.codigo}).", ahora)
        self._almacen.agregar(eid, numero, "assistant", " ".join(notas), ahora)
        self._almacen.marcar_actividad(eid, "respuesta", ahora)
        self._anotar_seguro(eid, numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
        return True

    @staticmethod
    def _sedes_nombradas(empresa: dict, texto: str) -> list[dict]:
        plano = f" {reglas._plano(texto)} "
        return [s for s in avisos.leer_sedes(empresa.get("sedes_info", ""))
                if any(f" {reglas._plano(n)} " in plano for n in (s["nombre"], *s["alias"], s["direccion"]) if reglas._plano(n))]

    def _le_falta_el_mapa(self, empresa: dict, texto: str, pide: bool) -> bool:
        """v3.36: nombra un consultorio sin su enlace de Maps, o le preguntaron dónde es y no lleva ninguno."""
        nombradas = [s["mapa"] for s in self._sedes_nombradas(empresa, texto) if s["mapa"].startswith("https://")]
        return any(m not in texto for m in nombradas) or pide and not any(s["mapa"] in texto for s in avisos.con_mapa(empresa))

    def _sede_nombrada(self, empresa: dict, texto: str) -> dict | None:
        """El único consultorio que se nombra en ese texto (None si no se nombra ninguno o más de uno)."""
        nombradas = self._sedes_nombradas(empresa, texto)
        return nombradas[0] if len(nombradas) == 1 else None

    def _mandar_ubicacion(self, empresa: dict, numero: str, sede: dict | None, whatsapp, notas: list) -> bool:
        """El consultorio con su botón «Abrir en Maps», o todos en un solo mensaje con sus enlaces.
        Si eligió uno que no tiene enlace, va su dirección: nunca la de otro."""
        sedes = [sede] if sede else avisos.con_mapa(empresa)
        if not sedes or not (sedes[0]["mapa"].startswith("https://") or sedes[0]["direccion"]):
            return False
        texto = "\n\n".join(avisos.texto_ubicacion(s) for s in sedes)
        if empresa.get("mapa_siempre") and len(sedes) <= SEDES_CON_BOTON and all(s["mapa"].startswith("https://") for s in sedes):
            # v3.36: cada consultorio en su mensaje, con el enlace dentro del botón y no a la vista
            for s in sedes:
                a_la_vista = avisos.texto_ubicacion(s)
                con_boton = hasattr(whatsapp, "enviar_enlace") and whatsapp.enviar_enlace(
                    numero, avisos.texto_ubicacion({**s, "mapa": ""}), "Abrir en Maps", s["mapa"])
                if not (con_boton or whatsapp.enviar_texto(numero, a_la_vista)):
                    return False
                notas.append(f"[Mandaste la ubicación] {a_la_vista}")
            return True
        envio = whatsapp.enviar_enlace(numero, texto, "Abrir en Maps", sedes[0]["mapa"]) \
            if len(sedes) == 1 and sedes[0]["mapa"].startswith("https://") and hasattr(whatsapp, "enviar_enlace") else None
        if not (envio or whatsapp.enviar_texto(numero, texto)):
            return False
        notas.append(f"[Mandaste la ubicación] {texto}")
        return True

    def _anotar_candidato(self, empresa: dict, destino: str, ahora: datetime, aviso: bool = True) -> None:
        """En prueba, una cuenta de Messenger o Instagram que no está marcada como de prueba.

        Se anota una sola vez (las últimas 5) para que el panel ofrezca el botón «Usar para probar».
        """
        if not self._almacen.es_nuevo(empresa["id"], f"candidato:{destino}", ahora):
            return
        c = canales.config_de(empresa)
        candidatos = [x for x in c["candidatos"] if x.get("id") != destino]
        candidatos.insert(0, {"id": destino, "fecha": ahora.isoformat()})
        c["candidatos"] = candidatos[:5]
        self._almacen.actualizar_empresa(empresa["id"], {"canales": c}, ahora)
        if not aviso:
            return
        canal = reglas.NOMBRES_CANAL[reglas.canal_de(destino)]
        self._almacen.registrar_evento(empresa["id"], "prueba", f"Mensaje de {canal} de ...{destino[-4:]} sin respuesta: el bot está en prueba. "
                                       "Si es tu cuenta, márcala en Canales para probar.", ahora)

    def _recibir_comprobante(self, empresa: dict, msg: MensajeEntrante, whatsapp, ahora: datetime):
        """Una foto o PDF de alguien con una reserva por pagar: se guarda y pasa a 'por revisar'."""
        eid = empresa["id"]
        cita = reservas.reserva_activa(self._almacen, eid, msg.numero, ahora)
        web = None
        if not cita or cita["estado"] not in ("pendiente_pago", "por_revisar"):
            web = cita = reserva_web.por_pagar(self._almacen, eid, msg.numero, ahora) if reserva_web.parece_comprobante(msg.tipo, msg.texto) else None
        if not cita:
            return None  # no hay nada que pagar: se responde como siempre
        ok, datos = whatsapp.descargar_media(msg.media_id)
        if not ok:
            self._almacen.registrar_evento(eid, "error", f"No se pudo bajar un comprobante de ...{msg.numero[-4:]}: {datos[1]}", ahora)
            whatsapp.enviar_texto(msg.numero, RESPUESTA_COMPROBANTE_ERROR[reglas.trato(empresa)])
            return COMPROBANTE_FALLIDO
        contenido, _ = datos
        tipo = reglas.tipo_de_archivo(contenido)  # el tipo real, no el que declara el archivo
        if not tipo:
            self._almacen.registrar_evento(eid, "error", f"Se rechazó un archivo de ...{msg.numero[-4:]}: no es una foto ni un PDF.", ahora)
            whatsapp.enviar_texto(msg.numero, RESPUESTA_COMPROBANTE_TIPO[reglas.trato(empresa)])
            return COMPROBANTE_FALLIDO
        archivo_id = self._almacen.guardar_archivo(eid, "comprobante", tipo, contenido, ahora)
        # v3.39: la reserva de la página sigue confirmada (o por confirmar) mientras se revisa el pago
        cambio = {"avisos": {**avisos.estado_avisos(cita), "pago": "revisar"}} if web else {"estado": "por_revisar"}
        cita = self._almacen.actualizar_cita(eid, cita["id"], {**cambio, "comprobante_id": archivo_id}, ahora)
        r = reservas.resumen(cita, self._zona)
        primer_nombre = (cita["paciente_nombre"] or "").split(" ")[0] or "gracias"
        respuesta = RESPUESTA_COMPROBANTE_AGENDADA if web and cita["estado"] == "confirmada" else RESPUESTA_COMPROBANTE
        texto = respuesta[reglas.trato(empresa)].format(nombre=primer_nombre, dia=r["dia"], hora=r["hora"], sede=r["sede"])
        self._almacen.agregar(eid, msg.numero, "user", "[Mandó la foto del comprobante de pago]", ahora)
        if whatsapp.enviar_texto(msg.numero, texto):
            self._almacen.agregar(eid, msg.numero, "assistant", texto, ahora)
        self._almacen.registrar_evento(eid, "comprobante", f"Comprobante de {cita['paciente_nombre']} por revisar ({r['dia']} {r['hora']}).", ahora)
        if pendientes.config(empresa)["activo"]:
            self.notificar(empresa, f"Comprobante de {cita['paciente_nombre']}", f"Revisa el pago de la cita del {r['dia']} a las {r['hora']}.",
                           pendientes.ENLACE_PENDIENTES, citas=[cita["id"]])
        aviso = reglas.normalizar_numero(reservas.cobro(empresa)["aviso_numero"])
        if aviso and aviso != msg.numero:
            envio = whatsapp.enviar_texto(aviso, AVISO_COMPROBANTE.format(
                nombre=cita["paciente_nombre"], telefono=f"+{msg.numero}", monto=cita.get("adelanto_pedido") or 0,
                dia=r["dia"], hora=r["hora"], sede=r["sede"], enlace=f"{self._url_base}/negocio/citas/{cita['id']}"))
            if not envio:
                self._almacen.registrar_evento(eid, "error", f"No se pudo avisar a la asistente del comprobante (código {envio.codigo}).", ahora)
        return COMPROBANTE

    def avisar(self, empresa: dict, numero: str, texto: str, ahora: datetime):
        """Mensaje del negocio a un paciente (confirmación o rechazo de un pago). Devuelve el Envio."""
        envio = self._whatsapp(empresa).enviar_texto(numero, texto)
        if envio:
            self._almacen.agregar(empresa["id"], numero, "assistant", texto, ahora)
        return envio

    def vencer_reservas(self, empresa: dict, ahora: datetime) -> int:
        """Libera las reservas sin comprobante a tiempo y le avisa a cada paciente."""
        liberadas = reservas.vencer(self._almacen, empresa, ahora)
        if liberadas:
            whatsapp = self._whatsapp(empresa)
            for c in liberadas:
                r = reservas.resumen(c, self._zona)
                whatsapp.enviar_texto(c["paciente_telefono"], AVISO_VENCIDA[reglas.trato(empresa)].format(dia=r["dia"], hora=r["hora"], sede=r["sede"]))
        return len(liberadas)

    # ------------------------------------------------------------------ avisos de cita (v3.16)
    def whatsapp_de(self, empresa: dict):
        return self._whatsapp(empresa)

    @property
    def zona_horaria(self) -> str:
        return self._zona

    def enviar_avisos(self, empresa: dict, ahora: datetime) -> list[tuple[int, str, str]]:
        """Manda los avisos que tocan (confirmación, recordatorios, seguimiento). Devuelve (cita, tipo, resultado)."""
        cfg = avisos.config(empresa)
        if not cfg["activo"]:
            return []
        eid, hechos = empresa["id"], []
        whatsapp = None
        if cfg["plantillas"]:
            whatsapp = self._whatsapp(empresa)
            empresa = self._refrescar_plantillas(empresa, whatsapp, ahora)
        for cita in self._almacen.citas(eid, ahora - timedelta(days=agenda_negocio.DIAS_ENCUESTA + 1), ahora + timedelta(days=15)):
            if cita["inicio"] < ahora - timedelta(days=3) and cita["estado"] != "atendida":
                continue  # v3.41: de las más viejas solo interesa «Ya vino»
            tipos = avisos.que_toca(cita, cfg, ahora, self._zona)
            if not tipos:
                continue
            whatsapp = whatsapp or self._whatsapp(empresa)
            for tipo in tipos:
                hechos.append((cita["id"], tipo, self._avisar(empresa, cfg, cita, tipo, whatsapp, ahora)))
                cita = self._almacen.cita(eid, cita["id"]) or cita
        return hechos

    def _refrescar_plantillas(self, empresa: dict, whatsapp, ahora: datetime) -> dict:
        """Cada 30 minutos pregunta a Meta qué plantillas están aprobadas (solo se usan esas)."""
        guardado = empresa.get("avisos_plantillas") or {}
        try:
            revisado = datetime.fromisoformat(guardado.get("revisado", ""))
        except ValueError:
            revisado = None
        if revisado and ahora - revisado < timedelta(minutes=30):
            return empresa
        waba = coexistencia.config_de(empresa)["waba_id"] or empresa.get("waba_id", "")
        estados = whatsapp.plantillas(waba) if waba and hasattr(whatsapp, "plantillas") else None
        if estados is None:
            return empresa
        propios = avisos.estados_propios(estados)
        return self._almacen.actualizar_empresa(empresa["id"], {"avisos_plantillas": {"estados": propios,
                                                                                    "revisado": ahora.isoformat()}}, ahora)

    def _avisar(self, empresa: dict, cfg: dict, cita: dict, tipo: str, whatsapp, ahora: datetime) -> str:
        eid, numero = empresa["id"], cita.get("paciente_telefono", "")
        estado = avisos.estado_avisos(cita)

        def anotar(resultado: str) -> str:
            estado["enviados"][tipo] = resultado
            self._almacen.actualizar_cita(eid, cita["id"], {"avisos": estado}, ahora)
            return resultado

        paciente = self._almacen.paciente(eid, cita["paciente_id"]) or {}
        if agenda_negocio._es_numero_de_prueba(numero) or numero == empresa.get("dueno_numero") or self.es_privado(empresa, numero):
            return anotar("omitido: número que no recibe avisos")
        if paciente.get("sin_recordatorios"):
            return anotar("omitido: pidió no recibir recordatorios")
        params = [avisos.limpiar_parametro(p) for p in avisos.parametros(tipo, cita, empresa, self._zona, ahora)]
        texto = avisos.texto(tipo, params, cfg)
        botones = avisos.PLANTILLAS[tipo]["botones"]
        ultimo = self._almacen.ultimo_del_cliente(eid, numero)
        if ultimo and ahora - ultimo < avisos.VENTANA:
            if tipo in ("confirmacion", "dia") and not estado.get("consejo") and (consejo := consejos.para_la_cita(empresa, cita["servicio"])):
                texto += f"\n\nAntes de venir: {consejo}"
            if tipo == "confirmacion" and (enlace := enlace_personal(self._firmar, empresa, cita["paciente_id"])):
                texto += f"\n\nTu enlace para ver tu cita o reservar otra: {enlace}"
            envio = whatsapp.enviar_botones(numero, texto, botones) if botones else whatsapp.enviar_texto(numero, texto)
            como = "mensaje"
        elif cfg["plantillas"] and (aprobada := avisos.plantilla_aprobada(
                tipo, (empresa.get("avisos_plantillas") or {}).get("estados") or {})):
            envio = whatsapp.enviar_plantilla(numero, aprobada, "es", params)
            como = "plantilla"
        elif cfg["plantillas"]:
            self._almacen.registrar_evento(eid, "aviso", f"Aviso «{tipo}» de la cita #{cita['id']} sin mandar: la plantilla "
                                                         f"{avisos.PLANTILLAS[tipo]['nombre']} todavía no está aprobada por Meta.", ahora)
            return anotar("omitido: plantilla sin aprobar")
        else:
            self._almacen.registrar_evento(eid, "aviso", f"Aviso «{tipo}» de la cita #{cita['id']} sin mandar: el paciente "
                                                         "no escribió en 24 horas y las plantillas están apagadas.", ahora)
            return anotar("omitido: fuera de las 24 horas, sin plantillas")
        if not envio:
            self._almacen.registrar_evento(eid, "error", f"No se pudo mandar el aviso «{tipo}» de la cita #{cita['id']} "
                                                         f"(código {envio.codigo}): {envio.detalle or 'sin detalle'}.", ahora)
            return anotar(f"error: {envio.codigo}")
        if "\n\nAntes de venir: " in texto:
            estado["consejo"] = True
        self._almacen.agregar(eid, numero, "assistant", texto, ahora)  # así Claude sabe qué se le dijo
        self._almacen.registrar_evento(eid, "aviso", f"📅 Aviso «{tipo}» ({como}) a ...{numero[-4:]} por la cita #{cita['id']}.", ahora)
        if tipo == "despues" and pendientes.config(empresa)["automatico"]:
            # una encuesta sin terminar de otra cita ya no vale: si no, un «sí» cualquiera la contestaría después
            while vieja := self._almacen.seguimiento_abierto(eid, numero, encuesta.ABIERTOS, ahora - encuesta.VIGENCIA):
                self._almacen.actualizar_seguimiento(eid, vieja["id"], {"paso": "fin"}, ahora)
            s = self._almacen.crear_seguimiento(eid, cita["paciente_id"], cita["id"], "asistio", ahora)
            if cita["estado"] == "atendida":  # v3.41: la dueña ya dijo que vino; no se pierde lo que haya anotado
                self._almacen.actualizar_seguimiento(eid, s["id"], {"paso": "asistio", "asistio": True}, ahora)
            elif s["creada"] != ahora:  # la cita se movió después de una encuesta anterior: se pregunta de nuevo
                self._almacen.actualizar_seguimiento(eid, s["id"], encuesta.NUEVA, ahora)
        return anotar(ahora.isoformat())

    def _respuesta_a_aviso(self, empresa: dict, msg: MensajeEntrante, whatsapp, ahora: datetime) -> str | None:
        """El paciente responde a un aviso de cita de los últimos 3 días: se contesta sin Claude y queda anotado."""
        eid = empresa["id"]
        telefono = reglas.normalizar_numero(msg.numero)
        paciente = self._almacen.paciente_por_telefono(eid, telefono)
        if not paciente:
            return None
        recientes = []
        for cita in self._almacen.citas_de_paciente(eid, paciente["id"]):
            estado = avisos.estado_avisos(cita)
            for tipo, marca in estado["enviados"].items():
                try:
                    cuando = datetime.fromisoformat(marca)
                except ValueError:
                    continue
                if ahora - cuando <= timedelta(days=3) and tipo in avisos.ESPERA:
                    recientes.append((cuando, tipo, cita, estado))
        esperando = set().union(*(avisos.ESPERA[t] for _, t, _, _ in recientes)) if recientes else set()
        clave = avisos.leer_respuesta(msg.texto, esperando)
        if not clave:
            return None
        nombre = avisos.primer_nombre(paciente["nombre"])
        if clave == "baja":
            self._almacen.actualizar_paciente(eid, paciente["id"], {"sin_recordatorios": True})
            self._almacen.registrar_evento(eid, "aviso", f"...{msg.numero[-4:]} pidió no recibir más recordatorios.", ahora)
        elif recientes:
            _, tipo, cita, estado = max(recientes, key=lambda r: r[0])
            estado["respuesta"] = clave
            self._almacen.actualizar_cita(eid, cita["id"], {"avisos": estado}, ahora)
            if clave in ("reprogramar", "ayuda", "no_asistio"):
                r = reservas.resumen(cita, self._zona)
                que = {"reprogramar": "pidió reprogramar", "ayuda": "pidió ayuda", "no_asistio": "dijo que no pudo asistir"}[clave]
                aviso = f"📅 {paciente['nombre']} (...{msg.numero[-4:]}) {que} su cita del {r['dia']} a las {r['hora']}."
                self._almacen.registrar_evento(eid, "pedido", aviso, ahora)
                self._avisar_del_paciente(empresa, whatsapp, aviso, msg.numero, ahora, (f"{paciente['nombre']} {que} su cita", f"Era el {r['dia']} a las {r['hora']}."))
            if clave in ("reprogramar", "ayuda"):
                self._marcar_llamada(empresa, msg.numero, "Quiere cambiar su cita" if clave == "reprogramar" else "Pidió ayuda con su cita", ahora)
            if clave == "ayuda":
                self._pausar(eid, msg.numero, reglas.fin_de_pausa(ahora, float(empresa.get("pausa_horas") or 12)))
        texto = avisos.RESPUESTAS[clave].format(nombre=nombre)
        if whatsapp.enviar_texto(msg.numero, texto):
            self._almacen.agregar(eid, msg.numero, "assistant", texto, ahora)
            self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
        return DERIVADO if clave == "ayuda" else RAPIDA

    # ------------------------------------------------------------------ coexistencia (v3.4)
    def registrar_eco(self, empresa: dict, eco: EcoDelNegocio, ahora: datetime) -> str:
        """La dueña respondió a mano desde la app WhatsApp Business del celular (D-41).

        Su mensaje queda en el historial (así Claude sabe qué se dijo) y el bot se calla en ese
        chat durante `pausa_horas`, igual que al derivar. Si sigue respondiendo, la pausa se alarga.
        """
        eid = empresa["id"]
        if not self._almacen.es_nuevo(eid, f"eco:{eco.id}", ahora):
            return DUPLICADO
        if preguntas.es_para_si_misma(empresa, eco.cliente):
            return self._pregunta_a_si_misma(empresa, eco, ahora)
        if self.es_privado(empresa, eco.cliente):
            return IGNORADO  # v3.7: los chats de familia y amigos no se guardan ni se aprenden
        if empresa.get("automaticas") and self._es_automatica(eid, eco, ahora):
            return self._anotar_automatica(eid, eco, ahora)
        with self._guardia:
            self._a_mano[(eid, eco.cliente)] = eco.enviado or int(ahora.timestamp())
            while len(self._a_mano) > 500:
                del self._a_mano[next(iter(self._a_mano))]
        quien = empresa.get("dueno_nombre") or "El negocio"
        with self._lock_de(eid, eco.cliente):
            self.olvidar_pendiente(eid, eco.cliente, ahora)
            if self._mando_el_listo(eid, eco, ahora):
                self._almacen.marcar_actividad(eid, "eco", ahora)
                return ECO
            self._marcar_en_la_tanda(eid, eco.cliente, ahora, "salto:escrito")  # le escribió otra cosa: el preparado ya no hace falta
            self._seguir_encargo(empresa, eco.cliente, ahora, atiende=False)
            self._anotar_aprendizaje(empresa, eco, ahora)
            self._cerrar_encuesta(empresa, eco.cliente, ahora)
            if empresa.get("descansar"):
                self.olvidar_espera(eid, eco.cliente, ahora)
            ya_pausado = reglas.esta_pausado(self._almacen.pausado_hasta(eid, eco.cliente), ahora)
            texto = eco.texto or f"[{quien} mandó {'una foto' if eco.tipo == 'image' else 'un mensaje'} desde el WhatsApp Business]"
            self._almacen.agregar(eid, eco.cliente, "assistant", texto, ahora)
            self._anotar_seguro(eid, eco.cliente, ahora, fecha=ahora, de="negocio",
                                lineas_despues=[("negocio", eco.texto[:reglas.LARGO_LINEA])] if eco.texto else None)
            horas = float(empresa.get("pausa_horas") or 12)
            self._pausar(eid, eco.cliente, reglas.fin_de_pausa(ahora, horas))
            self._anotar_pausa_a_mano(empresa, eco.cliente, reglas.fin_de_pausa(ahora, horas), ahora)
        self._almacen.marcar_actividad(eid, "eco", ahora)
        if not ya_pausado:
            self._almacen.registrar_evento(eid, "manual", f"{quien} respondió a mano a ...{eco.cliente[-4:]} desde el celular: "
                                           f"el bot no le responde por {horas:g} h.", ahora)
        return ECO

    # ------------------------------------------------------------ que nadie quede callado (v3.36)
    # Orden de los candados: primero el del chat y después el de «retomar»; nunca al revés.
    def _anotar_llegada(self, eid: int, msg: MensajeEntrante, ahora: datetime) -> None:
        with self._guardia:
            clave = (eid, msg.numero)
            self._llegadas[clave] = [*self._llegadas.pop(clave, []), msg.enviado or int(ahora.timestamp())][-retomar.LLEGADAS:]
            while len(self._llegadas) > 500:
                del self._llegadas[next(iter(self._llegadas))]

    def _es_automatica(self, eid: int, eco: EcoDelNegocio, ahora: datetime) -> bool:
        """Si salió al instante de un mensaje de esa persona, no la escribió nadie a mano."""
        salio = eco.enviado or int(ahora.timestamp())

        def hace(segundos):
            with self._guardia:
                return any(0 <= salio - llego <= segundos for llego in self._llegadas.get((eid, eco.cliente), []))
        if hace(retomar.AL_INSTANTE):
            return True
        if hace(retomar.CHARLANDO) or ahora.timestamp() - salio > retomar.RECIENTE:
            return False
        self._dormir(retomar.ESPERA_ECO)
        return hace(retomar.AL_INSTANTE)

    def _anotar_automatica(self, eid: int, eco: EcoDelNegocio, ahora: datetime) -> str:
        """Queda en la charla para que Claude sepa qué se dijo, pero el bot sigue atendiendo y no aprende de ella."""
        if eco.texto:
            with self._lock_de(eid, eco.cliente):
                self._almacen.agregar(eid, eco.cliente, "assistant", retomar.PREFIJO + eco.texto, ahora)
                self._anotar_seguro(eid, eco.cliente, ahora, lineas_despues=[("negocio", f"[Automático] {eco.texto}"[:reglas.LARGO_LINEA])])
        if self._almacen.es_nuevo(eid, f"automatica:{reglas.dia_local(ahora, self._zona)}", ahora):
            self._almacen.registrar_evento(eid, "aviso", f"A ...{eco.cliente[-4:]} le contestó una respuesta automática que no es del bot (la del anuncio "
                                           "de Facebook o la de la app WhatsApp Business). El bot sigue atendiendo.", ahora)
        return AUTOMATICA

    def _anotar_pausa_a_mano(self, empresa: dict, numero: str, hasta: datetime, ahora: datetime) -> None:
        """Recuerda que se calló porque contestaron a mano, y no porque la persona pidió hablar con alguien."""
        eid = empresa["id"]
        if not retomar.minutos(empresa) or self._almacen.pausado_hasta(eid, numero) != hasta:
            return
        with self._lock_de(eid, "retomar"):
            r = retomar.estado(self._almacen.empresa(eid))
            r["pausas"] = {n: h for n, h in {**r["pausas"], numero: hasta.isoformat()}.items() if datetime.fromisoformat(h) > ahora}
            self._almacen.actualizar_empresa(eid, {"retomar": r}, ahora)

    def _callado_a_mano(self, r: dict, eid: int, numero: str) -> bool:
        marca, hasta = r["pausas"].get(numero), self._almacen.pausado_hasta(eid, numero)
        return bool(marca and hasta) and datetime.fromisoformat(marca) == hasta

    @staticmethod
    def _es_del_equipo(empresa: dict, numero: str) -> bool:
        return numero in {empresa.get("dueno_numero"), pendientes.numero_de_la_duena(empresa), *(c["numero"] for c in avisos.copias(empresa))}

    def _puede_seguir(self, empresa: dict, r: dict, numero: str) -> bool:
        """Si el bot puede retomar un chat callado: contestaron a mano o, con «retomar_siempre» (v3.40), también si se lo pasó a la dueña o
        es paciente antiguo. Si la dueña pidió que se calle con esa persona (v3.51), nunca."""
        if numero in (empresa.get("callados") or []):
            return False
        return self._callado_a_mano(r, empresa["id"], numero) or bool(empresa.get("retomar_siempre")) and not self._es_del_equipo(empresa, numero)

    def _esperar_a_la_duena(self, empresa: dict, msg: MensajeEntrante, rafaga: dict | None, ahora: datetime) -> bool:
        """El bot acaba de decirle que le va a escribir una persona: si nadie lo hace, sigue él. Una vez; después, solo si vuelve a escribir."""
        if not empresa.get("retomar_siempre") or not self._puede_descansar or rafaga is None or rafaga.get("retomado"):
            return False
        return self._dejar_pendiente(empresa, msg, ahora, rafaga) == PENDIENTE

    def _dejar_pendiente(self, empresa: dict, msg: MensajeEntrante, ahora: datetime, rafaga: dict | None = None) -> str:
        """Escribió con el chat callado: si el bot puede seguir, se guarda por si nadie contesta. Se llama con el candado del chat."""
        eid, espera = empresa["id"], retomar.minutos(empresa)
        ve_video = msg.tipo == "video" and bool(msg.media_id) and self._transcriptor_de(empresa) is not None
        if not espera or reglas.canal_de(msg.numero) != "whatsapp" or msg.tipo == "sticker" or reglas.entrada_de(msg.tipo, msg.texto) is None:
            return PAUSADO
        with self._lock_de(eid, "retomar"):
            r = retomar.estado(self._almacen.empresa(eid))
            if not self._puede_seguir(empresa, r, msg.numero):
                return PAUSADO
            nuevo = msg.numero not in r["esperando"]
            r["esperando"][msg.numero] = retomar.con_mensaje(r["esperando"].get(msg.numero), msg, rafaga or retomar.rafaga_de(msg, ve_video),
                                                             rafaga is not None, ahora)
            self._almacen.actualizar_empresa(eid, {"retomar": r}, ahora)
        if nuevo and self._programar:
            self._programar(espera, eid, msg.numero)
        return PENDIENTE

    def _guardar_pendiente(self, eid: int, numero: str, espera: dict, ahora: datetime) -> None:
        with self._lock_de(eid, "retomar"):
            r = retomar.estado(self._almacen.empresa(eid))
            r["esperando"][numero] = espera
            self._almacen.actualizar_empresa(eid, {"retomar": r}, ahora)

    def _sacar_pendiente(self, eid: int, numero: str, ahora: datetime) -> dict | None:
        with self._lock_de(eid, "retomar"):
            r = retomar.estado(self._almacen.empresa(eid))
            espera = r["esperando"].pop(numero, None)
            if espera:
                self._almacen.actualizar_empresa(eid, {"retomar": r}, ahora)
            return espera

    def olvidar_pendiente(self, eid: int, numero: str, ahora: datetime, guardar: bool = True) -> dict | None:
        """Le contestaron a mano: lo que había escrito pasa a la charla y el bot ya no lo contesta. `guardar=False`: se borró el chat."""
        espera = self._sacar_pendiente(eid, numero, ahora)
        for m in espera["sin_anotar"] if espera and guardar else []:
            self._almacen.agregar(eid, numero, "user", retomar.con_anuncio(m["anuncio"], reglas.entrada_de(m["tipo"], m["texto"]) or ""), ahora)
        return espera

    def retomar_chat(self, eid: int, numero: str, ahora: datetime, ya: bool = False) -> str | None:
        """Nadie siguió la charla: contesta el bot. `ya`: lo pidieron en el panel, sin esperar los minutos."""
        with self._lock_de(eid, numero):
            empresa = self._almacen.empresa(eid)
            r = retomar.estado(empresa)
            espera, minutos = r["esperando"].get(numero), retomar.minutos(empresa)
            if not espera or empresa.get("estado") not in ("activa", "revision"):
                return None
            if not ya and (not minutos or ahora - datetime.fromisoformat(espera["primero"]) < timedelta(minutes=minutos)):
                return None
            pausado = reglas.esta_pausado(self._almacen.pausado_hasta(eid, numero), ahora)
            if pausado and not self._puede_seguir(empresa, r, numero) or not self._lo_atiende_el_bot(empresa, numero):
                self.olvidar_pendiente(eid, numero, ahora)
                return PAUSADO
            if ahora - datetime.fromisoformat(espera["ultimo"]) >= descanso.VENTANA:
                self.olvidar_pendiente(eid, numero, ahora)
                self._almacen.registrar_evento(eid, "derivado", f"{reglas.etiqueta_contacto(numero)} quedó sin respuesta y ya pasaron 24 horas: "
                                               "escríbele tú desde el celular.", ahora)
                self._marcar_llamada(empresa, numero, "Quedó sin respuesta", ahora, " ".join(espera.get("textos") or []))
                return VIEJO
            msg = MensajeEntrante(**espera["msg"])
            for m in (MensajeEntrante(**m) for m in espera["sin_anotar"]):
                if m.tipo == "audio":
                    m = self._oir(empresa, m, ahora)
                    espera["textos"] += [m.texto] if m.voz else []
                ve_video = m.tipo == "video" and self._transcriptor_de(empresa) is not None
                entrada = reglas.entrada_de(m.tipo, m.texto, ve_video) or ""
                entrada = f"[Audio, pasado a texto] {entrada}" if m.voz else entrada
                self._almacen.agregar(eid, numero, "user", retomar.con_anuncio(m.anuncio, entrada), ahora)
                msg = m if m.id == msg.id else msg
            # Sigue pendiente hasta que se conteste: si se corta aquí o no hay saldo, se prueba de nuevo sin repetir la charla
            espera.update(msg=asdict(msg), sin_anotar=[])
            self._guardar_pendiente(eid, numero, espera, ahora)
            tarjeta = self._almacen.contacto_por_numero(eid, numero)
            pasado = pausado and not self._callado_a_mano(r, eid, numero) and not retomar.contesto_a_mano(tarjeta or {})
            nota = retomar.NOTA_DEMORA if espera.get("demora") else retomar.NOTA_PASADO if pasado else retomar.NOTA
            espera.update(retomado=True, charla=nota + espera.get("charla", ""))
            if empresa.get("descansar") and self._puede_descansar and self._dejar_en_espera(empresa, msg, espera, tarjeta, ahora):
                self._almacen.pausar(eid, numero, ahora)  # WhatsApp no entrega: contesta cuando vuelva
                self._sacar_pendiente(eid, numero, ahora)
                return DESCANSO
            resultado = self._responder(empresa, msg, espera, tarjeta, "whatsapp", ahora)
            if resultado == SIN_CREDITO:
                return resultado
            self._sacar_pendiente(eid, numero, ahora)
            if resultado == ERROR:
                self._almacen.registrar_evento(eid, "derivado", f"No se pudo contestar a {reglas.etiqueta_contacto(numero)}: "
                                               "escríbele tú desde el celular.", ahora)
                self._marcar_llamada(empresa, numero, "El bot no pudo contestarle", ahora, " ".join(espera.get("textos") or []))
            if resultado in (RESPONDIDO, RAPIDA):
                if self._puede_seguir(empresa, r, numero):
                    self._almacen.pausar(eid, numero, ahora)
                self._almacen.registrar_evento(eid, "aviso", f"Nadie le había contestado a ...{numero[-4:]}: el bot siguió la conversación.", ahora)
        log.info("[%s] nadie siguió con %s: %s", empresa.get("slug"), ocultar_numero(numero), resultado)
        return resultado

    def revisar_pendientes(self, empresa: dict, ahora: datetime) -> None:
        """Lo corre la tarea de fondo: por si un reinicio se comió algún aviso, y para los que ya estaban callados al publicar."""
        eid = empresa["id"]
        if empresa.get("rescatar"):
            self._rescatar(eid, ahora)
        if empresa.get("rescatar_automaticas"):
            self._rescatar_automaticas(eid, ahora)
        for numero in list(retomar.estado(self._almacen.empresa(eid))["esperando"]):
            try:
                self.retomar_chat(eid, numero, ahora)
            except Exception:
                log.exception("No se pudo seguir la charla con %s", ocultar_numero(numero))

    def _rescatar(self, eid: int, ahora: datetime) -> None:
        """Una sola vez, al publicar la v3.36 y la v3.40: vuelve a hablar donde se calló por una respuesta automática y contesta a quien espera."""
        with self._lock_de(eid, "retomar"):
            empresa = self._almacen.empresa(eid)
            r, horas, sueltos = retomar.estado(empresa), float(empresa.get("pausa_horas") or 12), 0
            siempre = bool(empresa.get("retomar_siempre"))
            for numero, hasta in self._almacen.pausas_activas(eid, ahora).items():
                tarjeta = self._almacen.contacto_por_numero(eid, numero) or {}
                if reglas.canal_de(numero) != "whatsapp" or numero in r["esperando"]:
                    continue
                if hasta > reglas.fin_de_pausa(ahora, horas) or not retomar.contesto_a_mano(tarjeta):  # se lo pasó a la dueña, o es paciente
                    if siempre and not self._es_del_equipo(empresa, numero) and self._lo_atiende_el_bot(empresa, numero) \
                            and (espera := retomar.rescate(tarjeta, ahora, pasado=not retomar.contesto_a_mano(tarjeta))):
                        r["esperando"][numero] = espera
                    continue
                if retomar.callado_por_automatica(tarjeta, hasta, horas):
                    self._almacen.pausar(eid, numero, ahora)
                    sueltos += 1
                else:
                    r["pausas"][numero] = hasta.isoformat()
                if espera := retomar.rescate(tarjeta, ahora):
                    r["esperando"][numero] = espera
            self._almacen.actualizar_empresa(eid, {"retomar": r, "rescatar": False}, ahora)
        log.info("[%s] rescate: vuelve a hablar en %s chats, callados a mano %s, esperan %s", empresa.get("slug"), sueltos,
                 len(r["pausas"]), [ocultar_numero(n) for n in r["esperando"]])

    def _rescatar_automaticas(self, eid: int, ahora: datetime) -> None:
        """Una sola vez, al publicar la v3.36.2: a quien en el último día solo le contestó una respuesta automática le contesta el bot."""
        with self._lock_de(eid, "retomar"):
            empresa = self._almacen.empresa(eid)
            r, nuevos = retomar.estado(empresa), []
            for tarjeta in self._almacen.contactos(eid, limite=5000):  # los más recientes primero; en un día no llegan tantos
                numero, ultimo = tarjeta["numero"], tarjeta.get("ultimo_contacto")
                if not ultimo or ahora - ultimo >= descanso.VENTANA or reglas.canal_de(numero) != "whatsapp" or numero in r["esperando"] \
                        or reglas.esta_pausado(self._almacen.pausado_hasta(eid, numero), ahora) or not self._lo_atiende_el_bot(empresa, numero) \
                        or not retomar.solo_automatica(tarjeta, self._almacen.fechas_del_chat(eid, numero)):
                    continue
                if espera := retomar.rescate(tarjeta, ahora, automatica=True):
                    r["esperando"][numero] = espera
                    nuevos.append(numero)
            self._almacen.actualizar_empresa(eid, {"retomar": r, "rescatar_automaticas": False}, ahora)
        log.info("[%s] solo les contestó una respuesta automática: %s", empresa.get("slug"), [ocultar_numero(n) for n in nuevos])

    # ------------------------------------------------------------ la dueña pregunta por su agenda (v3.35)
    def _pregunta_a_si_misma(self, empresa: dict, eco: EcoDelNegocio, ahora: datetime) -> str:
        """Lo que la dueña se escribe en el chat consigo misma. Meta no deja contestarle ahí: la respuesta va como notificación."""
        texto = eco.texto
        if eco.tipo == "audio" and self._transcriptor_de(empresa):
            texto = self._texto_del_audio(empresa, eco.media_id, eco.cliente)
            if not texto:
                return PREGUNTA if self._notificar_a_la_duena(empresa, "No te escuché", preguntas.SIN_AUDIO) else PREGUNTA_SIN_CELULAR
        if not texto:
            return NOTA
        turno = self.preguntar(empresa, texto, ahora)
        if not turno:
            return NOTA
        return PREGUNTA if self._notificar_a_la_duena(empresa, turno["pregunta"], turno["respuesta"]) else PREGUNTA_SIN_CELULAR

    def preguntar(self, empresa: dict, texto: str, ahora: datetime, duena: bool = True, quien: str = "", en_la_app: bool = False,
                  de: tuple[dict | None, dict | None] | None = None) -> dict | None:
        """{«pregunta», «respuesta», «personas», «hechos», «fecha»}, y queda guardada para verla en el panel. None: no era una pregunta.
        v3.46: si el negocio lo activó, también hace lo que le piden. `en_la_app`: False en el chat consigo misma de WhatsApp (v3.51: ahí también hace). `duena`: False si escribe la asistente.
        `de`: (tarjeta, cita) de la persona desde la que escribe, en «Avisos»."""
        eid, texto = empresa["id"], " ".join(texto.split())[:preguntas.LARGO]
        with self._guardia:
            ultimas = [m for m in self._pedidas.get(eid, []) if ahora - m < timedelta(hours=1)]
            if len(ultimas) >= preguntas.POR_HORA:
                return None
            self._pedidas[eid] = [*ultimas, ahora]
        with self._lock_de(eid, "preguntas"):
            empresa = self._almacen.empresa(eid)
            hace = ordenes.activas(empresa)
            consulta = ordenes.Ordenes(
                self._almacen, empresa, ahora, self._zona, quien, duena,
                lambda pedido, urgente: self.crear_solicitud(empresa, quien or empresa.get("dueno_nombre") or "La dueña", solicitudes.limpiar(pedido), urgente, "panel", ahora), self, texto,
            ) if hace else preguntas.Consulta(self._almacen, empresa, ahora, self._zona)
            extra = preguntas.ahora_es(ahora, self._zona) + (f"\n\n{ordenes.contexto(empresa, ahora, duena)}" if hace else "")
            if hace and not en_la_app:
                extra += f"\n\n{ordenes.A_SI_MISMA}"
            if hace and (listos := consulta.tanda()):
                extra += f"\n\n{listos}"
            if hace and de:
                extra += f"\n\n{consulta.enfocar(*de)}"
                texto = f"Sobre {de[1]['paciente_nombre'] if de[1] else clientes.nombre_de(de[0]) or reglas.etiqueta_contacto(de[0]['numero'])}: {texto}"
            respuesta, de_dinero = "", duena and ordenes.habla_de_dinero(texto)
            try:
                asistente = self._ordena(empresa) if hace else self._agenda(empresa)
                r = asistente.responder(preguntas.historial(empresa, texto, ahora, duena), extra_sistema=extra, ejecutar=consulta.ejecutar,
                                        herramientas=ordenes.herramientas(empresa, duena) if hace else preguntas.HERRAMIENTAS)
                self._almacen.sumar_uso(eid, reglas.dia_local(ahora, self._zona), r.entrada, r.salida, getattr(r, "costo", None))
                respuesta = r.texto.replace("**", "").strip()
            except Exception:
                log.exception("No se pudo contestar una pregunta de la dueña de %s", empresa.get("slug"))
                if not (hace and consulta.hechos):
                    self._anotar_en_la_app(eid, ahora, {"de": "yo", "texto": texto, "privado": de_dinero}, {"de": "bot", "texto": preguntas.FALLO, "privado": de_dinero})
                    return {"pregunta": texto, "respuesta": preguntas.FALLO, "personas": [], "hechos": [], "fecha": ahora.isoformat()}
            hechos, a_mano = (consulta.hechos, consulta.a_mano) if hace else ([], [])
            privado = de_dinero or hace and consulta.privado or duena and ordenes.habla_de_dinero(respuesta)
            if preguntas.no_es_pregunta(respuesta) and not hechos:
                return None
            if hace:
                respuesta = consulta.respuesta(respuesta) if respuesta and not preguntas.no_es_pregunta(respuesta) else consulta.si_se_corto() if hechos else ""
            turno = {"pregunta": texto, "respuesta": respuesta or preguntas.FALLO, "personas": consulta.personas(respuesta), "hechos": hechos,
                     "fecha": ahora.isoformat(), **({"a_mano": a_mano} if a_mano else {}), **({"privado": True} if privado else {}),
                     **({"tanda": True} if hace and consulta.preparo else {})}
            self._almacen.actualizar_empresa(eid, {"preguntas": [*(self._almacen.empresa(eid).get("preguntas") or []), turno][-preguntas.TURNOS:]}, ahora)
            self._anotar_en_la_app(eid, ahora, {"de": "yo", "texto": texto, "privado": privado},
                                   {"de": "bot", "texto": turno["respuesta"], "personas": turno["personas"], "privado": privado, **({"hechos": hechos} if hace else {}), **({"a_mano": a_mano} if a_mano else {}), **({"tanda": True} if turno.get("tanda") else {})})
        return turno

    # ------------------------------------------------------------ escribirle a una persona porque la dueña lo pide (v3.51)
    def _guardar_encargo(self, eid: int, numero: str, ahora: datetime, encargo: dict | None) -> None:
        with self._lock_de(eid, "encargos"):
            todos = encargos.vigentes(self._almacen.empresa(eid), ahora)
            todos.pop(numero, None)
            self._almacen.actualizar_empresa(eid, {"encargos": {**todos, **({numero: encargo} if encargo else {})}}, ahora)

    def _seguir_encargo(self, empresa: dict, numero: str, ahora: datetime, **cambios) -> dict | None:
        """Cambia el encargo de esa persona, si tiene uno. Devuelve cómo queda."""
        if not encargos.de(empresa, numero, ahora):
            return None
        with self._lock_de(empresa["id"], "encargos"):
            fresca = self._almacen.empresa(empresa["id"])
            e = encargos.de(fresca, numero, ahora)
            if e and any(e.get(k) != v for k, v in cambios.items()):
                e = {**e, **cambios}
                self._almacen.actualizar_empresa(empresa["id"], {"encargos": {**fresca["encargos"], numero: e}}, ahora)
            return e

    def _dejar_listo(self, eid: int, textos: dict[str, str], quien: str, ahora: datetime, gratis: bool = False) -> None:
        """v3.52: el mensaje que ella va a mandar desde su celular. Cuando salga, el bot sabe que es ese y sigue la charla.
        `gratis`: todavía se lo podía mandar el bot sin costo, así que no se le ofreció pagar (v3.53)."""
        if textos:
            with self._lock_de(eid, "encargos"):
                antes = {n: x for n, x in (self._almacen.empresa(eid).get("listos") or {}).items() if ahora - datetime.fromisoformat(x["fecha"]) <= encargos.VIGENCIA}
                self._almacen.actualizar_empresa(eid, {"listos": {**antes, **{n: {"texto": t, "fecha": ahora.isoformat(), "quien": quien, **({"gratis": True} if gratis else {})} for n, t in textos.items()}}}, ahora)

    def _mando_el_listo(self, eid: int, eco: EcoDelNegocio, ahora: datetime) -> bool:
        """Ella tocó «Mandarlo yo»: es el mensaje del bot, así que el bot no se calla. Va con el candado del chat tomado."""
        empresa = self._almacen.empresa(eid)
        listo = (empresa.get("listos") or {}).get(eco.cliente)
        if not encargos.es_el_listo(listo, eco.texto, ahora):
            return False
        ultimo = self._ultimo_que_escribio(empresa, eco.cliente, self._almacen.contacto_por_numero(eid, eco.cliente))
        self._cerrar_encuesta(empresa, eco.cliente, ahora)
        if empresa.get("descansar"):
            self.olvidar_espera(eid, eco.cliente, ahora)
        self._anotar_lo_mandado(eid, eco.cliente, eco.texto, ahora)
        self._callar(eid, eco.cliente, ahora, False)
        self._guardar_encargo(eid, eco.cliente, ahora, {"texto": eco.texto, "fecha": ahora.isoformat(), "quien": listo["quien"], "id": eco.id, "bot": True, "atiende": True, "contesto": "",
                                                        "recordar": "", "recordatorio": "", "recordado": "", "ultimo": ultimo.isoformat() if ultimo else ""})
        self._ya_salio_el_listo(eid, eco.cliente, ahora, de_ella=True)
        return True

    def _ya_salio_el_listo(self, eid: int, numero: str, ahora: datetime, de_ella: bool = False, quedo: str = "mandado") -> None:
        self._olvidar_listos(eid, {numero}, ahora)
        self._marcar_en_la_tanda(eid, numero, ahora, quedo, de_ella)

    def _olvidar_listos(self, eid: int, numeros: set[str], ahora: datetime) -> None:
        with self._lock_de(eid, "encargos"):
            listos = self._almacen.empresa(eid).get("listos") or {}
            if numeros & set(listos):
                self._almacen.actualizar_empresa(eid, {"listos": {n: x for n, x in listos.items() if n not in numeros}}, ahora)

    def _marcar_en_la_tanda(self, eid: int, numero: str, ahora: datetime, quedo: str, de_ella: bool = False) -> None:
        if tanda := tandas.de(self._almacen.empresa(eid), ahora):
            self._cambiar_tanda(eid, tanda["id"], ahora, lambda t: None if [m.update(estado=quedo, **({"de_ella": True} if de_ella else {})) for m in tandas.sin_mandar(t) if m["numero"] == numero] else False)

    def pagar_el_listo(self, empresa: dict, numero: str, ahora: datetime) -> dict:
        """Ella eligió que el mensaje que quedó listo lo mande el bot, con la plantilla que Meta cobra."""
        eid = empresa["id"]
        listo = (self._almacen.empresa(eid).get("listos") or {}).get(numero)
        if not listo or ahora - datetime.fromisoformat(listo["fecha"]) > encargos.VIGENCIA:
            return {"ok": False, "motivo": "Ese mensaje ya salió o es de hace varios días. Pídeselo otra vez a tu bot."}
        if not encargos.es_de_dia(ahora, self._zona):
            return {"ok": False, "motivo": "De noche no se les escribe a los pacientes. Se puede mandar de 8:00 a 21:00."}
        nombre = (self._almacen.paciente_por_telefono(eid, numero) or {}).get("nombre") or clientes.nombre_de(self._almacen.contacto_por_numero(eid, numero) or {}) or ""
        with self._lock_de(eid, "encargos"):  # dos toques seguidos: se paga uno solo
            listos = self._almacen.empresa(eid).get("listos") or {}
            if numero not in listos:
                return {"ok": False, "motivo": "Ese mensaje ya salió."}
            self._almacen.actualizar_empresa(eid, {"listos": {n: x for n, x in listos.items() if n != numero}}, ahora)
        r = self.escribir_por_encargo(empresa, numero, nombre, tandas.al_momento(listo["texto"], ahora, self._zona), listo["quien"], ahora, listo["texto"], pagado=not listo.get("gratis"))
        if not r["ok"]:
            self._dejar_listo(eid, {numero: listo["texto"]}, listo["quien"], ahora)
        return {**r, "nombre": nombre or reglas.etiqueta_contacto(numero)}

    def _callar(self, eid: int, numero: str, ahora: datetime, callado: bool) -> None:
        with self._lock_de(eid, "encargos"):
            callados = self._almacen.empresa(eid).get("callados") or []
            if (numero in callados) != callado:
                self._almacen.actualizar_empresa(eid, {"callados": [n for n in callados if n != numero] + [numero] * callado}, ahora)

    def _ultimo_que_escribio(self, empresa: dict, numero: str, tarjeta: dict | None) -> datetime | None:
        """Cuándo escribió esa persona por última vez, también si el bot estaba callado y no lo guardó en la charla."""
        t, espera = tarjeta or {}, retomar.estado(empresa)["esperando"].get(numero) or {}
        fechas = [self._almacen.ultimo_del_cliente(empresa["id"], numero), t.get("ultimo_contacto") if t.get("ultimo_de") == "cliente" else None,
                  datetime.fromisoformat(espera["ultimo"]) if espera.get("ultimo") else None]
        return max((f for f in fechas if f), default=None)

    def _plantilla_de_mensaje(self, empresa: dict) -> str | None:
        """La que deja escribirle a quien no escribió en 24 horas, si Meta ya la aprobó."""
        return avisos.plantilla_aprobada("mensaje", (empresa.get("avisos_plantillas") or {}).get("estados") or {}) if avisos.config(empresa)["plantillas"] else None

    def puede_pagar(self, empresa: dict) -> bool:
        """Si a quien pasó de 24 horas también le puede escribir el bot, con la plantilla que Meta cobra."""
        return bool(self._plantilla_de_mensaje(empresa))

    def _por_que_no_escribirle(self, empresa: dict, numero: str, nombre: str) -> str:
        if reglas.canal_de(numero) != "whatsapp":
            return f"{nombre} escribió por {reglas.NOMBRES_CANAL.get(reglas.canal_de(numero), 'otra red')}: por ahí contéstale tú."
        if agenda_negocio._es_numero_de_prueba(numero) or self._es_del_equipo(empresa, numero) or numero in preguntas.numeros_del_negocio(empresa):
            return f"El número de {nombre} no es el de un paciente."
        if self.es_privado(empresa, numero):
            return f"{nombre} está como familia, amigo o proveedor, y el bot no les escribe. Si es paciente, que le cambie la etapa en su tarjeta."
        if empresa.get("estado") != "activa" and not self._lo_atiende_el_bot(empresa, numero):
            return "El bot todavía está en prueba y no les escribe a los pacientes."
        return ""

    def _mandar_de_su_parte(self, empresa: dict, numero: str, nombre: str, texto: str, ultimo: datetime | None, ahora: datetime, pagado: bool = False):
        """(envío, lo que le llega). Dentro de las 24 horas va tal cual; después, con la plantilla y solo si ella eligió pagarla. Si no: (None, «»)."""
        if ultimo and ahora - ultimo < avisos.VENTANA:
            return self._whatsapp_de(empresa, numero, ahora).enviar_texto(numero, texto), texto
        plantilla = self._plantilla_de_mensaje(empresa) if pagado else None
        if not plantilla:
            return None, ""
        datos = self._datos_de_plantilla(nombre, texto)
        return self._whatsapp(empresa).enviar_plantilla(numero, plantilla, "es", datos), avisos.texto("mensaje", datos, avisos.config(empresa))

    @staticmethod
    def _datos_de_plantilla(nombre: str, texto: str) -> list[str]:
        return [avisos.primer_nombre(nombre), avisos.limpiar_parametro(tandas.sin_saludo(texto))]

    def _ya_hablo(self, eid: int, numero: str, cuando: datetime | None) -> None:
        """v3.53: queda «En comunicación» hasta que la persona conteste. None: el mensaje no le llegó."""
        if tarjeta := self._almacen.contacto_por_numero(eid, numero):
            self._almacen.actualizar_contacto(eid, tarjeta["id"], {"hablado": cuando})

    def _anotar_lo_mandado(self, eid: int, numero: str, texto: str, ahora: datetime) -> None:
        self._almacen.agregar(eid, numero, "assistant", texto, ahora)
        self._almacen.marcar_actividad(eid, "respuesta", ahora)
        self._anotar_seguro(eid, numero, ahora, fecha=ahora, de="bot", lineas_despues=[("bot", texto[:reglas.LARGO_LINEA])])
        self._ya_hablo(eid, numero, ahora)
        self._almacen.pausar(eid, numero, ahora)  # lo que conteste lo atiende el bot

    def _precios_que_no_dijo(self, empresa: dict, numero: str, texto: str, dicho: str) -> list[str]:
        """Los precios del mensaje que no están ni en la lista ni en lo que ella acaba de decir."""
        if not empresa.get("cuidar_precios"):
            return []
        tarjeta = self._almacen.contacto_por_numero(empresa["id"], numero)
        return precios.fuera_de_lista(texto, precios.de_la_empresa(empresa) | precios.de_la_duena(tarjeta) | precios.de_lo_dicho(dicho))

    def escribir_por_encargo(self, empresa: dict, numero: str, nombre: str, texto: str, quien: str, ahora: datetime, dicho: str = "",
                             horas: float | None = None, pagado: bool = False) -> dict:
        """La dueña dijo «pregúntale qué se le ofrece». {«ok», «nota», «recuerda»} o {«ok»: False, «motivo», «a_mano»}."""
        eid = empresa["id"]
        with self._lock_de(eid, numero):
            empresa = self._almacen.empresa(eid)
            if motivo := self._por_que_no_escribirle(empresa, numero, nombre):
                return {"ok": False, "motivo": motivo}
            if malos := self._precios_que_no_dijo(empresa, numero, texto, dicho):
                return {"ok": False, "motivo": f"Ese mensaje nombra un precio que no está en la lista ni lo dijo ella ({', '.join(malos)}). Quítalo o pregúntaselo."}
            tarjeta = self._almacen.contacto_por_numero(eid, numero)
            ultimo = self._ultimo_que_escribio(empresa, numero, tarjeta)
            try:
                envio, dicho_al_paciente = self._mandar_de_su_parte(empresa, numero, nombre, texto, ultimo, ahora, pagado)
            except Exception:
                log.exception("No se pudo escribir por encargo a %s", ocultar_numero(numero))
                return {"ok": False, "motivo": "No se pudo confirmar si salió. Que revise el chat en su WhatsApp antes de repetirlo."}
            if envio is None or not envio and envio.codigo == 131047:
                self._dejar_listo(eid, {numero: texto}, quien, ahora)
                return {"ok": False, "a_mano": True, "motivo": f"Pasaron más de 24 horas desde que {nombre} escribió, y WhatsApp no deja que el bot le escriba gratis. El mensaje "
                        "quedó listo y todavía no salió. Debajo de tu respuesta le sale un botón para mandarlo ella desde su celular, sin costo"
                        + (", y otro para que lo mandes tú, que Meta cobra (de 1 a 7 centavos de dólar). Dile las dos opciones y que elija." if self.puede_pagar(empresa) else ". Díselo.")}
            # la fila del descanso guarda los mensajes normales, no las plantillas
            en_cola = not envio and envio.codigo == descanso.SIN_PAGO and bool(empresa.get("descansar")) and bool(ultimo and ahora - ultimo < avisos.VENTANA)
            if not envio and not en_cola:
                self._almacen.registrar_evento(eid, "error", f"No se pudo mandar lo que pidió {quien} a ...{numero[-4:]} (código {envio.codigo}).", ahora)
                return {"ok": False, "a_mano": True, "motivo": "WhatsApp no aceptó el mensaje. Debajo de tu respuesta le sale un botón para mandarlo ella desde su celular."}
            self.olvidar_pendiente(eid, numero, ahora)
            self._cerrar_encuesta(empresa, numero, ahora)
            self._anotar_lo_mandado(eid, numero, dicho_al_paciente, ahora)
            self._callar(eid, numero, ahora, False)
            self._ya_salio_el_listo(eid, numero, ahora)
            if empresa.get("mapa_siempre"):
                notas, ya = [], " ".join([dicho_al_paciente, *(m["content"] for m in self._almacen.historial(eid, numero) if m["role"] == "assistant")])
                for sede in self._sedes_nombradas(empresa, dicho_al_paciente):  # ningún consultorio se nombra sin su mapa (BOT-RF-119)
                    if ultimo and ahora - ultimo < avisos.VENTANA and sede["mapa"].startswith("https://") and sede["mapa"] not in ya:
                        self._mandar_ubicacion(empresa, numero, sede, self._whatsapp_de(empresa, numero, ahora), notas)
                if notas:
                    self._almacen.agregar(eid, numero, "assistant", " ".join(notas), ahora)
            self._guardar_encargo(eid, numero, ahora, {"texto": texto, "fecha": ahora.isoformat(), "quien": quien, "id": envio.id, "bot": True, "atiende": True, "contesto": "",
                                                       "recordar": "", "recordatorio": "", "recordado": "", "ultimo": ultimo.isoformat() if ultimo else ""})
        nota = "WhatsApp no está entregando por un pago pendiente con Meta: el mensaje sale solo apenas vuelva. Díselo." if en_cola else \
            "Cuando conteste, el bot sigue la charla y a ella le llega un aviso."
        if not horas:
            return {"ok": True, "nota": nota}
        r = self.recordar_si_no_responde(empresa, numero, nombre, quien, ahora, horas)
        return {"ok": True, "nota": nota if r["ok"] else f"{nota} El recordatorio no se pudo dejar: {r['motivo']}", "recuerda": r.get("recuerda", "")}

    # ------------------------------------------------------------ escribirles a varios a la vez (v3.52)
    def a_quienes_contactar(self, empresa: dict, ahora: datetime) -> tuple[list[dict], list[str]]:
        """(los de «Pendientes» a los que se les puede escribir, por qué los demás no)."""
        eid = empresa["id"]
        escribir = pendientes.lista(self._almacen, empresa, ahora, self._zona)["escribir"]
        todos = pendientes.recientes(escribir + pendientes.sin_dia(self._almacen, empresa, ahora, {i["numero"] for i in escribir}))
        van, fuera = [], []
        for i in todos:
            if motivo := self._por_que_no_escribirle(empresa, i["numero"], i["nombre"]):
                fuera.append(motivo)
            elif (self._almacen.paciente_por_telefono(eid, i["numero"]) or {}).get("sin_recordatorios"):
                fuera.append(f"{i['nombre']} pidió no recibir recordatorios.")
            elif encargos.espera_respuesta(empresa, i["numero"], ahora):
                fuera.append(f"A {i['nombre']} ya le escribió el bot y todavía no contesta.")
            elif i["escrito"]:
                fuera.append(f"Con {i['nombre']} ya está en comunicación: falta que conteste.")
            else:
                van.append(i)
        return van, fuera

    def _como_le_llega(self, empresa: dict, numero: str, ahora: datetime) -> str:
        ultimo = self._ultimo_que_escribio(empresa, numero, self._almacen.contacto_por_numero(empresa["id"], numero))
        if ultimo and ahora - ultimo < avisos.VENTANA:
            return "libre"
        return "a_mano"

    def preparar_tanda(self, empresa: dict, mensajes: list[dict], quien: str, dicho: str, ahora: datetime, sumar: bool = False, duena: bool = True) -> dict:
        """Deja los mensajes listos para que ella los vea. No manda nada."""
        eid, no, nuevos = empresa["id"], [], []
        with self._lock_de(eid, "tanda"):
            empresa = self._almacen.empresa(eid)
            antes = tandas.de(empresa, ahora)
            if antes and antes["estado"] == "mandando":
                return {"cuantos": 0, "nuevos": 0, "a_mano": 0, "no": ["Todavía se están mandando los de antes. Que lo pida en unos minutos."]}
            if antes and antes["estado"] == "lista" and antes["privado"] and not duena:
                return {"cuantos": 0, "nuevos": 0, "a_mano": 0, "no": ["La dueña tiene otros mensajes por revisar. Primero los tiene que mandar o descartar ella."]}
            base = {m["numero"]: m for m in antes["mensajes"]} if sumar and antes and antes["estado"] == "lista" else {}
            for m in mensajes:
                numero, nombre, texto = m["numero"], m["nombre"], m["texto"]
                if motivo := self._por_que_no_escribirle(empresa, numero, nombre):
                    no.append(motivo)
                elif (self._almacen.paciente_por_telefono(eid, numero) or {}).get("sin_recordatorios"):
                    no.append(f"{nombre} pidió no recibir recordatorios.")
                elif malos := self._precios_que_no_dijo(empresa, numero, texto, dicho):
                    no.append(f"El de {nombre} nombra un precio que no está en la lista ({', '.join(malos)}).")
                elif numero not in base and sum(not m["estado"] for m in base.values()) >= tandas.MAXIMO:
                    no.append(f"{nombre} queda para después: van {tandas.MAXIMO} por vez.")
                else:
                    base[numero] = {"numero": numero, "nombre": nombre, "texto": texto, "fecha": ahora.isoformat(), "como": self._como_le_llega(empresa, numero, ahora), "estado": ""}
                    nuevos.append(numero)
            if nuevos:
                todos = list(base.values())
                tanda = {"id": secrets.token_hex(6), "fecha": ahora.isoformat(), "quien": quien, "dicho": dicho, "estado": "lista", "avance": "", "mensajes": todos,
                         "privado": any(ordenes.habla_de_dinero(x) for x in (dicho, *(m["texto"] for m in todos)))}
                self._almacen.actualizar_empresa(eid, {"tanda": tanda}, ahora)
            faltan = [m for m in base.values() if not m["estado"]]
            for libre in (False, True):  # v3.53: también los que el bot podría mandar gratis: ella los puede mandar de a uno
                self._dejar_listo(eid, {m["numero"]: m["texto"] for m in faltan if (m["como"] == "libre") == libre}, quien, ahora, gratis=libre)
        cuenta = Counter(m["como"] for m in faltan)
        return {"cuantos": len(faltan), "nuevos": len(nuevos), "a_mano": cuenta["a_mano"], "no": no}

    def _cambiar_tanda(self, eid: int, tid: str, ahora: datetime, cambio) -> dict | None:
        """`cambio(tanda)` la modifica, o devuelve False para dejarla igual. None: ya no es esa tanda, o no cambió."""
        with self._lock_de(eid, "tanda"):
            tanda = copy.deepcopy(self._almacen.empresa(eid).get("tanda"))
            if not tanda or tanda["id"] != tid or cambio(tanda) is False:
                return None
            self._almacen.actualizar_empresa(eid, {"tanda": tanda}, ahora)
            return tanda

    def mandar_tanda(self, empresa: dict, tid: str, elegidos: set[str] | None, sin: set[str], ahora: datetime, pagar: bool = False) -> dict:
        """Ella dijo que sí. `elegidos`: los números que dejó marcados (None: todos). `pagar`: a los de más de 24 horas también
        les escribe el bot, y Meta lo cobra; si no, quedan para que los mande ella. Salen de a uno, en segundo plano."""
        if not encargos.es_de_dia(ahora, self._zona):
            return {"ok": False, "motivo": "De noche no se les escribe a los pacientes. Quedan listos: se pueden mandar de 8:00 a 21:00."}
        if not tandas.lista(self._almacen.empresa(empresa["id"]), ahora):
            return {"ok": False, "motivo": "Esos mensajes ya se mandaron o pasaron más de 24 horas. Hay que prepararlos otra vez."}

        def empieza(t):
            if t["estado"] != "lista":
                return False
            for m in tandas.por_salir(t):
                if m["numero"] in sin or elegidos is not None and m["numero"] not in elegidos:
                    m["estado"] = "quitado"
            for m in tandas.a_mano(t) if pagar else []:
                if m["numero"] not in sin:
                    m["como"] = "plantilla"
            if not tandas.por_salir(t):
                return False
            t["estado"], t["avance"] = "mandando", ahora.isoformat()

        tanda = self._cambiar_tanda(empresa["id"], tid, ahora, empieza)
        if not tanda:
            return {"ok": False, "motivo": "No hay ninguno para mandar: ya salieron, los cambiaste o no dejaste a nadie marcado."}
        cuantos = len(tandas.por_salir(tanda))
        self._en_fondo(self._correr_tanda, empresa["id"], tid, ahora)
        return {"ok": True, "cuantos": cuantos}

    def descartar_tanda(self, empresa: dict, tid: str, ahora: datetime) -> None:
        eid, quitados = empresa["id"], set()

        def descarta(t):
            if t["estado"] == "mandando":
                return False
            quitados.update(m["numero"] for m in tandas.sin_mandar(t))
            t.update(estado="hecha", mensajes=[])

        if self._cambiar_tanda(eid, tid, ahora, descarta) and quitados:
            self._olvidar_listos(eid, quitados, ahora)

    def dar_por_vencido(self, empresa: dict, numero: str, nombre: str, quien: str, ahora: datetime) -> dict:
        """v3.53: la persona no está interesada. Sale de Pendientes, no se le escribe más y, si vuelve a escribir, el bot le contesta.
        A «Pendientes» vuelve solo si pide algo."""
        eid = empresa["id"]
        if not numero:
            return {"ok": False, "motivo": f"{nombre} no tiene teléfono guardado."}
        with self._lock_de(eid, numero):
            tarjeta = self._almacen.contacto_por_numero(eid, numero) or self._almacen.anotar_contacto(eid, numero, ahora)
            paciente = self._almacen.paciente_por_telefono(eid, numero)
            citas = [c for c in self._almacen.citas_de_paciente(eid, paciente["id"]) if c["estado"] in agenda_negocio.ACTIVAS and c["fin"] > ahora] if paciente else []
            if firme := next((c for c in citas if c["estado"] != agenda_negocio.POR_CONFIRMAR), None):
                return {"ok": False, "motivo": f"{nombre} tiene una cita el {reservas.texto_dia(firme['inicio'], self._zona)}. Si no va a venir, primero márcala como «Canceló»."}
            for c in citas:  # lo que anotó el bot y nadie confirmó: se libera el horario, sin escribirle
                estado = avisos.estado_avisos(c)
                estado["enviados"]["cancelada"] = "omitido: la dueña se dio por vencida"
                self._almacen.actualizar_cita(eid, c["id"], {"estado": "cancelada", "avisos": estado}, ahora)
            self.olvidar_pendiente(eid, numero, ahora)
            self.olvidar_espera(eid, numero, ahora)
            self._seguir_encargo(self._almacen.empresa(eid), numero, ahora, recordar="")
            self._ya_salio_el_listo(eid, numero, ahora, quedo="quitado")
            self._callar(eid, numero, ahora, False)
            self._almacen.pausar(eid, numero, ahora)
            agenda_negocio.anotar_comentario(self._almacen, eid, tarjeta, "no mostró interés, se dio por vencido", ahora, self._zona)
            agenda_negocio.cerrar_pendiente(self._almacen, eid, tarjeta, ahora)
            self._almacen.registrar_evento(eid, "aviso", f"{quien} dio por vencido el chat de ...{numero[-4:]}: el bot no le escribe, salvo que vuelva a escribir.", ahora)
        return {"ok": True, "nota": "No se le escribe más. Si vuelve a escribir, el bot le contesta, y a Pendientes vuelve solo si pide algo."}

    def seguir_tanda(self, empresa: dict, ahora: datetime) -> None:
        """Tarea de fondo: si el servidor se reinició a la mitad, sigue con los que faltan."""
        t = empresa.get("tanda")
        if t and t["estado"] == "mandando" and ahora - datetime.fromisoformat(t["avance"]) > tandas.CORTADA and encargos.es_de_dia(ahora, self._zona):
            self._correr_tanda(empresa["id"], t["id"], ahora)

    def _correr_tanda(self, eid: int, tid: str, ahora: datetime) -> None:
        arranco = time.monotonic()
        while True:
            momento, elegido = ahora + timedelta(seconds=time.monotonic() - arranco), {}
            if not encargos.es_de_dia(momento, self._zona):
                return  # se hizo de noche: los que faltan salen a la mañana (`seguir_tanda`)

            def toma(t):
                """Se anota antes de mandarlo: si se corta aquí, no sale dos veces."""
                m = next(iter(tandas.por_salir(t)), None)
                if t["estado"] != "mandando" or not m:
                    return False
                m["estado"], t["avance"] = "saliendo", momento.isoformat()
                elegido.update(m)

            tanda = self._cambiar_tanda(eid, tid, momento, toma)
            if not tanda:
                break
            try:
                quedo = self._mandar_uno(eid, tanda, elegido, momento)
            except Exception:
                log.exception("Falló un mensaje de la tanda a %s", ocultar_numero(elegido["numero"]))
                quedo = "fallo"

            def anota(t):
                for m in t["mensajes"]:
                    if m["numero"] == elegido["numero"] and m["estado"] == "saliendo":
                        m.update({"como": "a_mano", "estado": ""} if quedo == "a_mano" else {"estado": quedo})

            self._cambiar_tanda(eid, tid, momento, anota)
            self._dormir(tandas.SEGUNDOS)
        final = self._cambiar_tanda(eid, tid, momento, lambda t: False if t["estado"] != "mandando" else t.update(estado="hecha"))
        if final:
            texto = tandas.resumen(final)
            self._anotar_en_la_app(eid, momento, {"de": "bot", "texto": texto, "hechos": []})
            self._notificar_a_la_duena(self._almacen.empresa(eid), "Mensajes a tus pacientes", texto.split(". ")[0].rstrip(".") + ".")

    def _mandar_uno(self, eid: int, tanda: dict, m: dict, ahora: datetime) -> str:
        """Entre que ella los vio y ahora pudo pasar algo: a quien ya escribió, ya se resolvió o ya recibió otro mensaje, no se le manda."""
        empresa, desde = self._almacen.empresa(eid), datetime.fromisoformat(m["fecha"])  # el de ese mensaje: la tanda pudo cambiar después
        tarjeta = self._almacen.contacto_por_numero(eid, m["numero"]) or {}
        ultimo = tarjeta.get("ultimo_contacto")
        if tarjeta.get("cerrado") and tarjeta["cerrado"] > desde:
            return "salto:resuelto"
        if ultimo and ultimo > desde:
            return "salto:escribio" if tarjeta.get("ultimo_de") == "cliente" else "salto:escrito"
        r = self.escribir_por_encargo(empresa, m["numero"], m["nombre"], tandas.al_momento(m["texto"], ahora, self._zona), tanda["quien"], ahora, tanda["dicho"],
                                      pagado=m["como"] == "plantilla")
        return "mandado" if r["ok"] else "a_mano" if r.get("a_mano") else "fallo"

    def recordar_si_no_responde(self, empresa: dict, numero: str, nombre: str, quien: str, ahora: datetime, horas: float = encargos.HORAS, texto: str = "",
                                dicho: str = "", cancelar: bool = False) -> dict:
        """Solicitud n.º 5 de la doctora: «le envía un mensaje y la paciente no responde, que le mande un recordatorio pasado un tiempito»."""
        eid = empresa["id"]
        with self._lock_de(eid, numero):
            empresa = self._almacen.empresa(eid)
            actual = encargos.de(empresa, numero, ahora)
            if cancelar:
                if not (actual and actual["recordar"]):
                    return {"ok": False, "motivo": f"{nombre} no tenía ningún recordatorio pendiente."}
                self._seguir_encargo(empresa, numero, ahora, recordar="")
                return {"ok": True}
            if motivo := self._por_que_no_escribirle(empresa, numero, nombre):
                return {"ok": False, "motivo": motivo}
            if (self._almacen.paciente_por_telefono(eid, numero) or {}).get("sin_recordatorios"):
                return {"ok": False, "motivo": f"{nombre} pidió no recibir recordatorios."}
            if malos := self._precios_que_no_dijo(empresa, numero, texto, dicho):
                return {"ok": False, "motivo": f"Ese recordatorio nombra un precio que no está en la lista ({', '.join(malos)})."}
            tarjeta = self._almacen.contacto_por_numero(eid, numero)
            if (tarjeta or {}).get("ultimo_de") not in ("bot", "negocio"):
                return {"ok": False, "motivo": f"Lo último lo escribió {nombre}, y todavía nadie le contestó. Primero hay que escribirle."
                        if (tarjeta or {}).get("ultimo_de") else f"Todavía nadie le escribió a {nombre}."}
            ultimo = self._ultimo_que_escribio(empresa, numero, tarjeta)
            if actual and not actual["contesto"] and actual.get("ultimo"):
                ultimo = datetime.fromisoformat(actual["ultimo"])
            cierra = ultimo + avisos.VENTANA if ultimo else ahora
            try:
                toca = encargos.cuando_recordar(ahora, horas, cierra, self._zona)
            except (TypeError, ValueError):
                return {"ok": False, "motivo": "Las horas van como un número."}
            if not toca:
                return {"ok": False, "motivo": f"Para esa hora ya pasaron 24 horas desde que {nombre} escribió, y WhatsApp no deja que el bot le escriba. Le puede "
                        "escribir ella con «Escribirle», desde su celular."}
            base = actual if actual and not actual["contesto"] else {
                "texto": "", "fecha": ahora.isoformat(), "id": "", "bot": False, "atiende": bool(actual and actual["atiende"]), "contesto": "", "ultimo": ultimo.isoformat() if ultimo else ""}
            encargo = {**base, "quien": quien, "recordar": toca.isoformat(), "recordatorio": texto, "recordado": ""}
            self._guardar_encargo(eid, numero, ahora, encargo)
        return {"ok": True, "recuerda": encargos.texto_de_recordar(encargo, self._zona)}

    def recordar_encargos(self, empresa: dict, ahora: datetime) -> int:
        """Lo corre la tarea de fondo: los recordatorios que ya tocan. Cada uno sale una sola vez."""
        eid, salieron = empresa["id"], 0
        if descanso.descansa(empresa) or not encargos.es_de_dia(ahora, self._zona):
            return 0
        for numero in [n for n, e in encargos.vigentes(empresa, ahora).items() if e["recordar"] and datetime.fromisoformat(e["recordar"]) <= ahora]:
            try:
                salieron += self._recordar_encargo(eid, numero, ahora)
            except Exception:
                log.exception("No se pudo recordarle a %s", ocultar_numero(numero))
        return salieron

    def _recordar_encargo(self, eid: int, numero: str, ahora: datetime) -> bool:
        with self._lock_de(eid, numero):
            empresa = self._almacen.empresa(eid)
            e, tarjeta = encargos.de(empresa, numero, ahora), self._almacen.contacto_por_numero(eid, numero) or {}
            if not e or not e["recordar"] or e["contesto"]:
                return False
            desde, paciente = datetime.fromisoformat(e["fecha"]), self._almacen.paciente_por_telefono(eid, numero) or {}
            resuelto = tarjeta.get("cerrado") and tarjeta["cerrado"] > desde  # ya la agendó, canceló o la quitó de Pendientes
            if resuelto or tarjeta.get("ultimo_de") == "cliente" or paciente.get("sin_recordatorios") or self._por_que_no_escribirle(empresa, numero, ""):
                self._seguir_encargo(empresa, numero, ahora, recordar="")
                return False
            if tarjeta.get("ultimo_de") == "negocio" and ahora - tarjeta["ultimo_contacto"] < encargos.RECIEN:
                return False  # ella le acaba de escribir: en la próxima vuelta
            self._seguir_encargo(empresa, numero, ahora, recordar="")  # antes de mandarlo: si se corta aquí, no sale dos veces
            nombre = paciente.get("nombre") or clientes.nombre_de(tarjeta)
            primero = avisos.primer_nombre(nombre) if nombre else ""
            texto = e["recordatorio"] or encargos.RECORDATORIO[reglas.trato(empresa)].format(nombre=f", {primero}" if primero else "")
            ultimo = datetime.fromisoformat(e["ultimo"]) if e.get("ultimo") else None
            envio, mandado = self._mandar_de_su_parte(empresa, numero, nombre, texto, ultimo, ahora)
            if not envio:
                self.notificar(empresa, f"No se pudo recordarle a {nombre or reglas.etiqueta_contacto(numero)}", "WhatsApp no dejó que tu bot le escriba. Escríbele tú desde tu celular.",
                               pendientes.ENLACE_PENDIENTES, [numero])
                return False
            self._anotar_lo_mandado(eid, numero, mandado, ahora)
            self._seguir_encargo(empresa, numero, ahora, recordado=ahora.isoformat(), atiende=True, id=envio.id)
            self._almacen.registrar_evento(eid, "aviso", f"...{numero[-4:]} no respondía y el bot le mandó el recordatorio que pidió {e['quien']}.", ahora)
        return True

    def bot_en_el_chat(self, empresa: dict, numero: str, nombre: str, sigue: bool, quien: str, ahora: datetime) -> dict:
        """Ella decide si con esa persona contesta el bot o ella. Callado de verdad: tampoco retoma a los minutos (BOT-RF-118)."""
        eid = empresa["id"]
        if motivo := sigue and self._por_que_no_escribirle(empresa, numero, nombre):
            return {"ok": False, "motivo": motivo}
        with self._lock_de(eid, numero):
            self._callar(eid, numero, ahora, not sigue)
            self._almacen.pausar(eid, numero, ahora if sigue else ahora + timedelta(days=reglas.DIAS_PACIENTE))
            empresa = self._almacen.empresa(eid)
            if not sigue:
                self._seguir_encargo(empresa, numero, ahora, atiende=False, recordar="")
                self.olvidar_pendiente(eid, numero, ahora)
                return {"ok": True, "nota": "Lo que escriba sale en Pendientes para que le conteste ella."}
            guardada = (self._almacen.contacto_por_numero(eid, numero) or {}).get("en_agenda")
            if not encargos.atiende(empresa, numero, ahora):
                self._guardar_encargo(eid, numero, ahora, {"texto": "", "fecha": ahora.isoformat(), "quien": quien, "id": "", "bot": False, "atiende": True, "contesto": ahora.isoformat(),
                                                           "recordar": "", "recordatorio": "", "recordado": "", "ultimo": ""})
        return {"ok": True, "nota": f"Está guardada en sus contactos: el bot le contesta por {encargos.VIGENCIA.days} días." if guardada else "Le contesta desde su próximo mensaje."}

    def como_esta_el_chat(self, empresa: dict, numero: str, ahora: datetime) -> dict:
        empresa = self._almacen.empresa(empresa["id"])
        ultimo = self._ultimo_que_escribio(empresa, numero, self._almacen.contacto_por_numero(empresa["id"], numero))
        puede = bool(ultimo and ahora - ultimo < avisos.VENTANA) 
        callado = reglas.esta_pausado(self._almacen.pausado_hasta(empresa["id"], numero), ahora)
        return {"el_bot_le_puede_escribir": puede or "no gratis: pasaron 24 horas desde su último mensaje. Con «escribirle» queda listo para que ella elija cómo mandarlo", "el_bot_le_contesta": not callado}

    def _contesto_el_encargo(self, empresa: dict, msg: MensajeEntrante, tarjeta: dict | None, ahora: datetime) -> None:
        """Contestó lo que ella mandó preguntar: le llega un aviso, una vez, y lo que dijo queda en «Mi bot». Si falla, la charla sigue igual."""
        e = encargos.de(empresa, msg.numero, ahora)
        if not e or e["contesto"]:
            return
        try:
            with self._lock_de(empresa["id"], "encargos"):  # si manda varios mensajes seguidos, avisa uno solo
                todos = self._almacen.empresa(empresa["id"]).get("encargos") or {}
                e = todos.get(msg.numero)
                if not e or e["contesto"]:
                    return
                self._almacen.actualizar_empresa(empresa["id"], {"encargos": {**todos, msg.numero: {**e, "contesto": ahora.isoformat(), "recordar": ""}}}, ahora)
            nombre = (self._almacen.paciente_por_telefono(empresa["id"], msg.numero) or {}).get("nombre") or clientes.nombre_de(tarjeta or {}) or reglas.etiqueta_contacto(msg.numero)
            sigue = e["atiende"] and msg.numero not in (empresa.get("callados") or [])
            self.notificar(empresa, f"{nombre} contestó", "Toca para ver qué dijo." + (" Tu bot le sigue respondiendo." if sigue else " Contéstale tú."),
                           pendientes.ENLACE_PENDIENTES, [msg.numero])
            que = {"audio": "con un audio", "image": "con una foto", "video": "con un video", "document": "con un archivo"}.get(msg.tipo, "")
            dicho = f": «{reglas.recortar(' '.join(msg.texto.split()), 400)}»" if msg.texto and not que else f" {que}." if que else "."
            self._anotar_en_la_app(empresa["id"], ahora, {"de": "bot", "texto": f"{nombre} contestó{dicho}", "personas": [{"numero": msg.numero, "nombre": nombre, "cita": None}]})
        except Exception:
            log.exception("No se pudo avisar que contestó %s", ocultar_numero(msg.numero))

    def _no_llego_el_encargo(self, empresa: dict, falla: FallaDeEntrega, ahora: datetime) -> None:
        """Meta avisó después que no lo entregó: ella ya leyó que se mandó, así que se le dice."""
        numero = next((n for n, e in encargos.vigentes(empresa, ahora).items() if e["id"] and e["id"] == falla.id), None)
        if not numero:
            return
        self._seguir_encargo(empresa, numero, ahora, recordar="", fallo=True)
        self._ya_hablo(empresa["id"], numero, None)
        if (tanda := tandas.de(empresa, ahora)) and any(m["numero"] == numero and m["estado"] in ("mandado", "saliendo") for m in tanda["mensajes"]):
            primera = not tanda.get("fallas")  # v3.52: si Meta rechaza toda la tanda, un solo aviso y no uno por persona
            self._cambiar_tanda(empresa["id"], tanda["id"], ahora, lambda t: t.update(fallas=[*(t.get("fallas") or []), numero]))
            if primera:
                self.notificar(empresa, "WhatsApp no entregó algunos mensajes", "En «Mi bot» está a quiénes, para que les escribas tú.", preguntas.ENLACE, [numero])
            return
        nombre = (self._almacen.paciente_por_telefono(empresa["id"], numero) or {}).get("nombre") or clientes.nombre_de(
            self._almacen.contacto_por_numero(empresa["id"], numero) or {}) or reglas.etiqueta_contacto(numero)
        self.notificar(empresa, f"No le llegó tu mensaje a {nombre}", "WhatsApp no lo entregó. Escríbele tú desde tu celular.", pendientes.ENLACE_PENDIENTES, [numero])

    def puede_oir(self, empresa: dict) -> bool:
        """Si el negocio tiene la clave para pasar la voz a texto."""
        return self._transcriptor_de(empresa) is not None

    def dictado(self, empresa: dict, datos: bytes, mime: str, ahora: datetime) -> str | None:
        """v3.46: lo que dijo la dueña en el micrófono de «Mi bot», con sus signos. «»: no se entendió. None: van demasiados en una hora.
        El audio no se guarda."""
        eid, transcriptor = empresa["id"], self._transcriptor_de(empresa)
        with self._guardia:
            ultimas = [m for m in self._dictados.get(eid, []) if ahora - m < timedelta(hours=1)]
            if len(ultimas) >= preguntas.POR_HORA_VOZ:
                return None
            self._dictados[eid] = [*ultimas, ahora]
        if not transcriptor or not datos:
            return ""
        try:
            pista = ordenes.pista(self._almacen, empresa, ahora)
            dicho = transcriptor.texto(datos, mime, modelo=audios.MODELO_FINO, pista=pista)[:preguntas.LARGO]
            return "" if ordenes.es_eco(dicho, pista) else dicho
        except Exception:
            log.exception("Falló un dictado de %s", empresa.get("slug"))
            return ""

    def _notificar_a_la_duena(self, empresa: dict, titulo: str, texto: str) -> int:
        """Solo a los celulares de la dueña: lo que ella pregunta no le suena a la asistente."""
        enlace = self._a_la_bandeja(empresa, titulo, texto, preguntas.ENLACE, privado=True)
        return notificaciones.avisar(self._almacen, self._notificador, empresa["id"], titulo, texto, enlace, rol="dueno")

    # ------------------------------------------------------------ aprender de la dueña (v3.7)
    def _anotar_aprendizaje(self, empresa: dict, eco: EcoDelNegocio, ahora: datetime) -> None:
        """Guarda la pregunta del cliente y lo que respondió la dueña a mano, para aprender después."""
        if len((eco.texto or "").strip()) < 12:
            return
        try:
            historial = self._almacen.historial(empresa["id"], eco.cliente)
        except Exception:
            return
        pregunta = next((m["content"] for m in reversed(historial) if m["role"] == "user"), "")
        if not pregunta:
            return
        # v3.8.4: si el bot había respondido algo antes, va también: así aprende de sus errores
        bot = next((m["content"] for m in reversed(historial) if m["role"] == "assistant"), "")
        nuevo = {"p": pregunta[:400], "r": eco.texto[:600], "f": ahora.isoformat()}
        if bot:
            nuevo["b"] = bot[:400]
        datos = aprendizaje.config_de(empresa)
        datos["pendientes"] = (datos["pendientes"] + [nuevo])[-aprendizaje.MAX_PENDIENTES:]
        self._almacen.actualizar_empresa(empresa["id"], {"aprendido": datos}, ahora)

    def aprender(self, empresa: dict, ahora: datetime, minimo: int = 3) -> int:
        """Lo corre la tarea de fondo: con las respuestas a mano de la dueña, Claude saca datos
        generales (precios, cómo trabaja, indicaciones) que pasan al manual. Devuelve cuántos sumó."""
        datos = aprendizaje.config_de(empresa)
        if len(datos["pendientes"]) < minimo:
            return 0
        sumados, quitados = self._aprender_de(empresa, datos["pendientes"], ahora)
        datos = aprendizaje.config_de(self._almacen.empresa(empresa["id"]))
        datos["pendientes"] = []
        self._almacen.actualizar_empresa(empresa["id"], {"aprendido": datos}, ahora)
        if sumados:
            self._almacen.registrar_evento(empresa["id"], "aprendido", f"El bot aprendió {sumados} dato(s) de las respuestas de "
                                           f"{empresa.get('dueno_nombre') or 'la dueña'}"
                                           + (f" (reemplazó {quitados} que ya no valían)" if quitados else "")
                                           + ". Se ven y se borran en el panel.", ahora)
        return sumados

    def _aprender_de(self, empresa: dict, pares: list[dict], ahora: datetime) -> tuple[int, int]:
        """Una pasada de Claude sobre `pares` (pregunta / respuesta a mano). Guarda y devuelve (sumados, quitados)."""
        datos = aprendizaje.config_de(self._almacen.empresa(empresa["id"]))
        visto = list(datos["datos"])
        respuesta = self._economica(empresa).responder(
            [{"role": "user", "content": aprendizaje.texto_para_aprender({"datos": visto, "pendientes": pares})}],
            extra_sistema=aprendizaje.SISTEMA.format(dueno=empresa.get("dueno_nombre") or "la dueña"))
        self._almacen.sumar_uso(empresa["id"], reglas.dia_local(ahora, self._zona), respuesta.entrada, respuesta.salida,
                                   getattr(respuesta, "costo", None))
        nuevos = aprendizaje.leer(respuesta.texto)
        quitar = aprendizaje.leer_quitar(respuesta.texto, visto) if nuevos else []
        datos = aprendizaje.config_de(self._almacen.empresa(empresa["id"]))  # por si se borró algo en el panel mientras tanto
        antes = len(datos["datos"])
        sumados = aprendizaje.sumar(datos, nuevos, ahora, quitar)
        self._almacen.actualizar_empresa(empresa["id"], {"aprendido": datos}, ahora)
        return sumados, max(0, antes + sumados - len(datos["datos"]))

    def reaprender(self, empresa: dict, ahora: datetime, por_tanda: int = 10) -> dict:
        """v3.20: vuelve a aprender de TODAS las respuestas a mano guardadas (recupera lo que borró el viejo límite de 40)."""
        eventos, chats = self._almacen.chats_con_respuestas_a_mano(empresa["id"])
        pausa = timedelta(hours=float(empresa.get("pausa_horas") or 12))
        pares = [p for p in aprendizaje.emparejar(eventos, chats, pausa)
                 if len((p["r"] or "").strip()) >= 12 and p["p"] and not p["r"].startswith("[")
                 and not self.es_privado(empresa, p["numero"])]
        sumados = quitados = 0
        for i in range(0, len(pares), por_tanda):
            tanda = [{k: v for k, v in p.items() if k in ("p", "r", "b") and v} for p in pares[i:i + por_tanda]]
            try:
                s_, q_ = self._aprender_de(empresa, tanda, ahora)
            except Exception:
                log.exception("Falló una tanda al reaprender de %s", empresa.get("slug"))
                continue
            sumados, quitados = sumados + s_, quitados + q_
        total = len(aprendizaje.config_de(self._almacen.empresa(empresa["id"]))["datos"])
        self._almacen.registrar_evento(empresa["id"], "aprendido", f"Repaso de las {len(pares)} respuestas a mano guardadas: "
                                       f"{sumados} dato(s) nuevos o recuperados"
                                       + (f", {quitados} reemplazados" if quitados else "") + f". Ahora sabe {total}.", ahora)
        return {"respuestas": len(pares), "sumados": sumados, "quitados": quitados, "total": total}

    def registrar_aviso_coexistencia(self, empresa: dict, aviso: dict, ahora: datetime) -> str:
        """Historial, contactos y avisos de la cuenta: quedan en la Actividad, sin guardar su contenido (D-42)."""
        eid = empresa["id"]
        campo = aviso.get("campo")
        if campo == "history":
            self._almacen.marcar_actividad(eid, "coexistencia_historial", ahora)
            if aviso.get("error") == coexistencia.ERROR_HISTORIAL_APAGADO:
                if self._almacen.es_nuevo(eid, "coex:historial:apagado", ahora):
                    self._almacen.registrar_evento(eid, "coexistencia", "Coexistencia: el negocio eligió no compartir el historial "
                                                   "de chats. El bot empieza sin él; los chats siguen en el celular.", ahora)
            elif aviso.get("error"):
                if self._almacen.es_nuevo(eid, f"coex:historial:error:{aviso['error']}", ahora):
                    self._almacen.registrar_evento(eid, "error", f"Coexistencia: Meta no pudo pasar el historial (código {aviso['error']}).", ahora)
            elif aviso.get("progreso") == 100 and self._almacen.es_nuevo(eid, f"coex:historial:{aviso.get('fase')}", ahora):
                fase = int(aviso.get("fase") or 0) + 1
                self._almacen.registrar_evento(eid, "coexistencia", f"Coexistencia: historial recibido (parte {fase} de 3).", ahora)
            return AVISO
        if campo == "smb_app_state_sync":
            self._almacen.marcar_actividad(eid, "coexistencia_contactos", ahora)
            if self._almacen.es_nuevo(eid, "coex:contactos", ahora):
                self._almacen.registrar_evento(eid, "coexistencia", "Coexistencia: Meta empezó a pasar los contactos del WhatsApp Business.", ahora)
            return AVISO
        if campo == "account_update":
            evento = aviso.get("evento", "")
            texto = coexistencia.texto_aviso_de_cuenta(evento, aviso.get("motivo", ""), aviso.get("quien", ""))
            config = coexistencia.config_de(empresa)
            if evento in ("PARTNER_REMOVED", "ACCOUNT_OFFBOARDED") and config["estado"] == "conectada":
                config["estado"] = "desconectada"
                self._almacen.actualizar_empresa(eid, {"coexistencia": config}, ahora)
            elif evento == "ACCOUNT_RECONNECTED" and config["estado"] == "desconectada":
                config["estado"] = "conectada"
                self._almacen.actualizar_empresa(eid, {"coexistencia": config}, ahora)
            grave = evento in ("PARTNER_REMOVED", "ACCOUNT_OFFBOARDED")
            self._almacen.registrar_evento(eid, "error" if grave else "coexistencia", texto, ahora)
            return AVISO
        return IGNORADO

    # ------------------------------------------------------------ tarjetas de clientes (v3.5)
    def _anotar_seguro(self, eid: int, numero: str, ahora: datetime, **kwargs) -> dict | None:
        """Las tarjetas nunca frenan la atención: si falla, queda en el log y se sigue."""
        try:
            return self._almacen.anotar_contacto(eid, numero, ahora, **kwargs)
        except Exception:
            log.exception("No se pudo anotar la tarjeta de %s (empresa %s)", ocultar_numero(numero), eid)
            return None

    def es_privado(self, empresa: dict, numero: str, tarjeta: dict | None = None) -> bool:
        """Familia, amigos, trabajadores o proveedores (lista de ignorados o tarjeta marcada a mano):
        el bot no les responde, no guarda lo que escriben ni aprende de esos chats (v3.7)."""
        if numero in reglas.lista_de_numeros(empresa.get("numeros_ignorados", "")):
            return True
        if tarjeta is None:
            try:
                tarjeta = self._almacen.contacto_por_numero(empresa["id"], numero)
            except Exception:
                tarjeta = None
        return bool(tarjeta and tarjeta.get("etapa_manual") and tarjeta.get("etapa") in clientes.ETAPAS_SIN_BOT)

    def _anotar_entrante(self, empresa: dict, msg: MensajeEntrante, ahora: datetime) -> dict | None:
        eid = empresa["id"]
        privado = self.es_privado(empresa, msg.numero)
        texto = "" if privado else (msg.texto or "")[:reglas.LARGO_LINEA]
        tarjeta = self._anotar_seguro(eid, msg.numero, ahora, fecha=ahora, de="cliente", nombre_perfil=msg.nombre, sumar=1,
                                      lineas_despues=[("cliente", texto)] if texto else None, por_clasificar=bool(texto))
        if tarjeta and privado and not tarjeta.get("etapa_manual") \
                and msg.numero in reglas.lista_de_numeros(empresa.get("numeros_ignorados", "")):
            # Un número de la lista de ignorados queda en «Familia y amigos» en Clientes
            tarjeta = self._almacen.actualizar_contacto(eid, tarjeta["id"], clientes.cambios_por_etapa_manual("familia"))
        return tarjeta

    def registrar_agenda(self, empresa: dict, contactos: list[dict], ahora: datetime) -> int:
        """Los contactos guardados en el celular del negocio: su nombre pasa a la tarjeta."""
        eid = empresa["id"]
        for c in contactos:
            self._almacen.agenda_contacto(eid, c["numero"], c.get("nombre", ""), c.get("accion") != "remove", ahora)
        return len(contactos)

    def registrar_historial(self, empresa: dict, chats: list[dict], ahora: datetime) -> int:
        """El historial de 6 meses de la coexistencia: una tarjeta por chat, con sus últimos mensajes."""
        eid = empresa["id"]
        nuevos = 0
        for chat in chats:
            clave = f"hist:{chat['numero']}:{int(chat['primero'].timestamp())}:{int(chat['ultimo'].timestamp())}:{chat['mensajes']}"
            if not self._almacen.es_nuevo(eid, clave, ahora):
                continue  # Meta reenvió el mismo pedazo
            self._almacen.anotar_contacto(eid, chat["numero"], ahora, fecha=chat["primero"], de=chat["ultimo_de"])
            self._almacen.anotar_contacto(eid, chat["numero"], ahora, fecha=chat["ultimo"], de=chat["ultimo_de"],
                                          sumar=chat["mensajes"], lineas_antes=chat["lineas"], por_clasificar=bool(chat["lineas"]))
            nuevos += 1
        return nuevos

    def clasificar_contacto(self, empresa: dict, contacto: dict, ahora: datetime) -> dict | None:
        """La IA lee los últimos mensajes y propone etapa, interés y resumen. Lo elegido a mano no se toca."""
        eid = empresa["id"]
        if not contacto.get("extracto"):
            return self._almacen.actualizar_contacto(eid, contacto["id"], {"por_clasificar": False})
        respuesta = self._clasificador(empresa).responder(
            [{"role": "user", "content": clientes.texto_para_clasificar(contacto)}],
            extra_sistema=clientes.CLASIFICADOR_SISTEMA.format(negocio=empresa.get("nombre", "")) if self._clasificador is self._asistente else "")
        self._almacen.sumar_uso(eid, reglas.dia_local(ahora, self._zona), respuesta.entrada, respuesta.salida,
                                   getattr(respuesta, "costo", None))
        datos = clientes.leer_clasificacion(respuesta.texto)
        cambios = {"por_clasificar": False, "clasificado": ahora}
        if datos:
            cambios.update(interes=datos["interes"] or contacto.get("interes", ""), resumen=datos["resumen"])
            if not contacto.get("etapa_manual"):
                cambios.update(etapa=datos["etapa"], sugerencia=datos["sugerencia"])
        return self._almacen.actualizar_contacto(eid, contacto["id"], cambios)

    def clasificar_pendientes(self, empresa: dict, ahora: datetime, maximo: int = 8) -> int:
        """Lo corre la tarea de fondo: ordena unas pocas tarjetas por vez (cuida el crédito)."""
        hechas = 0
        for contacto in self._almacen.contactos_por_clasificar(empresa["id"], maximo):
            try:
                self.clasificar_contacto(empresa, contacto, ahora)
                hechas += 1
            except Exception as e:
                log.warning("No se pudo clasificar una tarjeta de %s: %s", empresa.get("slug"), e.__class__.__name__)
                break  # sin crédito o sin conexión: se reintenta en la próxima vuelta
        return hechas

    # ------------------------------------------------------------------ descanso si Meta no entrega (v3.34)
    # Orden de los candados: primero el del chat y después el del descanso; nunca al revés.
    def _whatsapp_de(self, empresa: dict, numero: str, ahora: datetime):
        """El WhatsApp de la empresa; si puede descansar, además recuerda lo que se le manda a esta persona."""
        whatsapp = self._whatsapp(empresa)
        if not empresa.get("descansar") or not self._puede_descansar or reglas.canal_de(numero) != "whatsapp":
            return whatsapp

        def anotar(mandado, envio):
            reserva = reservas.reserva_activa(self._almacen, empresa["id"], numero, ahora) if reservas.activo(empresa) else None
            sin_pagar = [reserva["id"], reserva["inicio"].isoformat()] if reserva and reserva["estado"] == "pendiente_pago" else None
            return self._anotar_envio(empresa, numero, [*mandado, sin_pagar], envio, ahora)
        return descanso.Anotador(whatsapp, numero, anotar)

    def _anotar_envio(self, empresa: dict, numero: str, mandado: list, envio, ahora: datetime) -> bool:
        """Recuerda lo mandado por si Meta avisa después que no lo entregó. True si ya lo rechazó por falta de pago."""
        if envio.id:
            with self._guardia:
                self._mandados[(empresa["id"], envio.id)] = (numero, mandado)
                while len(self._mandados) > 300:
                    del self._mandados[next(iter(self._mandados))]
        elif not envio and envio.codigo == descanso.SIN_PAGO:
            self._empezar_descanso(empresa, numero, mandado, ahora)
            return True
        return False

    def _guardar_descanso(self, eid: int, d: dict, ahora: datetime) -> None:
        self._almacen.actualizar_empresa(eid, {"descanso": d}, ahora)

    def _empezar_descanso(self, empresa: dict, numero: str, mandado: list, ahora: datetime) -> None:
        """Meta no entregó esta respuesta por falta de pago: se guarda para mandarla después y el bot descansa."""
        eid = empresa["id"]
        with self._lock_de(eid, "descanso"):
            d = descanso.estado(self._almacen.empresa(eid))
            empieza, nuevo = not d["activo"], numero not in d["esperando"]
            espera = d["esperando"].setdefault(numero, descanso.nueva())
            espera["envios"] = [*espera["envios"], mandado]
            if numero not in d["rechazados"]:
                d["rechazados"].append(numero)
            if empieza:
                d.update(activo=True, desde=ahora.isoformat(), prueba=None)
            self._guardar_descanso(eid, d, ahora)
        if empieza:
            log.warning("[%s] Meta no entrega por falta de pago: el bot descansa", empresa.get("slug"))
            self._almacen.registrar_evento(eid, "error", "WhatsApp dejó de entregar las respuestas por falta de pago en Meta. El bot descansa "
                                           "para no gastar en Claude, prueba solo cada rato y vuelve cuando se entreguen. Falta poner la "
                                           f"tarjeta en {descanso.PAGOS}", ahora)
            if self._almacen.es_nuevo(eid, f"descanso:{reglas.dia_local(ahora, self._zona)}", ahora):
                self.notificar(None, f"{empresa.get('nombre')}: WhatsApp no entrega", "Falta el pago en Meta. El bot descansa hasta que se arregle.")
        if nuevo:
            self._avisar_que_espera(empresa, None, numero, ahora)

    def _avisar_que_espera(self, empresa: dict, tarjeta: dict | None, numero: str, ahora: datetime) -> None:
        self._almacen.registrar_evento(empresa["id"], "derivado", f"{reglas.etiqueta_contacto(numero)} espera respuesta y WhatsApp no la entrega "
                                       "por falta de pago: escríbele tú desde el celular.", ahora)
        self._notificar_paciente(empresa, tarjeta, numero, "espera respuesta")

    def _dejar_en_espera(self, empresa: dict, msg: MensajeEntrante, rafaga: dict, tarjeta: dict | None, ahora: datetime) -> bool:
        """True si el bot descansa: lo que escribió queda guardado para contestarlo después."""
        eid = empresa["id"]
        with self._lock_de(eid, "descanso"):
            fresca = self._almacen.empresa(eid)
            d = descanso.estado(fresca)
            if not descanso.descansa(fresca) or descanso.es_libre(d, msg.numero, self._almacen.historial(eid, msg.numero), bool(rafaga.get("retomado"))):
                return False
            nuevo = msg.numero not in d["esperando"]
            d["esperando"][msg.numero] = descanso.con_mensaje(d["esperando"].get(msg.numero), msg, rafaga)
            self._guardar_descanso(eid, d, ahora)
        if nuevo:
            self._avisar_que_espera(empresa, tarjeta, msg.numero, ahora)
        return True

    def _sacar_de_espera(self, eid: int, numero: str, ahora: datetime) -> dict | None:
        with self._lock_de(eid, "descanso"):
            d = descanso.estado(self._almacen.empresa(eid))
            espera = d["esperando"].pop(numero, None)
            if espera:
                self._guardar_descanso(eid, d, ahora)
            return espera

    def olvidar_espera(self, eid: int, numero: str, ahora: datetime) -> None:
        """Se borró el chat en el panel, o la dueña ya le escribió a mano: sale de la fila, y si después llega el
        rechazo de una respuesta vieja, tampoco vuelve."""
        with self._guardia:
            for clave in [k for k, (quien, _) in self._mandados.items() if k[0] == eid and quien == numero]:
                del self._mandados[clave]
        self._sacar_de_espera(eid, numero, ahora)

    def _se_le_puede_escribir(self, eid: int, numero: str, ahora: datetime) -> bool:
        ultimo = self._almacen.ultimo_del_cliente(eid, numero)
        return bool(ultimo) and ahora - ultimo < descanso.VENTANA

    def _lo_atiende_el_bot(self, empresa: dict, numero: str) -> bool:
        """Mientras esperaba, la dueña pudo marcarlo como familia o proveedor, o guardarlo en sus contactos."""
        tarjeta = self._almacen.contacto_por_numero(empresa["id"], numero) or {}
        if empresa.get("estado") == "revision" and numero != empresa.get("dueno_numero") and numero not in canales.config_de(empresa)["probadores"]:
            return False  # en prueba solo se le contesta al dueño y a los números marcados para probar
        return not (numero in reglas.lista_de_numeros(empresa.get("numeros_ignorados", ""))
                    or tarjeta.get("etapa_manual") and tarjeta.get("etapa") in clientes.ETAPAS_SIN_BOT
                    or tarjeta.get("en_agenda") and empresa.get("estado") != "revision" and not encargos.atiende(empresa, numero, self._reloj()))

    def _probar_entrega(self, eid: int, ahora: datetime) -> None:
        """Manda un saludo fijo a alguien que espera, o da por bueno el anterior si Meta no lo rechazó."""
        with self._lock_de(eid, "descanso"):
            empresa = self._almacen.empresa(eid)
            d = descanso.estado(empresa)
            if not descanso.descansa(empresa):
                return
            volvio = descanso.salio(d["prueba"], ahora)
            if not volvio:
                if not descanso.toca_probar(d["prueba"], ahora):
                    return
                numero = descanso.a_quien_probar(d, lambda n: self._lo_atiende_el_bot(empresa, n) and self._se_le_puede_escribir(eid, n, ahora))
                if not numero:
                    return
                envio = self._whatsapp(empresa).enviar_texto(numero, descanso.SALUDO[reglas.trato(empresa)])
                d["prueba"] = {"numero": numero, "id": envio.id, "fecha": ahora.isoformat(), "rechazada": not envio}
                self._guardar_descanso(eid, d, ahora)
        if volvio:
            self._terminar_descanso(eid, ahora)

    def _falla_en_descanso(self, empresa: dict, falla: FallaDeEntrega, ahora: datetime) -> bool:
        """True si la falla era del saludo de prueba o de una respuesta que Meta no entregó por falta de pago."""
        eid = empresa["id"]
        with self._lock_de(eid, "descanso"):
            d = descanso.estado(self._almacen.empresa(eid))
            if d["prueba"] and d["prueba"]["id"] == falla.id:
                d["prueba"]["rechazada"] = True
                self._guardar_descanso(eid, d, ahora)
                return True
        if falla.codigo != descanso.SIN_PAGO:
            return False
        with self._guardia:
            numero, mandado = self._mandados.pop((eid, falla.id), (None, None))
        if not numero:
            return False  # una plantilla o un aviso al equipo: se cobran siempre, no dicen nada de las respuestas
        self._empezar_descanso(empresa, numero, mandado, ahora)
        return True

    def registrar_entrega(self, empresa: dict, mensaje_id: str, ahora: datetime) -> None:
        """Meta avisó que un mensaje llegó: si era el saludo de prueba, el bot vuelve."""
        d = descanso.estado(empresa)
        if d["activo"] and d["prueba"] and d["prueba"]["id"] == mensaje_id:
            self._terminar_descanso(empresa["id"], ahora)

    def _terminar_descanso(self, eid: int, ahora: datetime) -> None:
        with self._lock_de(eid, "descanso"):
            d = descanso.estado(self._almacen.empresa(eid))
            if not d["activo"]:
                return
            d.update(activo=False, prueba=None, rechazados=[])
            self._guardar_descanso(eid, d, ahora)
        self._almacen.registrar_evento(eid, "aviso", "WhatsApp volvió a entregar: el bot terminó el descanso y contesta a "
                                       f"{len(d['esperando'])} persona(s) que esperaban.", ahora)
        self._ponerse_al_dia(eid, ahora)

    def revisar_descanso(self, empresa: dict, ahora: datetime) -> bool:
        """Lo corre la tarea de fondo. Devuelve si el bot sigue descansando."""
        eid = empresa["id"]
        if descanso.descansa(empresa):
            self._probar_entrega(eid, ahora)
            self._ponerse_al_dia(eid, ahora, solo_libres=True)
        elif descanso.estado(empresa)["esperando"]:  # se cortó a medias (por ejemplo, un reinicio)
            self._ponerse_al_dia(eid, ahora)
        return descanso.descansa(self._almacen.empresa(eid))

    def _repetir_envios(self, empresa: dict, numero: str, espera: dict, ahora: datetime) -> bool:
        """Lo que Claude ya había contestado y no llegó sale tal cual, sin volver a gastar. False: algo falló y vuelve a la fila."""
        eid, whatsapp = empresa["id"], self._whatsapp(empresa)
        for i, mandado in enumerate(espera["envios"]):
            metodo, args, opciones, reserva = mandado
            cita = self._almacen.cita(eid, reserva[0]) if reserva else None
            if not descanso.sigue_en_pie(reserva, cita, ahora):
                self._avisar_que_vencio(empresa, numero, espera, cita, whatsapp, ahora)
                continue
            envio = getattr(whatsapp, metodo)(numero, *args, **opciones)
            sin_pago = self._anotar_envio(empresa, numero, mandado, envio, ahora)  # si es por eso, ya volvió a la fila
            if envio:
                continue
            intentos = espera.get("intentos", 0) + (not sin_pago)
            if intentos >= descanso.INTENTOS:
                self._almacen.registrar_evento(eid, "derivado", f"No se pudo mandar una respuesta a {reglas.etiqueta_contacto(numero)}: "
                                               "escríbele tú desde el celular.", ahora)
                return True
            self._devolver_a_la_fila(eid, numero, {**espera, "envios": espera["envios"][i + sin_pago:], "intentos": intentos}, ahora)
            return False
        return True

    def _avisar_que_vencio(self, empresa: dict, numero: str, espera: dict, cita: dict | None, whatsapp, ahora: datetime) -> None:
        """Lo guardado hablaba de una reserva que ya no está en pie: no se manda, y se le dice una sola vez."""
        eid, primera = empresa["id"], not espera.get("nota")
        espera["nota"] = descanso.YA_NO_VALE
        if not primera or espera["msg"]:
            return  # Claude le contesta lo que preguntó, sabiendo que esa reserva ya no vale
        vencio = bool(cita and cita.get("reserva_vence") and cita["reserva_vence"] <= ahora)
        if vencio and cita["estado"] == "pendiente_pago":
            return  # la tarea que libera los horarios todavía no pasó: ella le avisa
        if vencio and cita["estado"] == "cancelada":
            r = reservas.resumen(cita, self._zona)
            texto = AVISO_VENCIDA[reglas.trato(empresa)].format(dia=r["dia"], hora=r["hora"], sede=r["sede"])
            envio = whatsapp.enviar_texto(numero, texto)
            if self._anotar_envio(empresa, numero, ["enviar_texto", [texto], {}, None], envio, ahora) or envio:
                self._almacen.agregar(eid, numero, "assistant", texto, ahora)
                return
        self._almacen.registrar_evento(eid, "derivado", f"La reserva de {reglas.etiqueta_contacto(numero)} cambió mientras WhatsApp no entregaba: "
                                       "escríbele tú desde el celular.", ahora)

    def _devolver_a_la_fila(self, eid: int, numero: str, espera: dict, ahora: datetime) -> None:
        with self._lock_de(eid, "descanso"):
            d = descanso.estado(self._almacen.empresa(eid))
            ya = d["esperando"].get(numero) or descanso.nueva()
            d["esperando"][numero] = {**espera, "envios": ya["envios"] + espera["envios"]}
            self._guardar_descanso(eid, d, ahora)

    def _ponerse_al_dia(self, eid: int, ahora: datetime, solo_libres: bool = False) -> None:
        """Contesta, uno por uno, a los que quedaron esperando. Si Meta vuelve a rechazar, los demás siguen en la fila.
        `solo_libres`: el bot todavía descansa, y contesta solo a los chats retomados que Meta no rechazó."""
        for numero in list(descanso.estado(self._almacen.empresa(eid))["esperando"]):
            with self._lock_de(eid, numero):
                empresa = self._almacen.empresa(eid)
                d = descanso.estado(empresa)
                if empresa.get("estado") not in ("activa", "revision") or descanso.descansa(empresa) and not solo_libres:
                    return
                if solo_libres and not (d["esperando"].get(numero, {}).get("retomado") and descanso.es_libre(d, numero, [], True)):
                    continue
                espera = self._sacar_de_espera(eid, numero, ahora)
                if not espera:
                    continue  # ya se le contestó
                if not self._lo_atiende_el_bot(empresa, numero):
                    continue
                if not self._se_le_puede_escribir(eid, numero, ahora):
                    self._almacen.registrar_evento(eid, "derivado", f"{reglas.etiqueta_contacto(numero)} quedó sin respuesta y ya pasaron 24 horas: "
                                                   "escríbele tú desde el celular.", ahora)
                    continue
                try:
                    if not self._repetir_envios(empresa, numero, espera, ahora):
                        continue
                    if espera["msg"] and not reglas.esta_pausado(self._almacen.pausado_hasta(eid, numero), ahora):
                        self._responder(empresa, MensajeEntrante(**espera["msg"]), espera, self._almacen.contacto_por_numero(eid, numero), "whatsapp", ahora)
                except Exception:
                    log.exception("[%s] no se pudo contestar a %s al volver del descanso", empresa.get("slug"), ocultar_numero(numero))

    def registrar_falla(self, empresa: dict, falla: FallaDeEntrega, ahora: datetime) -> str:
        """Meta avisó que no pudo entregar un mensaje del bot: queda en la Actividad con el motivo.

        Se registra en cualquier estado de la empresa (también en prueba), porque explica
        por qué un mensaje de prueba o un aviso al dueño no llegó.
        """
        eid = empresa["id"]
        if not self._almacen.es_nuevo(eid, f"falla:{falla.id}", ahora):
            return DUPLICADO
        if self._rescatar_aviso(empresa, falla, ahora):
            return AVISO_RESCATADO
        if empresa.get("descansar") and self._falla_en_descanso(empresa, falla, ahora):
            return DESCANSO
        self._no_llego_el_encargo(empresa, falla, ahora)
        self._almacen.registrar_evento(eid, "error", reglas.texto_de_falla(falla), ahora)
        return FALLA_REGISTRADA
