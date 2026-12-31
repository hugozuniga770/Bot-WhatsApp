"""Tareas de fondo que dejan dormir a la base, y aviso cuando Neon está por agotar sus horas gratis (v3.21).

Neon (plan gratis) da 100 horas de cómputo por proyecto al mes y apaga la base a los 5 minutos sin
consultas. Desde la v3.16 el bot consultaba la base cada minuto (avisos de cita) y cada 5 minutos
(reservas), así que la base nunca dormía: el 17/12/2026 se agotaron las 100 horas y el bot dejó de
responder (C-47). Ahora todas las tareas corren juntas cada 15 minutos (MINUTOS_TAREAS), y una vez
al día se lee en la API de Neon cuántas horas van: desde 95 (AVISO_NEON_HORAS) se le avisa a Hugo
por WhatsApp (AVISO_NEON_NUMERO), una vez por día, para pasar los datos a un proyecto nuevo.
"""
import logging
import os
import time
from calendar import monthrange
from datetime import datetime, timedelta, timezone

import requests

from . import avisos, reglas

log = logging.getLogger(__name__)

API_NEON = "https://console.neon.tech/api/v2/projects/{}"
MINUTOS_TAREAS = 15
HORAS_AVISO = 95.0
CADA_CUANTO_NEON = timedelta(hours=6)
TEXTO_NEON = ("la base de datos del bot (Neon, proyecto {proyecto}) ya usó {horas:.0f} de sus 100 horas gratis de este "
              "mes. Al llegar a 100 se apaga y el bot deja de responder: hay que pasar los datos a un proyecto nuevo.")

RENDER_GRATIS = 750.0          # horas al mes, para todos los servicios gratis de la cuenta juntos
RENDER_AVISO = 700.0
OTROS_HORAS_DIA = 2.5          # en diciembre de 2026 los otros dos servicios gastaron cerca de 1,6 por día
DIAS_PARA_CALCULAR = 5         # antes, el cálculo de fin de mes sale muy variable
MINIMO_POR_ARRANQUE = 17 * 60  # segundos: 15 minutos sin visitas más el arranque
TEXTO_RENDER = ("los servicios de Render ya usaron unas {horas:.0f} de sus 750 horas gratis y recién es día {dia}: a este "
                "ritmo se apagan antes de fin de mes. Mira el número exacto en dashboard.render.com/billing y pide que el "
                "bot duerma más horas (DORMIR).")


def minutos_tareas(entorno=None) -> int:
    """Cada cuántos minutos corren las tareas de fondo (como mínimo 1)."""
    entorno = os.environ if entorno is None else entorno
    try:
        return max(1, int(entorno.get("MINUTOS_TAREAS", "") or MINUTOS_TAREAS))
    except ValueError:
        return MINUTOS_TAREAS


def numero_tecnico(entorno=None) -> str:
    """El WhatsApp de quien administra el bot: avisos técnicos y solicitudes de los negocios."""
    entorno = os.environ if entorno is None else entorno
    return reglas.normalizar_numero(entorno.get("AVISO_NEON_NUMERO", ""))


def horas_neon(api_key: str, proyecto: str, get=requests.get) -> tuple[float, str] | None:
    """(horas de cómputo del periodo, inicio del periodo) según la API de Neon, o None si no respondió."""
    try:
        r = get(API_NEON.format(proyecto), headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
                timeout=20)
    except requests.RequestException as e:
        log.warning("No se pudo consultar Neon: %s", e.__class__.__name__)
        return None
    if r.status_code != 200:
        log.warning("Neon respondió %s al pedir el uso del proyecto", r.status_code)
        return None
    p = (r.json() or {}).get("project") or {}
    return float(p.get("compute_time_seconds") or 0) / 3600, str(p.get("consumption_period_start") or "")


class VigilanteNeon:
    """Lee el uso de Neon cada 6 horas y avisa por WhatsApp desde el umbral (una vez por día)."""

    def __init__(self, entorno=None, get=requests.get):
        entorno = os.environ if entorno is None else entorno
        self.clave = entorno.get("NEON_API_KEY", "").strip()
        self.proyecto = entorno.get("NEON_PROYECTO", "").strip()
        self.numero = numero_tecnico(entorno)
        try:
            self.umbral = float(entorno.get("AVISO_NEON_HORAS", "") or HORAS_AVISO)
        except ValueError:
            self.umbral = HORAS_AVISO
        self._get = get
        self._ultima: datetime | None = None

    @property
    def activo(self) -> bool:
        return bool(self.clave and self.proyecto and self.numero)

    def revisar(self, contexto, ahora: datetime) -> str:
        """Devuelve qué pasó: apagado, espera, sin datos, bien, sin empresa, ya avisado, avisado o no se pudo."""
        if not self.activo:
            return "apagado"
        if self._ultima and ahora - self._ultima < CADA_CUANTO_NEON:
            return "espera"
        self._ultima = ahora
        leido = horas_neon(self.clave, self.proyecto, self._get)
        if leido is None:
            return "sin datos"
        horas, periodo = leido
        log.info("Neon: %.1f horas de cómputo en este periodo (aviso desde %.0f)", horas, self.umbral)
        if horas < self.umbral:
            return "bien"
        return avisar(contexto, ahora, f"aviso-neon:{self.proyecto}", TEXTO_NEON.format(proyecto=self.proyecto, horas=horas),
                      self.numero)


def avisar(contexto, ahora: datetime, clave: str, texto: str, numero: str) -> str:
    """Manda un aviso técnico a Hugo, como mucho una vez por día y por clave.

    Sale por el WhatsApp de una empresa activa: el aviso no lleva datos de ningún cliente."""
    empresa = next((e for e in contexto.almacen.empresas() if e.get("estado") == "activa"), None)
    if not empresa:
        log.error("No hay empresa activa para mandar el aviso técnico: %s", texto)
        return "sin empresa"
    dia = reglas.dia_local(ahora, contexto.servicios.zona_horaria)
    if not contexto.almacen.es_nuevo(empresa["id"], f"{clave}:{dia}", ahora):
        return "ya avisado"
    whatsapp = contexto.servicios.whatsapp_de(empresa)
    envio = whatsapp.enviar_texto(numero, f"⚠️ Aviso técnico: {texto[:1].upper()}{texto[1:]}")
    if not envio and envio.codigo == 131047:
        # Fuera de las 24 horas Meta solo deja mandar plantillas aprobadas
        estados = (empresa.get("avisos_plantillas") or {}).get("estados") or {}
        if plantilla := avisos.plantilla_aprobada("tecnico", estados):
            envio = whatsapp.enviar_plantilla(numero, plantilla, "es", ["Hugo", avisos.limpiar_parametro(texto)])
    if not envio:
        log.error("No se pudo mandar el aviso técnico (código %s): si no le escribió al número del negocio en "
                  "24 horas, hace falta la plantilla %s aprobada", envio.codigo, avisos.PLANTILLAS["tecnico"]["nombre"])
        return "no se pudo"
    return "avisado"


class VigilanteRender:
    """v3.44 (C-76): cuenta cuánto está despierto el bot y avisa si las horas gratis de Render no alcanzan.

    Render no da ese número en su API, así que el bot cuenta lo suyo y suma lo que suelen gastar los otros
    servicios de la cuenta (RENDER_OTROS_HORAS_DIA). Cada arranque cuesta por lo menos MINIMO: Render no
    duerme un servicio antes de 15 minutos. El mes de Render se cuenta aquí en UTC."""

    def __init__(self, entorno=None, reloj=time.monotonic):
        entorno = os.environ if entorno is None else entorno
        self.numero = numero_tecnico(entorno)
        self.activo = bool(entorno.get("RENDER") and self.numero and entorno.get("MANTENER_DESPIERTO", "1") != "0")
        try:
            self.otros = float(entorno.get("RENDER_OTROS_HORAS_DIA", "") or OTROS_HORAS_DIA)
        except ValueError:
            self.otros = OTROS_HORAS_DIA
        self._reloj = reloj
        self._inicio = reloj()
        self._anotado = 0

    def revisar(self, contexto, ahora: datetime) -> str:
        """Devuelve qué pasó: apagado, bien o lo que diga `avisar`."""
        if not self.activo:
            return "apagado"
        ahora_utc = ahora.astimezone(timezone.utc)
        despierto = max(MINIMO_POR_ARRANQUE, int(self._reloj() - self._inicio))
        total = contexto.almacen.sumar_despierto(f"{ahora_utc:%Y-%m}", despierto - self._anotado)
        self._anotado = despierto
        dias_del_mes = monthrange(ahora_utc.year, ahora_utc.month)[1]
        dias = ahora_utc.day - 1 + ahora_utc.hour / 24 + ahora_utc.minute / 1440
        usadas = total / 3600 + self.otros * dias
        al_cierre = usadas / dias * dias_del_mes if dias >= DIAS_PARA_CALCULAR else 0
        if usadas < RENDER_AVISO and al_cierre <= RENDER_GRATIS:
            return "bien"
        return avisar(contexto, ahora, "aviso-render", TEXTO_RENDER.format(horas=usadas, dia=ahora_utc.day), self.numero)
