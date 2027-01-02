"""v3.28: enciende una sola vez, al publicar, lo que Hugo pidió para un negocio («enciéndelo tú de una vez», 27/12/2026).

Cada tanda se aplica una vez y queda anotada en la empresa (campo «encendidos»): si después se apaga algo en /panel,
no se vuelve a encender. Lo que ya estaba escrito a mano (qué sugerir, el enlace de Google, los cupos) no se pisa.
Los demás negocios no se tocan.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime

from . import avisos, coexistencia, pendientes, precios, reglas

log = logging.getLogger("bot.encendido")

SENTIRSE_UNICA = "59175013150"  # el WhatsApp público del negocio
TANDA = "v3.28"
SESIONES = "v3.29"  # después: preguntarle a la dueña sesiones y cobro
WEB = "v3.31"  # después: el calendario de reservas de la página web
DESCANSO = "v3.34"  # después: no gastar en Claude mientras WhatsApp no entrega
PREGUNTAS = "v3.35"  # después: la dueña le pregunta al bot por su agenda
CALLADOS = "v3.36"  # después: que nadie quede callado
MANDAR = "v3.39"  # después: mandar a la página web y reservar ahí
DOMINGO = "v3.40.1"  # después: los domingos, solo a pedido y pagando antes
DOMINGOS = ("Domingos: en el horario dice que no se atiende, y es así, salvo que la persona lo pida y pague antes con el QR. No lo ofrezcas tú. Si pide un domingo, "
            "dile que ese día es solo a pedido y con pago por adelantado; si acepta, anota su pedido con el día y la hora que quiere y mándale el QR. "
            "No confirmes la cita ni prometas la hora: la doctora le confirma por este chat. En la página no salen los domingos.")
DIAS = "v3.39.1"  # después: los días de cada consultorio, dichos por Hugo el 28/12/2026
SIEMPRE = "v3.40"  # después: seguir también con pacientes y con los chats que pasó a la dueña
APP = "v3.45"  # después: la app con sus colores, y hablarle a la dueña por ahí
ORDENES = "v3.46"  # después: «Mi bot» hace lo que la dueña le cuenta
COLORES = {"activa": True, "fondo": "#3a2a22", "acento": "#e9822a", "letras": "elegante", "logo": "sentirse-unica"}  # los de sentirse-unica.com
CHAT = "v3.47"  # después: agendar por el chat a quien no se registra en la página (Hugo, 31/12/2026)
VECINO = "v3.49"  # después: avisar que el 13 C no es Sentirse Única (Hugo, 31/12/2026)
AVISO_13C = ("⚠️ No te confundas: Sentirse Única está solo en el 13 B. En el 13 C hay otro consultorio que no es nuestro ni tiene relación "
             "con la Dra. Giovanna Daza. Si te quieren atender ahí, no es con nosotras: escríbenos por este chat.")
INSTRUCCION_13C = ("Top Center (Av. Beni): Sentirse Única está solo en el piso 13, consultorio 13 B. En el 13 C hay otro consultorio que no es de Sentirse Única "
                   "ni tiene relación con la doctora. El mensaje de la ubicación ya lo avisa; si das esa dirección tú, avísalo también. Si preguntan por el 13 C "
                   "o dicen que los atendieron ahí, acláralo con amabilidad y ofréceles su cita en el 13 B. No opines de ese lugar: ni de su calidad, ni de sus "
                   "permisos, ni de quienes trabajan ahí.")
FICHA = "v3.49.1"  # después: el enlace de la ficha de Google Maps de Top Center (Hugo, 31/12/2026). INCOR y CIES, cuando Google las muestre
MAPA_TOP_CENTER = "https://www.google.com/maps?cid=12031081856242884629"
FINDE = "v3.50"  # después: sábado y domingo solo a pedido y pagados, y cada consultorio en sus días (Hugo, 02/01/2027)
FINES_DE_SEMANA = ("Sábados y domingos: no hay horario fijo. Se atiende solo a pedido, solo en Top Center y con la reserva pagada antes con el QR. No los ofrezcas tú. Si la persona "
                   "pide uno de esos días, dile que es solo a pedido y con pago por adelantado; si acepta, anota su pedido con pedir_cita, con el día y la hora que quiere, y mándale "
                   "el QR. No confirmes la cita ni prometas la hora: recién queda cuando llega el pago y la doctora le confirma por este chat. En la página no salen esos días. "
                   "INCOR y CIES atienden solo lunes, miércoles y viernes: nunca ofrezcas ni anotes otro día ahí, aunque lo pidan o paguen.")
EN_TOP_CENTER = "lunes a viernes de 18:30 a 22:00; sábado y domingo solo a pedido y con la reserva pagada"
RETOMAR_MIN = 10
CONFIRMA = "Top Center"  # donde la reserva de la web queda agendada sola
PARTES = """Todos los tratamientos: /tratamientos
Fisioterapia y piso pélvico, fisioterapia, piso pélvico, incontinencia, orina, próstata, láser vaginal, rehabilitación, lesión, ozono, ozonoterapia: /fisioterapia
Faciales, facial, bótox, botox, ácido hialurónico, hilos, ojeras, arrugas, manchas, acné, rosácea, peeling, limpieza facial, limpieza profunda, verrugas: /faciales
Corporales y peso, corporal, tirse, bajar de peso, adelgazar, grasa, reductor, glúteos, drenaje, queloides, radiofrecuencia: /corporales
Consultorios, consultorio: /consultorios"""
SOLO_AUTOMATICAS = "v3.36.2"  # una vez: contestarle a quien solo recibió la respuesta automática
PAGINA = "https://sentirse-unica.com"
FERIADOS = ["01-01", "12-25"]  # los que la web ya publica como cerrados
CUPOS = 6
CERRADO = "06-25"
SUGERIR_ANTES = ("Tratamientos faciales a quien pregunta por su piel, su rostro, arrugas, manchas o verse mejor: limpieza facial profunda, "
                 "peeling, bótox, hilos tensores o bioestimuladores de colágeno, el que mejor combine con lo que cuenta. "
                 "La doctora la evalúa primero y le dice cuál le conviene.")
SUGERIR = """Tratamientos faciales, a quien pregunta por su piel, su rostro o verse mejor. Elige según lo que contó:
- Bótox (arrugas de frente, entrecejo o patas de gallo): combina con ácido hialurónico, que repone volumen en labios y surcos.
- Ácido hialurónico o labios: combina con bótox, que suaviza las arrugas de la parte de arriba del rostro.
- Hilos tensores o flacidez: combina con bioestimuladores de colágeno, que mejoran la calidad de la piel de a poco.
- Peeling, manchas o marcas de acné: combina con una limpieza facial profunda, que deja la piel lista.
- Limpieza facial: si además le preocupan las manchas o la textura, combina con peeling químico.
- Ojeras: según el tipo se tratan con relleno o con otras técnicas; la doctora lo ve en la valoración.
No digas que se hacen el mismo día: algunos necesitan días de separación, y qué conviene y en qué orden lo decide la doctora al evaluarla."""
CARO = "v3.38"  # después: contestar «está caro» y no decir precios fuera de la lista
# De la página web de la doctora (28/12/2026). Sin precios: esos salen solo de la lista del panel.
INCLUYE = """- Piso pélvico: la primera visita trae la evaluación y una primera sesión. En la silla electromagnética se sienta vestida y no duele; dura de 15 a 20 minutos.
- Después de una cirugía de próstata: sesiones cortas en la silla, vestido, con seguimiento de la doctora.
- Tirse: evaluación médica para ver si es apta, aplicación en el consultorio, orientación alimentaria y seguimiento de la doctora.
- Bótox: la doctora evalúa el rostro para ver cuánto necesita y que se vea natural. El efecto suele durar de 4 a 6 meses.
- Ácido hialurónico y labios: la doctora busca un resultado armónico, en labios, surcos o pómulos.
- Relleno de ojeras: antes confirma si ese tipo de ojera se trata con relleno.
- Hilos tensores: levantan sin cirugía y siguen estimulando colágeno.
- Rejuvenecimiento facial: un plan completo que combina las técnicas que esa piel necesita.
- Limpieza facial profunda: extracción de impurezas, vapor de ozono, alta frecuencia y mascarilla hidratante.
- Ozonoterapia: aplicaciones de 10 a 15 minutos; la doctora define cuántas hacen falta.
- Reducción de grasa: se trabaja por zonas; la doctora dice cuántas sesiones."""


def _numero_sirve(empresa: dict) -> bool:
    """Si hay a quién escribirle: el número de la dueña, y que no sea el del propio negocio."""
    del_negocio = {reglas.normalizar_numero(str(n or "")) for n in (empresa.get("whatsapp_redes"), coexistencia.config_de(empresa).get("numero"))}
    numero = pendientes.numero_de_la_duena(empresa)
    return bool(numero) and numero not in del_negocio


def encender(almacen, ahora: datetime) -> list[int]:
    """Los ids de los negocios a los que se les encendió algo ahora."""
    hechos = _primera_tanda(almacen, ahora)
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or SESIONES in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), SESIONES],
                                             "recordatorios": {**(e.get("recordatorios") or {}), "sesiones": True}}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "Se encendió la pregunta de sesiones y cobro después de cada cita, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: sesiones=%s", SESIONES, e["id"], pendientes.config(almacen.empresa(e["id"]))["sesiones"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or WEB in (e.get("encendidos") or []):
            continue
        agenda = e.get("agenda") or {}
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), WEB], "web_url": e.get("web_url") or PAGINA,
                                             "agenda": {**agenda, "cerrados": sorted({*(agenda.get("cerrados") or []), *FERIADOS})}}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "La página web ya puede mostrar las horas libres de la agenda, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: horario=%s", WEB, e["id"],
                 [(t.get("dia"), t.get("desde"), t.get("hasta"), t.get("sede")) for t in agenda.get("turnos") or []])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or DESCANSO in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), DESCANSO], "descansar": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "Si WhatsApp no entrega por falta de pago, el bot descansa y no gasta en Claude, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", DESCANSO, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or PREGUNTAS in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), PREGUNTAS], "preguntas_duena": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "La dueña ya puede preguntarle al bot por su agenda, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: celulares=%s", PREGUNTAS, e["id"],
                 [(almacen.usuario(s["usuario_id"]) or {}).get("rol") for s in almacen.suscripciones(e["id"])])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or CALLADOS in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), CALLADOS], "automaticas": True,
                                             "retomar_min": RETOMAR_MIN, "rescatar": True, "mapa_siempre": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya no se calla por las respuestas automáticas, y si contestan a mano y nadie sigue, "
                                 f"contesta a los {RETOMAR_MIN} minutos. Ningún consultorio va sin su Google Maps, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", CALLADOS, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or SOLO_AUTOMATICAS in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), SOLO_AUTOMATICAS], "rescatar_automaticas": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot les escribe a quienes hoy solo recibieron la respuesta automática, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", SOLO_AUTOMATICAS, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or CARO in (e.get("encendidos") or []):
            continue
        sugerir = e.get("sugerir") or ""
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), CARO], "vender_mejor": True, "cuidar_precios": True,
                                             "incluye": e.get("incluye") or INCLUYE,
                                             "sugerir": SUGERIR if sugerir == SUGERIR_ANTES else sugerir}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya sabe contestar «está caro» y no manda precios que no estén en la lista, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: montos_en_la_lista=%s", CARO, e["id"], len(precios.de_la_empresa(e)))
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or MANDAR in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), MANDAR], "web_url": e.get("web_url") or PAGINA,
                                             "web_sugerir": True, "web_reservar": True, "web_confirma": e.get("web_confirma") or CONFIRMA, "web_partes": e.get("web_partes") or PARTES}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya manda a la página web a quien pregunta por precios, tratamientos o reservas, y lo que reservan ahí entra directo a la agenda, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", MANDAR, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or DIAS in (e.get("encendidos") or []):
            continue
        agenda = e.get("agenda") or {}
        turnos = con_los_dias(agenda.get("turnos") or [])
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), DIAS], **({"agenda": {**agenda, "turnos": turnos}} if turnos else {})}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "La agenda ya tiene Top Center de lunes a sábado y CIES los lunes, miércoles y viernes, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: horario=%s", DIAS, e["id"], [(t.get("dia"), t.get("desde"), t.get("hasta"), t.get("sede")) for t in turnos])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or SIEMPRE in (e.get("encendidos") or []):
            continue
        minutos = e.get("retomar_min") or RETOMAR_MIN
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), SIEMPRE], "retomar_siempre": True,
                                             "retomar_min": minutos, "rescatar": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", f"Si nadie contesta en {minutos} minutos, el bot sigue también con las pacientes y con los chats "
                                 "que le pasó a la doctora, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", SIEMPRE, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or DOMINGO in (e.get("encendidos") or []):
            continue
        extra = (e.get("instrucciones_extra") or "").strip()
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), DOMINGO],
                                             "instrucciones_extra": f"{extra}\n\n{DOMINGOS}".strip()}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya sabe que los domingos son solo a pedido y con pago por adelantado, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", DOMINGO, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or APP in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), APP], "marca": e.get("marca") or COLORES,
                                             "recordatorios": {**(e.get("recordatorios") or {}), "por_app": True}}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El panel ya tiene los colores del negocio, y a la dueña el bot le habla por la app si tiene las notificaciones activadas, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", APP, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or ORDENES in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), ORDENES], "ordenes_duena": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "«Mi bot» ya hace lo que la dueña le pide o le cuenta: agenda, cancela y anota quién vino, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s: micrófono=%s", ORDENES, e["id"], bool(e.get("groq_key_cif")))
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or CHAT in (e.get("encendidos") or []):
            continue
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), CHAT], "agendar_chat": True}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya agenda por el chat, y a los 5 minutos le pregunta a quien no reservó en la página, a pedido del administrador.", ahora)
        log.info("Encendido %s en la empresa %s", CHAT, e["id"])
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or VECINO in (e.get("encendidos") or []):
            continue
        extra = (e.get("instrucciones_extra") or "").strip()
        info = con_el_aviso(e.get("sedes_info") or "", "top center", AVISO_13C)
        puesto = any(s["aviso"] for s in avisos.leer_sedes(info))
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), VECINO], "sedes_info": info,
                                             "instrucciones_extra": f"{extra}\n\n{INSTRUCCION_13C}".strip()}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya avisa que el 13 C de Top Center no es Sentirse Única, a pedido del administrador."
                                 + ("" if puesto else " Falta ponerlo en la sede: no se encontró Top Center en «Cómo llegar»."), ahora)
        log.info("Encendido %s en la empresa %s: aviso_en_la_sede=%s", VECINO, e["id"], puesto)
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or FICHA in (e.get("encendidos") or []):
            continue
        cambios = con_el_mapa(e, "top center", MAPA_TOP_CENTER)
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), FICHA], **cambios}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "El bot ya manda la ficha de Google Maps de Top Center, a pedido del administrador." if cambios
                                 else "No se cambió el mapa de Top Center: no se encontró en «Cómo llegar».", ahora)
        log.info("Encendido %s en la empresa %s: cambiado_en=%s", FICHA, e["id"], sorted(cambios))
        hechos.append(e["id"])
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or FINDE in (e.get("encendidos") or []):
            continue
        cambios, quitados = con_fin_de_semana_a_pedido(e)
        almacen.actualizar_empresa(e["id"], {"encendidos": [*(e.get("encendidos") or []), FINDE], **cambios}, ahora)
        almacen.registrar_evento(e["id"], "aviso", "Sábado y domingo quedan solo a pedido y con la reserva pagada, e INCOR y CIES solo en sus días, a pedido del administrador."
                                 + (f" Se borraron {len(quitados)} cosas aprendidas que ofrecían el sábado." if quitados else ""), ahora)
        for texto in quitados:  # queda en el registro por si hay que volver a ponerla
            log.info("Encendido %s en la empresa %s: ya no vale «%s»", FINDE, e["id"], texto)
        log.info("Encendido %s en la empresa %s: cambiado_en=%s horario=%s", FINDE, e["id"], sorted(cambios),
                 [(t.get("dia"), t.get("sede")) for t in (cambios.get("agenda") or {}).get("turnos") or []])
        hechos.append(e["id"])
    return sorted(set(hechos))


def con_fin_de_semana_a_pedido(empresa: dict) -> tuple[dict, list[str]]:
    """(los campos que cambian, lo aprendido que ya no vale). Top Center deja de tener sábado y domingo fijos, y los textos dicen lo mismo."""
    cambios, agenda = {}, empresa.get("agenda") or {}
    turnos = agenda.get("turnos") or []
    top = next((t["sede"] for t in turnos if "top center" in str(t.get("sede") or "").casefold()), "")
    if top:
        cambios["agenda"] = {**agenda, "turnos": [t for t in turnos if t.get("dia") not in (5, 6)], "a_pedido": {top: [5, 6]}}
    extra = (empresa.get("instrucciones_extra") or "").replace(DOMINGOS, "").replace(" Recuerda que el sábado también atiende en Top Center de 18:30 a 22:00.", "")
    cambios["instrucciones_extra"] = f"{re.sub(chr(10) + '{3,}', chr(10) * 2, extra).strip()}\n\n{FINES_DE_SEMANA}".strip()
    info = empresa.get("info") or {}
    nueva = {k: v.replace("lunes, miércoles, viernes y sábado de 18:30 a 22:00", EN_TOP_CENTER) if isinstance(v, str) else v for k, v in info.items()}
    if nueva != info:
        cambios["info"] = nueva
    aprendido = empresa.get("aprendido") or {}
    viejos = [d for d in aprendido.get("datos") or [] if re.search(r"s[áa]bado", str(d.get("texto") or ""), re.I)]
    if viejos:
        cambios["aprendido"] = {**aprendido, "datos": [d for d in aprendido["datos"] if d not in viejos]}
    return cambios, [d["texto"] for d in viejos]


def con_el_aviso(sedes_info: str, clave: str, aviso: str) -> str:
    """Pone el aviso (la sexta parte de la línea) en la sede que tiene ese nombre, si no tenía uno. Lo demás queda igual."""
    lineas = []
    for linea in sedes_info.splitlines():
        partes = [p.strip() for p in linea.split("|")]
        if not linea.lstrip().startswith("#") and clave in " ".join(partes[:2]).casefold():
            partes += [""] * (6 - len(partes))
            partes[5] = partes[5] or aviso
            linea = " | ".join(partes)
        lineas.append(linea)
    return "\n".join(lineas)


def con_el_mapa(empresa: dict, clave: str, mapa: str) -> dict:
    """Los campos que cambian al poner otro enlace de Maps en esa sede. El anterior se cambia también donde esté escrito:
    si quedara en el manual, saldrían los dos."""
    lineas, viejos = [], set()
    for linea in (empresa.get("sedes_info") or "").splitlines():
        partes = [p.strip() for p in linea.split("|")]
        if not linea.lstrip().startswith("#") and clave in " ".join(partes[:2]).casefold():
            partes += [""] * (5 - len(partes))
            viejos.add(partes[4])
            partes[4] = mapa
            linea = " | ".join(partes)
        lineas.append(linea)
    if not viejos:
        return {}
    viejos = {v for v in viejos if v.startswith("https://") and v != mapa}

    def nuevo(valor):
        if isinstance(valor, dict):
            return {k: nuevo(v) for k, v in valor.items()}
        if isinstance(valor, str):
            for v in viejos:
                valor = valor.replace(v, mapa)
        return valor

    cambios = {"sedes_info": "\n".join(lineas)}
    for campo in ("info", "instrucciones_extra", "respuestas_rapidas", "cobro"):
        if empresa.get(campo) and nuevo(empresa[campo]) != empresa[campo]:
            cambios[campo] = nuevo(empresa[campo])
    return cambios


def con_los_dias(turnos: list[dict]) -> list[dict]:
    """Solo agrega lo que falta: Top Center de lunes a sábado, con las horas que ya tiene, y CIES lunes, miércoles y viernes de 08:00 a 10:00."""
    de = lambda clave: [t for t in turnos if clave in str(t.get("sede") or "").casefold()]  # noqa: E731
    top = de("top center")
    if not top:
        return turnos  # no es el horario que conocemos: no se toca
    nuevos = [{**top[0], "dia": d} for d in range(6) if d not in {t["dia"] for t in top}]
    if not de("cies"):
        nuevos += [{"dia": d, "desde": "08:00", "hasta": "10:00", "sede": "CIES"} for d in (0, 2, 4)]
    return sorted([*turnos, *nuevos], key=lambda t: (t["dia"], t["desde"]))


def _primera_tanda(almacen, ahora: datetime) -> list[int]:
    hechos = []
    for e in almacen.empresas():
        if reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) != SENTIRSE_UNICA or TANDA in (e.get("encendidos") or []):
            continue
        automatico = _numero_sirve(e)
        agenda = e.get("agenda") or {}
        almacen.actualizar_empresa(e["id"], {
            "encendidos": [*(e.get("encendidos") or []), TANDA],
            "recordatorios": {**(e.get("recordatorios") or {}), "activo": True, "automatico": automatico},
            "avisos": {**(e.get("avisos") or {}), "activo": True},
            "mensajes_cortos": True, "ubicacion_boton": True, "asistente_sin_dinero": True,
            "sugerir": e.get("sugerir") or SUGERIR,
            "agenda": {**agenda, "cupos": max(CUPOS, int(agenda.get("cupos") or 1)), "cerrados": sorted({*(agenda.get("cerrados") or []), CERRADO})},
        }, ahora)
        almacen.registrar_evento(e["id"], "aviso", "Se encendió lo de la v3.28 a pedido del administrador: " + (
            "encuesta y todo automático, " if automatico else "(falta el WhatsApp personal de la dueña para «Todo automático») ")
            + "mensajes cortos, ubicación con mapa, 6 pacientes por horario, 25/06 cerrado y asistente sin dinero.", ahora)
        estados = (e.get("avisos_plantillas") or {}).get("estados") or {}
        log.info("Encendido %s en la empresa %s: automatico=%s avisos_antes=%s plantillas_encendidas=%s sedes_con_mapa=%s turnos=%s plantillas=%s",
                 TANDA, e["id"], automatico, bool((e.get("avisos") or {}).get("activo")), bool((e.get("avisos") or {}).get("plantillas")),
                 len(avisos.con_mapa(e)), len(agenda.get("turnos") or []), estados)
        hechos.append(e["id"])
    return hechos
