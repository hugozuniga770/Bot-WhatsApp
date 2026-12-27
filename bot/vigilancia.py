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
from datetime import datetime, timedelta

import requests

from . import avisos, reglas

log = logging.getLogger(__name__)

API_NEON = "https://console.neon.tech/api/v2/projects/{}"
MINUTOS_TAREAS = 15
HORAS_AVISO = 95.0
CADA_CUANTO_NEON = timedelta(hours=6)
TEXTO_NEON = ("la base de datos del bot (Neon, proyecto {proyecto}) ya usó {horas:.0f} de sus 100 horas gratis de este "
              "mes. Al llegar a 100 se apaga y el bot deja de responder: hay que pasar los datos a un proyecto nuevo.")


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
        # Sale por el WhatsApp de una empresa activa: el aviso no lleva datos de ningún cliente.
        empresa = next((e for e in contexto.almacen.empresas() if e.get("estado") == "activa"), None)
        if not empresa:
            log.error("Neon pasó las %.0f horas y no hay empresa activa para mandar el aviso", self.umbral)
            return "sin empresa"
        dia = reglas.dia_local(ahora, contexto.servicios.zona_horaria)
        if not contexto.almacen.es_nuevo(empresa["id"], f"aviso-neon:{self.proyecto}:{dia}", ahora):
            return "ya avisado"
        texto = TEXTO_NEON.format(proyecto=self.proyecto, horas=horas)
        whatsapp = contexto.servicios.whatsapp_de(empresa)
        envio = whatsapp.enviar_texto(self.numero, f"⚠️ Aviso técnico: {texto[:1].upper()}{texto[1:]}")
        if not envio and envio.codigo == 131047:
            # Fuera de las 24 horas Meta solo deja mandar plantillas aprobadas
            estados = (empresa.get("avisos_plantillas") or {}).get("estados") or {}
            if plantilla := avisos.plantilla_aprobada("tecnico", estados):
                envio = whatsapp.enviar_plantilla(self.numero, plantilla, "es",
                                                  ["Hugo", avisos.limpiar_parametro(texto)])
        if not envio:
            log.error("No se pudo mandar el aviso de Neon (código %s): si no le escribió al número del negocio en "
                      "24 horas, hace falta la plantilla %s aprobada", envio.codigo, avisos.PLANTILLAS["tecnico"]["nombre"])
            return "no se pudo"
        return "avisado"
