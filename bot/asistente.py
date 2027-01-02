"""Llamada a la API de Claude (Anthropic). Cada empresa usa su propia llave.

Si se le pasan herramientas (la agenda, v3.1), Claude puede pedir usarlas: el bot las
ejecuta y le devuelve el resultado, hasta que Claude escribe la respuesta final.
"""
import base64
import json
import logging
from dataclasses import dataclass

from anthropic import Anthropic, BadRequestError

from .reglas import PRECIOS, costo_llamada, opciones_de_modelo, tokens_maximos

log = logging.getLogger(__name__)

MAX_VUELTAS = 6  # llamadas a herramientas por mensaje, como mucho


@dataclass(frozen=True)
class Respuesta:
    texto: str
    entrada: int = 0  # tokens que leyo Claude (manual + conversacion)
    salida: int = 0   # tokens que escribio
    costo: float | None = None  # v3.8.5: USD de toda la respuesta, con el precio del modelo y la caché


def _bloque(b) -> dict | None:
    """Un bloque de la respuesta de Claude, como dict para volver a mandarlo (None si va vacío).

    v3.8: con Sonnet, Claude puede razonar entre herramientas; esos bloques («thinking») vuelven
    tal cual, con su firma, porque la API los exige así en la siguiente vuelta."""
    tipo = getattr(b, "type", "")
    if tipo == "tool_use":
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if tipo in ("thinking", "redacted_thinking"):
        return b.model_dump(exclude_none=True) if hasattr(b, "model_dump") else dict(b)
    texto = getattr(b, "text", "")
    return {"type": "text", "text": texto} if texto else None


class Asistente:
    def __init__(self, api_key: str, modelo: str, instrucciones: str, max_tokens: int = 600, cliente=None, razonar: bool = True, vueltas: int = MAX_VUELTAS):
        self._cliente = cliente or Anthropic(api_key=api_key, timeout=30.0, max_retries=2)
        self._modelo = modelo
        self._instrucciones = instrucciones
        self._vueltas = vueltas
        self._max_tokens = tokens_maximos(modelo, max_tokens, razonar)
        self._opciones = opciones_de_modelo(modelo, razonar)
        self._cache = {"type": "ephemeral", "ttl": "1h"}

    def _crear(self, mensajes: list[dict], pedido: dict):
        """Llama a la API. Si el modelo no acepta las opciones de razonamiento o de esfuerzo (error 400),
        vuelve a intentar sin ellas y las deja de usar: un cambio de Anthropic no deja al bot mudo."""
        try:
            return self._cliente.messages.create(messages=mensajes, **pedido, **self._opciones)
        except BadRequestError as e:
            texto = str(e).lower()
            if "ttl" in texto and self._cache.get("ttl"):
                log.warning("La API no aceptó la caché de 1 hora; se sigue con la de 5 minutos")
                self._cache = {"type": "ephemeral"}
                for bloque in pedido.get("system") or []:
                    if "cache_control" in bloque:
                        bloque["cache_control"] = dict(self._cache)
                return self._crear(mensajes, pedido)
            if not self._opciones or not any(p in texto for p in ("thinking", "effort", "output_config")):
                raise
            log.warning("El modelo %s no aceptó %s; se sigue sin esas opciones", self._modelo, list(self._opciones))
            self._opciones = {}
            return self._cliente.messages.create(messages=mensajes, **pedido)

    def responder(self, historial: list[dict], extra_sistema: str = "", herramientas=None, ejecutar=None,
                  imagenes=None) -> Respuesta:
        mensajes = [dict(m) for m in historial]
        if imagenes and mensajes and mensajes[-1].get("role") == "user":
            # v3.8: las fotos que mandó el cliente van con su último mensaje, para que Claude las vea
            bloques = [{"type": "image", "source": {"type": "base64", "media_type": tipo,
                                                    "data": base64.b64encode(datos).decode()}} for datos, tipo in imagenes]
            mensajes[-1] = {"role": "user", "content": bloques + [{"type": "text", "text": str(mensajes[-1].get("content") or "")}]}
        entrada = salida = 0
        costo = 0.0 if self._modelo in PRECIOS else None
        # v3.6: el manual va primero y marcado para la caché de Anthropic: en los mensajes siguientes
        # (5 min) Claude no lo vuelve a leer entero, así responde más rápido y cuesta menos.
        # v3.8.3: la caché dura 1 hora (los mensajes de los clientes llegan cada 10-30 min y con 5 min
        # casi siempre se volvía a escribir el manual entero, que es lo que más costaba).
        sistema = [{"type": "text", "text": self._instrucciones, "cache_control": dict(self._cache)}]
        if extra_sistema:
            sistema.append({"type": "text", "text": extra_sistema})
        pedido = {"model": self._modelo, "max_tokens": self._max_tokens, "system": sistema}
        if herramientas and ejecutar:
            pedido["tools"] = herramientas
        for _ in range(self._vueltas):
            r = self._crear(mensajes, pedido)
            uso = getattr(r, "usage", None)
            # v3.8.3: la caché también se cobra: escribirla vale 2 veces la entrada (1 h) y leerla 0,1.
            # Se suma como «tokens de entrada equivalentes» para que el panel calcule bien el gasto.
            entrada += int(getattr(uso, "input_tokens", 0) or 0) \
                + round(2 * int(getattr(uso, "cache_creation_input_tokens", 0) or 0)) \
                + round(0.1 * int(getattr(uso, "cache_read_input_tokens", 0) or 0))
            salida += int(getattr(uso, "output_tokens", 0) or 0)
            if costo is not None:
                costo += costo_llamada(self._modelo, int(getattr(uso, "input_tokens", 0) or 0),
                                       int(getattr(uso, "output_tokens", 0) or 0),
                                       int(getattr(uso, "cache_creation_input_tokens", 0) or 0),
                                       int(getattr(uso, "cache_read_input_tokens", 0) or 0),
                                       cache_1h=bool(self._cache.get("ttl")))
            usos = [b for b in r.content if getattr(b, "type", "") == "tool_use"]
            if not usos or not ejecutar:
                texto = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
                return Respuesta(texto, entrada, salida, costo)
            mensajes.append({"role": "assistant", "content": [x for x in (_bloque(b) for b in r.content) if x]})
            resultados = []
            for b in usos:
                try:
                    resultado = ejecutar(b.name, b.input or {})
                except Exception as e:  # una herramienta que falla no tumba la conversación
                    resultado = {"ok": False, "motivo": f"error_interno: {e.__class__.__name__}"}
                resultados.append({"type": "tool_result", "tool_use_id": b.id,
                                   "content": json.dumps(resultado, ensure_ascii=False, default=str)})
            mensajes.append({"role": "user", "content": resultados})
        return Respuesta("", entrada, salida, costo)
