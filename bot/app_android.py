"""v3.45: la app del celular de cada negocio (BOT-RF-128). El armado está en el repositorio `app-negocios`, una carpeta por empresa.

En Android es un APK que abre el panel con Chrome por dentro: lo que se publica aquí se ve en la app sin instalar nada de nuevo.
Para que Android la reconozca como dueña de esta dirección (sin barra de navegador y con sus propias notificaciones), el bot
publica la huella digital de la llave con la que está firmada. En iPhone se agrega el panel a la pantalla de inicio.
"""
from pathlib import Path

CARPETA = Path(__file__).parent / "static" / "app"  # <slug>.apk
APPS = {
    "sentirse-unica": {"paquete": "com.sentirseunica.agenda", "version": "1.0", "firmas": ["9B:A9:1E:82:8B:9A:78:6C:E8:48:06:5E:F5:2F:4A:49:02:84:6B:DA:61:BC:1E:55:EA:59:06:DA:CC:15:CB:7F"]},
}


def de(slug: str) -> dict | None:
    """La app de Android de ese negocio, si ya está armada."""
    return {**APPS[slug], "archivo": f"{slug}.apk"} if slug in APPS and (CARPETA / f"{slug}.apk").is_file() else None


def permisos() -> list[dict]:
    """Lo que va en /.well-known/assetlinks.json."""
    return [{"relation": ["delegate_permission/common.handle_all_urls", "delegate_permission/common.get_login_creds"],
             "target": {"namespace": "android_app", "package_name": a["paquete"], "sha256_cert_fingerprints": a["firmas"]}} for a in APPS.values()]
