"""Envío de emails por SMTP: invitaciones, recuperar contraseña y avisos de error al soporte.

Configuración en el .env global:
    COTORRA_SMTP_HOST, COTORRA_SMTP_PUERTO (587), COTORRA_SMTP_USUARIO, COTORRA_SMTP_CLAVE,
    COTORRA_SMTP_REMITENTE ("Cotorra <no-responder@tudominio.com>")
    COTORRA_EMAIL_SOPORTE   a quién avisar cuando algo falla (vos, si das el mantenimiento)
Sin SMTP configurado, los emails se escriben en el registro del servidor en lugar de enviarse.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage

from .oauth import ajuste

log = logging.getLogger("cotorra.correo")
_ultimo_aviso: dict[str, float] = {}
_candado = threading.Lock()
INTERVALO_AVISOS_S = 30 * 60


def configurado() -> bool:
    return bool(ajuste("COTORRA_SMTP_HOST") and ajuste("COTORRA_SMTP_REMITENTE"))


def enviar(destino: str, asunto: str, texto: str) -> bool:
    """Envía un email de texto. Devuelve False si no hay SMTP (el contenido queda en el registro)."""
    if not destino:
        return False
    if not configurado():
        log.warning("SMTP sin configurar. Email para %s — %s\n%s", destino, asunto, texto)
        print(f"[correo no enviado: falta SMTP] Para: {destino} | {asunto}\n{texto}\n")
        return False
    mensaje = EmailMessage()
    mensaje["From"] = ajuste("COTORRA_SMTP_REMITENTE")
    mensaje["To"] = destino
    mensaje["Subject"] = asunto
    mensaje.set_content(texto)
    puerto = int(ajuste("COTORRA_SMTP_PUERTO") or 587)
    contexto = ssl.create_default_context()
    try:
        if puerto == 465:
            servidor = smtplib.SMTP_SSL(ajuste("COTORRA_SMTP_HOST"), puerto, context=contexto, timeout=20)
        else:
            servidor = smtplib.SMTP(ajuste("COTORRA_SMTP_HOST"), puerto, timeout=20)
            servidor.starttls(context=contexto)
        with servidor:
            if ajuste("COTORRA_SMTP_USUARIO"):
                servidor.login(ajuste("COTORRA_SMTP_USUARIO"), ajuste("COTORRA_SMTP_CLAVE"))
            servidor.send_message(mensaje)
        return True
    except (smtplib.SMTPException, OSError) as e:
        log.error("No se pudo enviar el email a %s: %s", destino, e)
        return False


def avisar_soporte(asunto: str, detalle: str, clave: str = "general") -> None:
    """Avisa al soporte de un error, como máximo un email cada 30 minutos por tipo de problema."""
    destino = ajuste("COTORRA_EMAIL_SOPORTE")
    if not destino:
        return
    with _candado:
        if time.time() - _ultimo_aviso.get(clave, 0) < INTERVALO_AVISOS_S:
            return
        _ultimo_aviso[clave] = time.time()
    instalacion = ajuste("COTORRA_URL_PUBLICA") or "instalación local"
    threading.Thread(target=enviar, args=(destino, f"[Cotorra · {instalacion}] {asunto}", detalle), daemon=True).start()
