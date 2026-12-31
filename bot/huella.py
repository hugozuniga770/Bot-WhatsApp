"""v3.45: entrar al panel con la huella (o la cara) del celular, después de entrar una vez con la contraseña (BOT-RF-130).

Es una llave de acceso (WebAuthn): la huella nunca sale del celular. El celular guarda una llave privada que solo usa si la huella
coincide, y aquí se guarda la pública, que no sirve para entrar. Si el administrador le pone una contraseña nueva a alguien, sus
huellas se borran: es lo que hay que hacer si pierde el celular.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta

from webauthn import (generate_authentication_options, generate_registration_options, options_to_json, verify_authentication_response,
                      verify_registration_response)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                      ResidentKeyRequirement, UserVerificationRequirement)

log = logging.getLogger(__name__)

COOKIE = "huella"                # dice que en este celular se activó; no da acceso a nada
SIN_USAR = timedelta(hours=12)   # con la huella activada, si pasó más que esto se vuelve a pedir
VIGENCIA = timedelta(minutes=5)  # lo que dura cada pedido de huella
POR_USUARIO = 5


def _dueno_de_la_llave(usuario_id: int) -> bytes:
    return hashlib.sha256(f"usuario:{usuario_id}".encode()).digest()


def para_activar(almacen, usuario: dict, sitio: str, nombre: str) -> tuple[dict, str]:
    """(lo que necesita el celular, el reto que hay que recordar)."""
    ya = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(h["credencial"])) for h in almacen.huellas_de(usuario["id"])]
    o = generate_registration_options(
        rp_id=sitio, rp_name=nombre, user_id=_dueno_de_la_llave(usuario["id"]), user_name=usuario["usuario"], user_display_name=usuario["nombre"],
        exclude_credentials=ya, authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM, resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED))
    return json.loads(options_to_json(o)), bytes_to_base64url(o.challenge)


def activar(almacen, usuario: dict, credencial, reto: str, sitio: str, origen: str, ahora: datetime) -> bool:
    try:
        v = verify_registration_response(credential=credencial, expected_challenge=base64url_to_bytes(reto), expected_rp_id=sitio,
                                         expected_origin=origen, require_user_verification=True)
    except Exception as e:  # la biblioteca tira distintos errores según qué vino mal
        log.warning("No se pudo activar una huella: %s", e.__class__.__name__)
        return False
    for vieja in almacen.huellas_de(usuario["id"])[POR_USUARIO - 1:]:
        almacen.borrar_huella(vieja["credencial"])
    almacen.guardar_huella(usuario["id"], bytes_to_base64url(v.credential_id), bytes_to_base64url(v.credential_public_key), v.sign_count, ahora)
    return True


def para_entrar(sitio: str) -> tuple[dict, str]:
    o = generate_authentication_options(rp_id=sitio, user_verification=UserVerificationRequirement.REQUIRED)
    return json.loads(options_to_json(o)), bytes_to_base64url(o.challenge)


def entrar(almacen, credencial, reto: str, sitio: str, origen: str, ahora: datetime) -> dict | None:
    """El usuario de esa huella, si todo coincide y sigue activo."""
    h = almacen.huella(str(credencial.get("id") or "")) if isinstance(credencial, dict) else None
    usuario = almacen.usuario(h["usuario_id"]) if h else None
    if not usuario or not usuario["activo"] or usuario["debe_cambiar"]:
        return None
    try:
        v = verify_authentication_response(credential=credencial, expected_challenge=base64url_to_bytes(reto), expected_rp_id=sitio,
                                           expected_origin=origen, credential_public_key=base64url_to_bytes(h["clave_publica"]),
                                           credential_current_sign_count=h["usos"], require_user_verification=True)
    except Exception as e:
        log.warning("No se pudo entrar con una huella: %s", e.__class__.__name__)
        return None
    almacen.anotar_uso_de_huella(h["credencial"], v.new_sign_count)
    return almacen.actualizar_usuario(usuario["id"], {"ultimo_ingreso": ahora})
