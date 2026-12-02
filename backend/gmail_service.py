import base64
import logging
import os
import re
import time
from email.message import EmailMessage
from typing import Optional, Dict, Any, List

from dotenv import load_dotenv
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

load_dotenv()
logger = logging.getLogger(__name__)

# Scopes requeridos: envío y consulta de correo
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly"
]

# Cache en memoria para reutilizar el token de acceso sin refrescarlo en cada petición
_credenciales_cache: Optional[Credentials] = None


class GmailError(Exception):
    """Excepción base para errores del servicio Gmail."""
    pass


class GmailConfiguracionError(GmailError):
    """Error cuando faltan variables de entorno necesarias."""
    pass


class GmailAutenticacionError(GmailError):
    """Error al autenticar o refrescar tokens OAuth 2.0."""
    pass


class GmailEnvioError(GmailError):
    """Error al despachar el correo mediante la API."""
    pass


def _enmascarar(valor: Optional[str], inicio: int = 4, fin: int = 4) -> str:
    """Enmascara cadenas sensibles para registros de diagnóstico seguros."""
    if not valor:
        return "[NO CONFIGURADO]"
    val = valor.strip()
    if len(val) <= (inicio + fin):
        return "***"
    return f"{val[:inicio]}...{val[-fin:]}"


def obtener_estado_configuracion() -> Dict[str, Any]:
    """
    Retorna el estado de configuración de Gmail sin exponer credenciales sensibles.
    """
    client_id = os.getenv("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("GMAIL_REFRESH_TOKEN", "").strip()
    sender = os.getenv("GMAIL_SENDER", "").strip()
    simulacion_forzada = os.getenv("GMAIL_SIMULACION", "false").lower() in ("true", "1", "yes")

    es_dummy = any("tu-" in val.lower() or "example" in val.lower() for val in [client_id, client_secret, refresh_token])
    esta_completo = bool(client_id and client_secret and refresh_token and sender and not es_dummy)
    modo_simulacion = simulacion_forzada or (not esta_completo)

    return {
        "configurado": esta_completo,
        "modo_simulacion": modo_simulacion,
        "remitente": sender or "[NO CONFIGURADO]",
        "client_id_enmascarado": _enmascarar(client_id, 6, 6) if client_id else "[NO CONFIGURADO]",
        "client_secret_presente": bool(client_secret),
        "refresh_token_presente": bool(refresh_token),
        "sender_presente": bool(sender)
    }


def obtener_credenciales(forzar_refresco: bool = False) -> Credentials:
    """
    Obtiene credenciales OAuth 2.0 válidas.
    Reutiliza el token si sigue vigente y refresca de forma automática si expiró.
    """
    global _credenciales_cache

    client_id = os.getenv("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("GMAIL_REFRESH_TOKEN", "").strip()

    faltantes = []
    if not client_id:
        faltantes.append("GMAIL_CLIENT_ID")
    if not client_secret:
        faltantes.append("GMAIL_CLIENT_SECRET")
    if not refresh_token:
        faltantes.append("GMAIL_REFRESH_TOKEN")

    if faltantes:
        raise GmailConfiguracionError(
            f"Faltan las siguientes variables de entorno para Gmail: {', '.join(faltantes)}"
        )

    # Si ya tenemos credenciales en caché y son válidas, reutilizarlas
    if _credenciales_cache and not forzar_refresco:
        if _credenciales_cache.valid and not _credenciales_cache.expired:
            return _credenciales_cache

    try:
        credenciales = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=SCOPES
        )

        # Refrescar para obtener un access_token fresco
        request_obj = Request()
        credenciales.refresh(request_obj)

        if not credenciales.valid:
            raise GmailAutenticacionError("Las credenciales de Gmail no son válidas tras el refresco.")

        _credenciales_cache = credenciales
        logger.info("Credenciales de Gmail OAuth 2.0 refrescadas exitosamente.")
        return credenciales

    except RefreshError as e:
        logger.error(
            "Error al renovar token de Gmail (RefreshError). Verifica client_id, client_secret y refresh_token: %s",
            e
        )
        raise GmailAutenticacionError(
            "El token de actualización (Refresh Token) de Gmail es inválido o ha expirado."
        ) from e
    except Exception as e:
        logger.error("Error inesperado al inicializar credenciales de Gmail: %s", e)
        raise GmailAutenticacionError(f"Fallo de autenticación con Gmail API: {str(e)}") from e


def probar_conexion_gmail() -> Dict[str, Any]:
    """
    Prueba la conexión y autenticación con la API de Gmail.
    """
    estado = obtener_estado_configuracion()
    if estado["modo_simulacion"] and not estado["configurado"]:
        return {
            "exito": False,
            "simulado": True,
            "mensaje": "Gmail en modo simulación (faltan variables de entorno en backend/.env).",
            "detalles": estado
        }

    try:
        credenciales = obtener_credenciales(forzar_refresco=True)
        servicio = build("gmail", "v1", credentials=credenciales, cache_discovery=False)
        perfil = servicio.users().getProfile(userId="me").execute()
        
        return {
            "exito": True,
            "simulado": False,
            "email_autenticado": perfil.get("emailAddress"),
            "total_mensajes": perfil.get("messagesTotal"),
            "mensaje": f"Conexión exitosa con cuenta {perfil.get('emailAddress')}",
            "detalles": estado
        }
    except Exception as e:
        logger.warning("Fallo en prueba de conexión con Gmail: %s", e)
        return {
            "exito": False,
            "simulado": False,
            "error": str(e),
            "mensaje": "No se pudo conectar con la API de Gmail. Revisa las credenciales OAuth 2.0.",
            "detalles": estado
        }


def enviar_correo(
    destinatario: str,
    asunto: str,
    mensaje: str,
    mensaje_html: Optional[str] = None
) -> Dict[str, Any]:
    """
    Envía un correo electrónico a través de la API de Gmail (OAuth 2.0).
    Si las credenciales no están configuradas en entorno de desarrollo,
    opera en modo seguro simulado para no interrumpir el flujo del sistema.
    """
    if not destinatario or not destinatario.strip():
        raise GmailEnvioError("El destinatario del correo no puede estar vacío.")

    destinatario = destinatario.strip()
    asunto = (asunto or "Notificación SupportAI").strip()

    estado = obtener_estado_configuracion()

    # MODO SIMULACIÓN PARA DESARROLLO SIN CREDENCIALES
    if estado["modo_simulacion"] and not estado["configurado"]:
        logger.warning(
            "[GMAIL DEV - SIMULACIÓN] Correo a '%s' | Asunto: '%s'\nContenido:\n%s\n"
            "--> Configure GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN y GMAIL_SENDER en .env para envíos reales.",
            destinatario,
            asunto,
            mensaje[:200]
        )
        return {
            "id": f"simulado-{int(time.time() * 1000)}",
            "threadId": f"thread-{int(time.time() * 1000)}",
            "destinatario": destinatario,
            "asunto": asunto,
            "estado": "simulado",
            "mensaje": "Correo simulado (modo desarrollo sin credenciales configuradas)"
        }

    sender = os.getenv("GMAIL_SENDER", "").strip()
    if not sender:
        raise GmailConfiguracionError("Falta definir la variable GMAIL_SENDER en .env")

    try:
        credenciales = obtener_credenciales()
        servicio = build("gmail", "v1", credentials=credenciales, cache_discovery=False)

        correo = EmailMessage()
        correo["From"] = sender
        correo["To"] = destinatario
        correo["Subject"] = asunto

        # Contenido plano
        correo.set_content(mensaje)

        # Si se envía HTML, agregarlo como contenido alternativo
        if mensaje_html:
            correo.add_alternative(mensaje_html, subtype="html")

        mensaje_codificado = base64.urlsafe_b64encode(correo.as_bytes()).decode("utf-8")

        respuesta = servicio.users().messages().send(
            userId="me",
            body={"raw": mensaje_codificado}
        ).execute()

        logger.info(
            "Correo enviado exitosamente a '%s' (ID Gmail: %s)",
            destinatario,
            respuesta.get("id")
        )

        return {
            "id": respuesta.get("id"),
            "threadId": respuesta.get("threadId"),
            "destinatario": destinatario,
            "asunto": asunto,
            "estado": "enviado"
        }

    except RefreshError as e:
        logger.error("Token de Gmail expirado o revocado: %s", e)
        raise GmailAutenticacionError("El token de Gmail expiró o fue revocado.") from e
    except HttpError as e:
        logger.error("Error HTTP devuelto por la API de Gmail: %s", e)
        raise GmailEnvioError(f"Error de la API de Gmail ({e.status_code}): {e.reason}") from e
    except Exception as e:
        logger.error("Fallo al enviar correo a %s: %s", destinatario, e)
        raise GmailEnvioError(f"No se pudo enviar el correo: {str(e)}") from e


def listar_correos_recientes(max_resultados: int = 5, query: str = "") -> List[Dict[str, Any]]:
    """
    Obtiene los correos más recientes recibidos (si el scope lo autoriza).
    Útil para recepción o auditoría de tickets por correo.
    """
    estado = obtener_estado_configuracion()
    if estado["modo_simulacion"] and not estado["configurado"]:
        return []

    try:
        credenciales = obtener_credenciales()
        servicio = build("gmail", "v1", credentials=credenciales, cache_discovery=False)

        resultados = servicio.users().messages().list(
            userId="me",
            maxResults=max_resultados,
            q=query or "label:INBOX"
        ).execute()

        mensajes = resultados.get("messages", [])
        lista = []

        for m in mensajes:
            detalle = servicio.users().messages().get(
                userId="me",
                id=m["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"]
            ).execute()

            headers = {h["name"]: h["value"] for h in detalle.get("payload", {}).get("headers", [])}
            lista.append({
                "id": m["id"],
                "threadId": m["threadId"],
                "snippet": detalle.get("snippet", ""),
                "from": headers.get("From", ""),
                "subject": headers.get("Subject", ""),
                "date": headers.get("Date", "")
            })

        return lista

    except Exception as e:
        logger.warning("No se pudieron listar correos recibidos: %s", e)
        return []


def enviar_correo_suspension(
    destinatario: str,
    nombre_residente: Optional[str] = None,
    comunidad: Optional[str] = None,
    motivo: Optional[str] = None
) -> Dict[str, Any]:
    """
    Envía notificación oficial de suspensión temporal por falta de pago de gastos comunes.
    Cumple rigurosamente con el asunto y texto oficial solicitado para SupportAI.
    """
    asunto = "Notificación de suspensión temporal de cuenta – SupportAI"

    saludo = f"Estimado/a {nombre_residente}:" if nombre_residente and nombre_residente.strip() else "Estimado/a residente:"
    edificio_ref = comunidad if comunidad and comunidad.strip() else "su edificio o condominio"

    mensaje_plano = (
        f"{saludo}\n\n"
        "Le informamos que su cuenta de acceso a SupportAI ha sido suspendida temporalmente "
        f"debido a que registra pagos pendientes correspondientes a los gastos comunes de {edificio_ref}.\n\n"
        "Esta medida restringe temporalmente el acceso a nuestra plataforma hasta que se regularice su situación de pago.\n\n"
        f"Para solucionar esta situación, le recomendamos comunicarse con la administración de {edificio_ref} "
        "y verificar el estado de sus gastos comunes.\n\n"
        "Una vez regularizados los pagos correspondientes y confirmada la situación por la administración, "
        "su cuenta podrá ser habilitada nuevamente.\n\n"
        "Si considera que esta notificación fue enviada por error o ya realizó el pago correspondiente, "
        "le solicitamos comunicarse directamente con la administración de su comunidad.\n\n"
        "Agradecemos su comprensión.\n\n"
        "Atentamente,\n"
        "Equipo SupportAI."
    )

    detalle_motivo_html = ""
    if motivo and motivo.strip() and motivo.strip().lower() != "gastos comunes pendientes":
        detalle_motivo_html = f"""
        <div style="background-color: #f8fafc; border-left: 4px solid #e11d48; padding: 12px 16px; margin: 18px 0; border-radius: 4px;">
            <p style="margin: 0; font-size: 13px; color: #64748b; font-weight: 600;">Detalle registrado por la administración:</p>
            <p style="margin: 4px 0 0 0; font-size: 14px; color: #1e293b;">{motivo.strip()}</p>
        </div>
        """

    mensaje_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>{asunto}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f1f5f9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1e293b; line-height: 1.6;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f1f5f9; padding: 32px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width: 600px; background-color: #ffffff; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -2px rgba(0, 0, 0, 0.05); border: 1px solid #e2e8f0;" cellspacing="0" cellpadding="0">
          
          <!-- Encabezado con identidad SupportAI -->
          <tr>
            <td style="background-color: #0f172a; padding: 28px 32px; text-align: left;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td>
                    <h1 style="margin: 0; color: #ffffff; font-size: 20px; font-weight: 700; letter-spacing: -0.5px;">SupportAI</h1>
                    <p style="margin: 4px 0 0 0; color: #94a3b8; font-size: 13px;">Plataforma de Gestión y Asistencia Residencial</p>
                  </td>
                  <td align="right">
                    <span style="display: inline-block; background-color: rgba(225, 29, 72, 0.2); color: #fda4af; border: 1px solid rgba(225, 29, 72, 0.4); padding: 4px 10px; border-radius: 9999px; font-size: 12px; font-weight: 600;">
                      Suspensión temporal
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Contenido Principal -->
          <tr>
            <td style="padding: 32px;">
              <p style="margin: 0 0 16px 0; font-size: 16px; font-weight: 600; color: #0f172a;">
                {saludo}
              </p>
              
              <p style="margin: 0 0 16px 0; font-size: 15px; color: #334155;">
                Le informamos que su cuenta de acceso a <strong>SupportAI</strong> ha sido suspendida temporalmente debido a que registra pagos pendientes correspondientes a los gastos comunes de <strong>{edificio_ref}</strong>.
              </p>

              <p style="margin: 0 0 16px 0; font-size: 15px; color: #334155;">
                Esta medida restringe temporalmente el acceso a nuestra plataforma hasta que se regularice su situación de pago.
              </p>

              {detalle_motivo_html}

              <div style="background-color: #fff1f2; border: 1px solid #fecdd3; border-radius: 8px; padding: 16px; margin: 20px 0;">
                <p style="margin: 0; font-size: 14px; color: #9f1239; font-weight: 600;">¿Cómo solucionar esta situación?</p>
                <p style="margin: 6px 0 0 0; font-size: 14px; color: #be123c;">
                  Le recomendamos comunicarse a la brevedad con la administración de <strong>{edificio_ref}</strong> y verificar el estado de sus gastos comunes.
                </p>
              </div>

              <p style="margin: 0 0 16px 0; font-size: 15px; color: #334155;">
                Una vez regularizados los pagos correspondientes y confirmada la situación por la administración, su cuenta podrá ser habilitada nuevamente.
              </p>

              <p style="margin: 0 0 24px 0; font-size: 14px; color: #64748b; font-style: italic;">
                Si considera que esta notificación fue enviada por error o ya realizó el pago correspondiente, le solicitamos comunicarse directamente con la administración de su comunidad.
              </p>

              <p style="margin: 0 0 4px 0; font-size: 15px; color: #334155;">Agradecemos su comprensión.</p>

              <div style="margin-top: 24px; padding-top: 16px; border-top: 1px solid #e2e8f0;">
                <p style="margin: 0; font-size: 14px; font-weight: 700; color: #0f172a;">Atentamente,</p>
                <p style="margin: 2px 0 0 0; font-size: 14px; color: #64748b;">Equipo SupportAI</p>
              </div>
            </td>
          </tr>

          <!-- Pie del correo -->
          <tr>
            <td style="background-color: #f8fafc; padding: 18px 32px; border-top: 1px solid #e2e8f0; text-align: center;">
              <p style="margin: 0; font-size: 12px; color: #94a3b8;">
                Este es un mensaje automático generado por el sistema SupportAI. Por favor no responda directamente a este correo.
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""

    return enviar_correo(
        destinatario=destinatario,
        asunto=asunto,
        mensaje=mensaje_plano,
        mensaje_html=mensaje_html
    )


def enviar_correo_reactivacion(
    destinatario: str,
    nombre_residente: Optional[str] = None,
    comunidad: Optional[str] = None
) -> Dict[str, Any]:
    """
    Envía notificación de reactivación de cuenta una vez regularizada la situación.
    """
    asunto = "Cuenta reactivada exitosamente – SupportAI"
    saludo = f"Estimado/a {nombre_residente}:" if nombre_residente and nombre_residente.strip() else "Estimado/a residente:"
    edificio_ref = comunidad if comunidad and comunidad.strip() else "su edificio o condominio"

    mensaje_plano = (
        f"{saludo}\n\n"
        "Le informamos que su cuenta de acceso a SupportAI ha sido reactivada exitosamente tras la regularización de su estado de gastos comunes.\n\n"
        f"A partir de este momento puede iniciar sesión nuevamente y acceder con normalidad a todas las funcionalidades y servicios correspondientes a {edificio_ref}.\n\n"
        "Agradecemos su compromiso y colaboración.\n\n"
        "Atentamente,\n"
        "Equipo SupportAI."
    )

    mensaje_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>{asunto}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f1f5f9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1e293b; line-height: 1.6;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f1f5f9; padding: 32px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width: 600px; background-color: #ffffff; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -2px rgba(0, 0, 0, 0.05); border: 1px solid #e2e8f0;" cellspacing="0" cellpadding="0">
          
          <!-- Encabezado con identidad SupportAI -->
          <tr>
            <td style="background-color: #0f172a; padding: 28px 32px; text-align: left;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td>
                    <h1 style="margin: 0; color: #ffffff; font-size: 20px; font-weight: 700; letter-spacing: -0.5px;">SupportAI</h1>
                    <p style="margin: 4px 0 0 0; color: #94a3b8; font-size: 13px;">Plataforma de Gestión y Asistencia Residencial</p>
                  </td>
                  <td align="right">
                    <span style="display: inline-block; background-color: rgba(16, 185, 129, 0.2); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.4); padding: 4px 10px; border-radius: 9999px; font-size: 12px; font-weight: 600;">
                      Cuenta activa
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Contenido Principal -->
          <tr>
            <td style="padding: 32px;">
              <p style="margin: 0 0 16px 0; font-size: 16px; font-weight: 600; color: #0f172a;">
                {saludo}
              </p>
              
              <p style="margin: 0 0 16px 0; font-size: 15px; color: #334155;">
                Nos complace informarle que su cuenta de acceso a <strong>SupportAI</strong> ha sido reactivada exitosamente tras la confirmación de la regularización de sus gastos comunes en <strong>{edificio_ref}</strong>.
              </p>

              <div style="background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 16px; margin: 20px 0;">
                <p style="margin: 0; font-size: 14px; color: #166534; font-weight: 600;">Acceso restablecido</p>
                <p style="margin: 6px 0 0 0; font-size: 14px; color: #15803d;">
                  Ya puede iniciar sesión normalmente en la plataforma para consultar información, interactuar con el asistente virtual y acceder a todos sus servicios.
                </p>
              </div>

              <p style="margin: 0 0 24px 0; font-size: 15px; color: #334155;">
                Agradecemos su compromiso y colaboración.
              </p>

              <div style="margin-top: 24px; padding-top: 16px; border-top: 1px solid #e2e8f0;">
                <p style="margin: 0; font-size: 14px; font-weight: 700; color: #0f172a;">Atentamente,</p>
                <p style="margin: 2px 0 0 0; font-size: 14px; color: #64748b;">Equipo SupportAI</p>
              </div>
            </td>
          </tr>

          <!-- Pie del correo -->
          <tr>
            <td style="background-color: #f8fafc; padding: 18px 32px; border-top: 1px solid #e2e8f0; text-align: center;">
              <p style="margin: 0; font-size: 12px; color: #94a3b8;">
                Este es un mensaje automático generado por el sistema SupportAI. Por favor no responda directamente a este correo.
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""

    return enviar_correo(
        destinatario=destinatario,
        asunto=asunto,
        mensaje=mensaje_plano,
        mensaje_html=mensaje_html
    )
