"""v3.52: la dueña dice «contacta a todos los pendientes» y el bot prepara un mensaje para cada uno (BOT-RF-149 y 150).

Claude lee cada conversación y escribe los mensajes, pero ninguno sale hasta que ella los ve y toca «Enviar», o lo dice en otro mensaje.
Hay una sola tanda por negocio, en `empresa["tanda"]`: {«id», «fecha», «quien», «dicho», «privado», «estado», «avance», «mensajes»}.

- `estado` de la tanda: «lista» (falta su sí), «mandando», «hecha».
- Cada mensaje: {«numero», «nombre», «texto», «fecha», «como», «estado»}. `como`: «libre» (escribió hace menos de 24 horas), «a_mano» (lo manda ella,
  sin costo) o «plantilla» (ella eligió que lo mande el bot y Meta la cobra). `estado`: «» | saliendo | mandado | fallo | salto | quitado.
- v3.53: cualquiera lo puede mandar ella con «Mandar», de a uno, desde su WhatsApp. Cuando sale queda «mandado» con «de_ella».
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import avisos

MAXIMO = 30                          # por tanda: más no se leen antes de enviar, y Meta cuida la calidad del número
VIGENCIA = timedelta(hours=24)       # después, lo que se iba a decir ya no corresponde
SEGUNDOS = 2                         # entre un mensaje y el siguiente
CORTADA = timedelta(minutes=10)      # sin avanzar: el servidor se reinició a la mitad y hay que seguir
SALTO = {"escribio": "ya escribió", "resuelto": "ya lo resolviste", "escrito": "ya se le había escrito"}

_SALUDO = re.compile(r"\b(buen(?:os|as)) (d[ií]as|tardes|noches)\b", re.I)
_HOLA = r"(?i:hola|buen(?:os|as)? (?:d[ií]as?|tardes|noches))"
_NOMBRE = r"(?:(?i:señora?|sra?\.?|don|doña)\s+)?[A-ZÁÉÍÓÚÑ]\w+(?:\s+[A-ZÁÉÍÓÚÑ]\w+){0,2}"
_PRIMERO = re.compile(rf"^\s*¡?{_HOLA}(?:,?\s+{_HOLA})?(?:,?\s+{_NOMBRE})?\s*[.,!]+\s*")  # solo el saludo y el nombre, nunca lo que sigue


def de(empresa: dict, ahora: datetime) -> dict | None:
    """La tanda que todavía sirve."""
    t = empresa.get("tanda")
    return t if t and ahora - datetime.fromisoformat(t["fecha"]) <= VIGENCIA else None


def lista(empresa: dict, ahora: datetime) -> dict | None:
    """La que espera su sí, mientras quede alguno sin mandar."""
    t = de(empresa, ahora)
    return t if t and t["estado"] == "lista" and sin_mandar(t) else None


def sin_mandar(tanda: dict) -> list[dict]:
    return [m for m in tanda["mensajes"] if not m["estado"]]


def por_salir(tanda: dict) -> list[dict]:
    return [m for m in tanda["mensajes"] if m["como"] != "a_mano" and not m["estado"]]


def a_mano(tanda: dict) -> list[dict]:
    return [m for m in tanda["mensajes"] if m["como"] == "a_mano" and not m["estado"]]


def al_momento(texto: str, ahora: datetime, zona: str) -> str:
    """El saludo según la hora en que sale, no en que se preparó."""
    hora = avisos._local(ahora, zona).hour
    saludo = "buenos días" if hora < 12 else "buenas tardes" if hora < 19 else "buenas noches"
    return _SALUDO.sub(lambda m: saludo[0].upper() + saludo[1:] if m[1][0].isupper() else saludo, texto)


def sin_saludo(texto: str) -> str:
    """La plantilla ya empieza con «Hola, Ana»: se quita el saludo repetido, si queda algo que decir."""
    resto = _PRIMERO.sub("", texto, count=1).strip()
    return resto if len(resto) >= 10 else texto


def resumen(tanda: dict) -> str:
    salio = [m for m in tanda["mensajes"] if m["estado"] == "mandado" and not m.get("de_ella")]
    no = [m for m in tanda["mensajes"] if m["estado"] in ("fallo", "saliendo")]
    salto = [m for m in tanda["mensajes"] if m["estado"].startswith("salto")]
    partes = [f"Ya le escribí a {len(salio)} {'persona' if len(salio) == 1 else 'personas'}. Te aviso cuando contesten." if salio else "No salió ningún mensaje."]
    if salto:
        partes.append("No le escribí a " + "; ".join(f"{m['nombre']} ({SALTO.get(m['estado'][6:], 'ya no hacía falta')})" for m in salto) + ".")
    if no:
        partes.append("No pude confirmar que saliera el de " + ", ".join(m["nombre"] for m in no) + ": mira el chat en tu WhatsApp antes de repetirlo.")
    if de_ella := a_mano(tanda):
        partes.append(f"WhatsApp no me deja escribirle a {', '.join(m['nombre'] for m in de_ella)}: abajo tienes el mensaje listo para mandarlo tú.")
    return " ".join(partes)
