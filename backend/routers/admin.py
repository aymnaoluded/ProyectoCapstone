import asyncio
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from gmail_service import (
    enviar_correo,
    enviar_correo_suspension,
    enviar_correo_reactivacion,
    obtener_estado_configuracion,
    probar_conexion_gmail,
    listar_correos_recientes,
)
import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from pydantic import BaseModel, EmailStr
from database import obtener_db_pool
from .auth import get_usuario_actual, requiere_rol, UsuarioToken
from .documentos import (
    TIPOS_PERMITIDOS,
    leer_archivo_validado,
    guardar_archivo,
    sanitizar_nombre_archivo,
)
from security import hashear_password
from services import (
    extraer_texto,
    fragmentar_texto,
    generar_embedding_documento,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["Administracion y Métricas"])

# =====================
# Métricas y auditoría 
# =====================

@router.get("/metricas")
async def obtener_metricas(usuario: UsuarioToken = Depends(requiere_rol("Administrador"))):
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            # 1. Conversaciones y tasa de escalamiento
            stats_conv = await conn.fetchrow(
                """
                SELECT 
                    COUNT(*)::INT AS total_conversaciones,
                    COUNT(*) FILTER (WHERE escalada = TRUE)::INT AS total_escaladas
                FROM CONVERSACION;
                """
            )
            total_conv = stats_conv["total_conversaciones"] or 0
            total_esc = stats_conv["total_escaladas"] or 0
            tasa_escalamiento = round((total_esc / total_conv * 100), 1) if total_conv > 0 else 0.0

            # 2. Desglose de confianza y respuestas del bot (RAG)
            stats_rag = await conn.fetchrow(
                """
                SELECT 
                    ROUND(COALESCE(AVG(nivel_confianza), 0.0)::NUMERIC, 2) AS confianza_promedio,
                    COUNT(*) FILTER (WHERE emisor = 'bot')::INT AS total_respuestas,
                    COUNT(*) FILTER (WHERE emisor = 'bot' AND nivel_confianza >= 0.72)::INT AS alta_confianza,
                    COUNT(*) FILTER (WHERE emisor = 'bot' AND nivel_confianza >= 0.50 AND nivel_confianza < 0.72)::INT AS media_confianza,
                    COUNT(*) FILTER (WHERE emisor = 'bot' AND (nivel_confianza < 0.50 OR nivel_confianza IS NULL))::INT AS baja_confianza
                FROM MENSAJE;
                """
            )

            # 3. Métricas de satisfacción del cliente (promedio de estrellas 1 a 5)
            stats_calif = await conn.fetchrow(
                """
                SELECT 
                    ROUND(COALESCE(AVG(calificacion), 0.0)::NUMERIC, 1) AS promedio_satisfaccion,
                    COUNT(calificacion)::INT AS total_evaluaciones
                FROM (
                    SELECT calificacion FROM TICKET WHERE calificacion IS NOT NULL
                    UNION ALL
                    SELECT c.calificacion 
                    FROM CONVERSACION c 
                    WHERE c.calificacion IS NOT NULL 
                      AND NOT EXISTS (SELECT 1 FROM TICKET t WHERE t.conversacion_id = c.id_conversacion AND t.calificacion IS NOT NULL)
                ) sub;
                """
            )

            # 4. Estado de la base de conocimiento
            docs_activos = await conn.fetchval(
                "SELECT COUNT(*)::INT FROM DOCUMENTO WHERE COALESCE(activo, TRUE) = TRUE;"
            )
            fragmentos_indexados = await conn.fetchval(
                """
                SELECT COUNT(f.id_fragmento)::INT 
                FROM FRAGMENTO f 
                INNER JOIN DOCUMENTO d ON f.documento_id = d.id_documento 
                WHERE COALESCE(d.activo, TRUE) = TRUE;
                """
            )

            # 5. Tickets agrupados por estado
            tickets_por_estado = await conn.fetch(
                """
                SELECT 
                    e.estado,
                    COUNT(t.id_ticket)::INT AS cantidad
                FROM ESTADO_TICKET e
                LEFT JOIN TICKET t ON e.id_estado = t.estado
                GROUP BY e.id_estado, e.estado
                ORDER BY e.id_estado ASC;
                """
            )

            tickets_lista = [
                {"estado": r["estado"], "cantidad": r["cantidad"]}
                for r in tickets_por_estado
            ]
            por_estado = {r["estado"]: r["cantidad"] for r in tickets_por_estado}
            total_tickets = sum(r["cantidad"] for r in tickets_por_estado)

            return {
                "resumen": {
                    "total_conversaciones": total_conv,
                    "tasa_escalamiento": tasa_escalamiento,
                    "promedio_satisfaccion": float(stats_calif["promedio_satisfaccion"] or 0.0),
                    "total_evaluaciones": stats_calif["total_evaluaciones"] or 0,
                    "documentos_activos": docs_activos or 0,
                    "fragmentos_indexados": fragmentos_indexados or 0,
                },
                "rag": {
                    "confianza_promedio": float(stats_rag["confianza_promedio"] or 0.0),
                    "total_respuestas": stats_rag["total_respuestas"] or 0,
                    "alta_confianza": stats_rag["alta_confianza"] or 0,
                    "media_confianza": stats_rag["media_confianza"] or 0,
                    "baja_confianza": stats_rag["baja_confianza"] or 0,
                },
                "tickets": {
                    "total_tickets": total_tickets,
                    "por_estado": por_estado,
                },
                "tickets_estado": tickets_lista
            }
    except Exception as e:
        logger.error("Error en GET /api/admin/metricas: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al obtener las métricas.")


@router.get("/auditoria")
async def obtener_auditoria(usuario: UsuarioToken = Depends(requiere_rol("Administrador"))):
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT 
                    l.id_log,
                    u.nombre || ' ' || u.apellido AS usuario,
                    u.correo AS usuario_correo,
                    l.accion,
                    l.detalle,
                    l.fecha
                FROM log_auditoria l
                LEFT JOIN USUARIO u ON l.usuario_id = u.id_usuario
                ORDER BY l.fecha DESC
                LIMIT 100;
                """
            )

        return [
            {
                "id_log": r["id_log"],
                "usuario": r["usuario"] or "Sistema / Anónimo",
                "correo": r["usuario_correo"] or "N/A",
                "accion": r["accion"],
                "detalle": r["detalle"] or "",
                "fecha": str(r["fecha"])[:19] if r["fecha"] else "Sin fecha"
            }
            for r in rows
        ]
    except Exception as e:
        logger.error("Error en GET /api/admin/auditoria: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al obtener la auditoría.")


# ===================
# Gestión de usuarios
# ===================

@router.get("/usuarios")
async def listar_usuarios(usuario: UsuarioToken = Depends(requiere_rol("Administrador"))):
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT 
                    u.id_usuario,
                    u.nombre,
                    u.apellido,
                    u.correo,
                    u.rol AS rol_id,
                    r.nombre AS rol_nombre,
                    u.ultima_conexion,
                    u.cuenta_activada,
                    u.suspendido,
                    u.motivo_suspension,
                    u.fecha_suspension,
                    u.fecha_reactivacion,
                    u.admin_suspension_id,
                    admin_s.nombre || ' ' || admin_s.apellido AS admin_suspension_nombre,
                    u.comunidad,
                    u.departamento,
                    u.estado_gastos_comunes,
                    CASE 
                        WHEN u.ultima_conexion IS NOT NULL 
                             AND u.ultima_conexion >= (NOW() - INTERVAL '5 minutes') THEN TRUE
                        ELSE FALSE
                    END AS online,
                    ult_h.email_estado AS ultimo_email_estado,
                    ult_h.email_error AS ultimo_email_error
                FROM USUARIO u
                INNER JOIN ROL r ON u.rol = r.id_rol
                LEFT JOIN USUARIO admin_s ON u.admin_suspension_id = admin_s.id_usuario
                LEFT JOIN LATERAL (
                    SELECT email_estado, email_error 
                    FROM historial_suspension h 
                    WHERE h.usuario_id = u.id_usuario 
                    ORDER BY h.fecha DESC 
                    LIMIT 1
                ) ult_h ON TRUE
                ORDER BY u.suspendido DESC, online DESC, u.id_usuario ASC;
                """
            )

        resultado = []
        for r in rows:
            conexion_val = r["ultima_conexion"]
            conexion_str = str(conexion_val)[:19] if conexion_val else "Nunca"
            fecha_susp_str = str(r["fecha_suspension"])[:19] if r["fecha_suspension"] else None
            fecha_react_str = str(r["fecha_reactivacion"])[:19] if r["fecha_reactivacion"] else None

            resultado.append({
                "id_usuario": r["id_usuario"],
                "nombre": f"{r['nombre']} {r['apellido']}",
                "nombre_pila": r["nombre"],
                "apellido": r["apellido"],
                "correo": r["correo"],
                "rol_id": r["rol_id"],
                "rol_nombre": r["rol_nombre"],
                "fecha_registro": "Activo" if r["cuenta_activada"] else "Pendiente de activación",
                "cuenta_activada": bool(r["cuenta_activada"]),
                "ultima_conexion": conexion_str,
                "online": bool(r["online"]),
                "suspendido": bool(r["suspendido"]),
                "motivo_suspension": r["motivo_suspension"],
                "fecha_suspension": fecha_susp_str,
                "fecha_reactivacion": fecha_react_str,
                "admin_suspension_id": r["admin_suspension_id"],
                "admin_suspension_nombre": r["admin_suspension_nombre"],
                "comunidad": r["comunidad"] or "Edificio Central",
                "departamento": r["departamento"],
                "estado_gastos_comunes": r["estado_gastos_comunes"] or "Al día",
                "ultimo_email_estado": r["ultimo_email_estado"] or ("SIMULADO" if r["suspendido"] else None),
                "ultimo_email_error": r["ultimo_email_error"]
            })

        return resultado
    except Exception as e:
        logger.error("Error en GET /api/admin/usuarios: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al listar los usuarios.")


@router.get("/ejecutivos")
async def listar_ejecutivos_asignables(usuario: UsuarioToken = Depends(requiere_rol("Administrador"))):
    """Personal al que se le puede asignar un ticket: Ejecutivos y Administradores con la cuenta activada."""
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT
                    u.id_usuario,
                    u.nombre || ' ' || u.apellido AS nombre,
                    r.nombre AS rol_nombre
                FROM USUARIO u
                INNER JOIN ROL r ON u.rol = r.id_rol
                WHERE r.nombre IN ('Ejecutivo', 'Administrador')
                  AND u.cuenta_activada = TRUE
                ORDER BY r.nombre DESC, u.nombre ASC;
                """
            )

        return [
            {
                "id_usuario": r["id_usuario"],
                "nombre": r["nombre"],
                "rol_nombre": r["rol_nombre"]
            }
            for r in rows
        ]
    except Exception as e:
        logger.error("Error en GET /api/admin/ejecutivos: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al listar los ejecutivos.")


class CrearUsuarioRequest(BaseModel):
    nombre: str
    apellido: str
    correo: EmailStr
    rol: int
    comunidad: Optional[str] = "Edificio Central"
    departamento: Optional[str] = None



@router.post("/usuarios", status_code=201)
async def crear_usuario(
    body: CrearUsuarioRequest,
    usuario: UsuarioToken = Depends(
        requiere_rol("Administrador")
    )
):
    pool = obtener_db_pool()
    correo = body.correo.strip().lower()

    # Nombre y apellido sin espacios sobrantes, no vacíos y dentro del largo de la BD (VARCHAR(100))
    body.nombre = body.nombre.strip()
    body.apellido = body.apellido.strip()
    if not body.nombre or not body.apellido:
        raise HTTPException(status_code=400, detail="El nombre y el apellido no pueden estar vacíos.")
    if len(body.nombre) > 100 or len(body.apellido) > 100:
        raise HTTPException(status_code=400, detail="El nombre y el apellido no pueden superar los 100 caracteres.")

    frontend_url = os.getenv("FRONTEND_URL")
    if not frontend_url:
        raise HTTPException(
            status_code=500,
            detail="Falta configurar FRONTEND_URL."
        )

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    expiracion = datetime.now(
        timezone.utc
    ) + timedelta(minutes=30)

    password_temporal = secrets.token_urlsafe(32)
    password_hash = await asyncio.to_thread(
        hashear_password,
        password_temporal
    )

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():

                # El rol debe existir en la tabla ROL (si no, la BD respondería con un error 500)
                rol_existe = await conn.fetchval(
                    "SELECT 1 FROM ROL WHERE id_rol = $1;",
                    body.rol
                )
                if not rol_existe:
                    raise HTTPException(status_code=400, detail="Rol inválido.")

                nuevo = await conn.fetchrow(
                    """
                    INSERT INTO USUARIO
                    (
                        nombre, apellido, correo,
                        password, rol, cuenta_activada,
                        comunidad, departamento
                    )
                    VALUES ($1, $2, $3, $4, $5, FALSE, $6, $7)
                    ON CONFLICT (correo) DO NOTHING
                    RETURNING
                        id_usuario, nombre,
                        apellido, correo, rol;
                    """,
                    body.nombre,
                    body.apellido,
                    correo,
                    password_hash,
                    body.rol,
                    (body.comunidad or "Edificio Central").strip(),
                    (body.departamento.strip() if body.departamento else None)
                )

                if not nuevo:
                    raise HTTPException(
                        status_code=409,
                        detail="Ya existe un usuario con ese correo."
                    )

                await conn.execute(
                    """
                    INSERT INTO TOKEN_ACTIVACION
                    (
                        usuario_id,
                        token_hash,
                        fecha_expiracion
                    )
                    VALUES ($1, $2, $3);
                    """,
                    nuevo["id_usuario"],
                    token_hash,
                    expiracion
                )

                await conn.execute(
                    """
                    INSERT INTO log_auditoria
                    (usuario_id, accion, detalle)
                    VALUES ($1, 'CREATE_USUARIO', $2);
                    """,
                    usuario.id_usuario,
                    f"Usuario creado: {correo}"
                )

        # El correo se envía después del COMMIT
        enlace = (
            f"{frontend_url.rstrip('/')}"
            f"/activar-cuenta?token={token}"
        )

        mensaje = (
            f"Hola {body.nombre},\n\n"
            "Un administrador ha creado tu cuenta "
            "en SupportAI.\n\n"
            f"Correo de acceso: {correo}\n\n"
            "Para crear tu contraseña ingresa aquí:\n"
            f"{enlace}\n\n"
            "Este enlace vence en 30 minutos.\n\n"
            "Equipo SupportAI"
        )

        correo_enviado = True

        try:
            await asyncio.to_thread(
                enviar_correo,
                correo,
                "Bienvenido a SupportAI - Activa tu cuenta",
                mensaje
            )
        except Exception:
            correo_enviado = False
            logger.exception(
                "No se pudo enviar la invitación al usuario %s",
                nuevo["id_usuario"]
            )

        return {
            **dict(nuevo),
            "cuenta_activada": False,
            "correo_enviado": correo_enviado,
            "mensaje": (
                "Usuario creado. Invitación enviada."
                if correo_enviado
                else "Usuario creado, pero no se pudo enviar "
                     "la invitación."
            )
        }

    except HTTPException:
        raise
    except Exception:
        logger.exception("Error al crear usuario")
        raise HTTPException(
            status_code=500,
            detail="Ocurrió un error al crear el usuario."
        )



# ============================================================
# Presencia en tiempo real - cualquier usuario autenticado
# ============================================================

@router.post("/usuarios/heartbeat")
async def heartbeat_usuario(usuario: UsuarioToken = Depends(get_usuario_actual)):
    """Actualiza el timestamp para mantener al usuario logueado en estado Online."""
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE USUARIO SET ultima_conexion = NOW() WHERE id_usuario = $1;",
                usuario.id_usuario
            )
        return {"status": "ok"}
    except Exception as e:
        logger.error("Error en heartbeat: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al actualizar la presencia.")


@router.post("/usuarios/desconectar")
async def desconectar_usuario(usuario: UsuarioToken = Depends(get_usuario_actual)):
    """Limpia el estado al cerrar sesión y registra el evento de LOGOUT en auditoría."""
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE USUARIO 
                    SET ultima_conexion = NOW() - INTERVAL '10 minutes' 
                    WHERE id_usuario = $1;
                    """,
                    usuario.id_usuario
                )
                # Invalida el JWT actual: get_usuario_actual compara la versión del token con la de la BD
                await conn.execute(
                    "UPDATE USUARIO SET version_sesion = version_sesion + 1 WHERE id_usuario = $1;",
                    usuario.id_usuario
                )
                await conn.execute(
                    """
                    INSERT INTO log_auditoria (usuario_id, accion, detalle)
                    VALUES ($1, 'LOGOUT', 'Cierre de sesión voluntario');
                    """,
                    usuario.id_usuario
                )
        return {"status": "desconectado"}
    except Exception as e:
        logger.error("Error en desconectar_usuario: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al cerrar la sesión.")


# ============================================================
# Suspensión temporal de cuentas por gastos comunes
# ============================================================

class SuspenderUsuarioRequest(BaseModel):
    motivo: str = "Gastos comunes pendientes"
    enviar_email: bool = True

class ReactivarUsuarioRequest(BaseModel):
    motivo: str = "Regularización de pago de gastos comunes"
    marcar_al_dia: bool = True
    enviar_email: bool = True

class ActualizarGastosComunesRequest(BaseModel):
    comunidad: Optional[str] = None
    departamento: Optional[str] = None
    estado_gastos_comunes: Optional[str] = None


@router.get("/residentes-gastos-comunes")
async def listar_residentes_gastos_comunes(
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Retorna la lista de residentes (rol Cliente) con su situación de gastos comunes,
    estado de suspensión, historial reciente y estado de notificación.
    """
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT 
                    u.id_usuario,
                    u.nombre,
                    u.apellido,
                    u.correo,
                    u.comunidad,
                    u.departamento,
                    u.suspendido,
                    u.motivo_suspension,
                    u.fecha_suspension,
                    u.fecha_reactivacion,
                    u.estado_gastos_comunes,
                    u.admin_suspension_id,
                    admin_s.nombre || ' ' || admin_s.apellido AS admin_suspension_nombre,
                    ult_h.email_estado AS ultimo_email_estado,
                    ult_h.email_error AS ultimo_email_error,
                    ult_h.fecha AS ultimo_email_fecha,
                    (SELECT COUNT(*)::INT FROM historial_suspension h WHERE h.usuario_id = u.id_usuario) AS total_eventos_suspension
                FROM USUARIO u
                INNER JOIN ROL r ON u.rol = r.id_rol
                LEFT JOIN USUARIO admin_s ON u.admin_suspension_id = admin_s.id_usuario
                LEFT JOIN LATERAL (
                    SELECT email_estado, email_error, fecha 
                    FROM historial_suspension h 
                    WHERE h.usuario_id = u.id_usuario 
                    ORDER BY h.fecha DESC 
                    LIMIT 1
                ) ult_h ON TRUE
                WHERE r.nombre = 'Cliente'
                ORDER BY u.suspendido DESC, 
                         CASE WHEN u.estado_gastos_comunes = 'Pendiente' THEN 0 ELSE 1 END,
                         u.nombre ASC;
                """
            )

        return [
            {
                "id_usuario": r["id_usuario"],
                "nombre": f"{r['nombre']} {r['apellido']}",
                "nombre_pila": r["nombre"],
                "apellido": r["apellido"],
                "correo": r["correo"],
                "comunidad": r["comunidad"] or "Edificio Central",
                "departamento": r["departamento"],
                "suspendido": bool(r["suspendido"]),
                "motivo_suspension": r["motivo_suspension"],
                "fecha_suspension": str(r["fecha_suspension"])[:19] if r["fecha_suspension"] else None,
                "fecha_reactivacion": str(r["fecha_reactivacion"])[:19] if r["fecha_reactivacion"] else None,
                "estado_gastos_comunes": r["estado_gastos_comunes"] or "Al día",
                "admin_suspension_id": r["admin_suspension_id"],
                "admin_suspension_nombre": r["admin_suspension_nombre"],
                "ultimo_email_estado": r["ultimo_email_estado"] or ("SIMULADO" if r["suspendido"] else None),
                "ultimo_email_error": r["ultimo_email_error"],
                "total_eventos_suspension": r["total_eventos_suspension"]
            }
            for r in rows
        ]
    except Exception as e:
        logger.error("Error en GET /api/admin/residentes-gastos-comunes: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Error al listar residentes y gastos comunes.")


@router.post("/usuarios/{id_usuario}/suspender")
async def suspender_cuenta_usuario(
    id_usuario: int,
    body: SuspenderUsuarioRequest,
    admin: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Suspende temporalmente la cuenta de un residente por gastos comunes pendientes.
    - Invalida tokens activos incrementando version_sesion.
    - Actualiza el estado en USUARIO.
    - Registra en historial_suspension y log_auditoria.
    - Envía automáticamente correo oficial de suspensión (o simulación en dev).
    """
    pool = obtener_db_pool()
    motivo = (body.motivo or "Pagos pendientes de gastos comunes").strip()

    try:
        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                """
                SELECT u.id_usuario, u.nombre, u.apellido, u.correo, u.rol, r.nombre AS rol_nombre,
                       u.suspendido, u.comunidad, u.departamento
                FROM USUARIO u
                INNER JOIN ROL r ON u.rol = r.id_rol
                WHERE u.id_usuario = $1;
                """,
                id_usuario
            )
            if not user:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")

            if user["id_usuario"] == admin.id_usuario:
                raise HTTPException(status_code=400, detail="No puedes suspender tu propia cuenta de administrador.")

            if user["rol_nombre"] == "Administrador":
                raise HTTPException(status_code=400, detail="No está permitido suspender cuentas con rol Administrador.")

            if user["suspendido"]:
                raise HTTPException(status_code=400, detail="Esta cuenta ya se encuentra suspendida.")

            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE USUARIO
                    SET 
                        suspendido = TRUE,
                        motivo_suspension = $1,
                        fecha_suspension = NOW(),
                        fecha_reactivacion = NULL,
                        admin_suspension_id = $2,
                        estado_gastos_comunes = 'Pendiente',
                        version_sesion = version_sesion + 1
                    WHERE id_usuario = $3;
                    """,
                    motivo,
                    admin.id_usuario,
                    id_usuario
                )

                id_historial = await conn.fetchval(
                    """
                    INSERT INTO historial_suspension (
                        usuario_id, admin_id, accion, motivo, fecha, email_enviado, email_estado
                    )
                    VALUES ($1, $2, 'SUSPENSION', $3, NOW(), FALSE, 'PENDIENTE')
                    RETURNING id_suspension;
                    """,
                    id_usuario,
                    admin.id_usuario,
                    motivo
                )

                await conn.execute(
                    """
                    INSERT INTO log_auditoria (usuario_id, accion, detalle)
                    VALUES ($1, 'SUSPENSION_CUENTA', $2);
                    """,
                    admin.id_usuario,
                    f"Suspensión de cuenta {user['correo']} (ID {id_usuario}) por motivo: {motivo}"
                )

        # Despacho de correo oficial
        email_resultado = {"estado": "no_solicitado"}
        email_enviado = False
        email_estado = "NO_ENVIADO"
        email_error = None

        if body.enviar_email:
            try:
                nombre_completo = f"{user['nombre']} {user['apellido']}".strip()
                res = await asyncio.to_thread(
                    enviar_correo_suspension,
                    destinatario=user["correo"],
                    nombre_residente=nombre_completo,
                    comunidad=user["comunidad"],
                    motivo=motivo
                )
                email_resultado = res
                email_enviado = (res.get("estado") in ("enviado", "simulado"))
                email_estado = "ENVIADO" if res.get("estado") == "enviado" else "SIMULADO"
            except Exception as e:
                logger.error("Error al despachar correo de suspensión para %s: %s", user["correo"], e)
                email_enviado = False
                email_estado = "ERROR"
                email_error = str(e)

            try:
                async with pool.acquire() as conn:
                    await conn.execute(
                        """
                        UPDATE historial_suspension
                        SET email_enviado = $1, email_estado = $2, email_error = $3
                        WHERE id_suspension = $4;
                        """,
                        email_enviado,
                        email_estado,
                        email_error,
                        id_historial
                    )
            except Exception:
                logger.exception("Error actualizando email_estado en historial_suspension")

        return {
            "exito": True,
            "id_usuario": id_usuario,
            "nombre": f"{user['nombre']} {user['apellido']}",
            "correo": user["correo"],
            "suspendido": True,
            "motivo": motivo,
            "email_enviado": email_enviado,
            "email_estado": email_estado,
            "email_error": email_error,
            "mensaje": f"La cuenta de {user['nombre']} ha sido suspendida temporalmente."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error al suspender usuario %s: %s", id_usuario, e)
        raise HTTPException(status_code=500, detail="Ocurrió un error al suspender la cuenta.")


@router.post("/usuarios/{id_usuario}/reactivar")
async def reactivar_cuenta_usuario(
    id_usuario: int,
    body: ReactivarUsuarioRequest,
    admin: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Reactiva la cuenta de un residente previamente suspendida.
    - Restaura acceso a la plataforma.
    - Registra en historial_suspension y log_auditoria.
    - Envía automáticamente correo de confirmación de reactivación.
    """
    pool = obtener_db_pool()
    motivo = (body.motivo or "Regularización de pago de gastos comunes").strip()

    try:
        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                """
                SELECT u.id_usuario, u.nombre, u.apellido, u.correo, u.suspendido, u.comunidad
                FROM USUARIO u
                WHERE u.id_usuario = $1;
                """,
                id_usuario
            )
            if not user:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")

            if not user["suspendido"]:
                raise HTTPException(status_code=400, detail="Esta cuenta ya se encuentra activa.")

            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE USUARIO
                    SET 
                        suspendido = FALSE,
                        motivo_suspension = NULL,
                        fecha_reactivacion = NOW(),
                        admin_suspension_id = $1,
                        estado_gastos_comunes = CASE WHEN $2 THEN 'Al día' ELSE estado_gastos_comunes END,
                        version_sesion = version_sesion + 1
                    WHERE id_usuario = $3;
                    """,
                    admin.id_usuario,
                    body.marcar_al_dia,
                    id_usuario
                )

                id_historial = await conn.fetchval(
                    """
                    INSERT INTO historial_suspension (
                        usuario_id, admin_id, accion, motivo, fecha, email_enviado, email_estado
                    )
                    VALUES ($1, $2, 'REACTIVACION', $3, NOW(), FALSE, 'PENDIENTE')
                    RETURNING id_suspension;
                    """,
                    id_usuario,
                    admin.id_usuario,
                    motivo
                )

                await conn.execute(
                    """
                    INSERT INTO log_auditoria (usuario_id, accion, detalle)
                    VALUES ($1, 'REACTIVACION_CUENTA', $2);
                    """,
                    admin.id_usuario,
                    f"Reactivación de cuenta {user['correo']} (ID {id_usuario}) por motivo: {motivo}"
                )

        # Despacho de correo de reactivación
        email_resultado = {"estado": "no_solicitado"}
        email_enviado = False
        email_estado = "NO_ENVIADO"
        email_error = None

        if body.enviar_email:
            try:
                nombre_completo = f"{user['nombre']} {user['apellido']}".strip()
                res = await asyncio.to_thread(
                    enviar_correo_reactivacion,
                    destinatario=user["correo"],
                    nombre_residente=nombre_completo,
                    comunidad=user["comunidad"]
                )
                email_resultado = res
                email_enviado = (res.get("estado") in ("enviado", "simulado"))
                email_estado = "ENVIADO" if res.get("estado") == "enviado" else "SIMULADO"
            except Exception as e:
                logger.error("Error al despachar correo de reactivación para %s: %s", user["correo"], e)
                email_enviado = False
                email_estado = "ERROR"
                email_error = str(e)

            try:
                async with pool.acquire() as conn:
                    await conn.execute(
                        """
                        UPDATE historial_suspension
                        SET email_enviado = $1, email_estado = $2, email_error = $3
                        WHERE id_suspension = $4;
                        """,
                        email_enviado,
                        email_estado,
                        email_error,
                        id_historial
                    )
            except Exception:
                logger.exception("Error actualizando email_estado en historial_suspension")

        return {
            "exito": True,
            "id_usuario": id_usuario,
            "nombre": f"{user['nombre']} {user['apellido']}",
            "correo": user["correo"],
            "suspendido": False,
            "email_enviado": email_enviado,
            "email_estado": email_estado,
            "email_error": email_error,
            "mensaje": f"La cuenta de {user['nombre']} ha sido reactivada exitosamente."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error al reactivar usuario %s: %s", id_usuario, e)
        raise HTTPException(status_code=500, detail="Ocurrió un error al reactivar la cuenta.")


@router.get("/usuarios/{id_usuario}/historial-suspensiones")
async def obtener_historial_suspensiones(
    id_usuario: int,
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Retorna el historial cronológico de suspensiones, reactivaciones y estados de correo para un usuario.
    """
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                """
                SELECT id_usuario, nombre, apellido, correo, suspendido, motivo_suspension,
                       fecha_suspension, fecha_reactivacion, comunidad, departamento, estado_gastos_comunes
                FROM USUARIO
                WHERE id_usuario = $1;
                """,
                id_usuario
            )
            if not user:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")

            rows = await conn.fetch(
                """
                SELECT 
                    h.id_suspension,
                    h.accion,
                    h.motivo,
                    h.fecha,
                    h.email_enviado,
                    h.email_estado,
                    h.email_error,
                    h.admin_id,
                    a.nombre || ' ' || a.apellido AS admin_nombre,
                    a.correo AS admin_correo
                FROM historial_suspension h
                LEFT JOIN USUARIO a ON h.admin_id = a.id_usuario
                WHERE h.usuario_id = $1
                ORDER BY h.fecha DESC;
                """,
                id_usuario
            )

        return {
            "usuario": {
                "id_usuario": user["id_usuario"],
                "nombre": f"{user['nombre']} {user['apellido']}",
                "correo": user["correo"],
                "suspendido": bool(user["suspendido"]),
                "motivo_suspension": user["motivo_suspension"],
                "fecha_suspension": str(user["fecha_suspension"])[:19] if user["fecha_suspension"] else None,
                "fecha_reactivacion": str(user["fecha_reactivacion"])[:19] if user["fecha_reactivacion"] else None,
                "comunidad": user["comunidad"] or "Edificio Central",
                "departamento": user["departamento"],
                "estado_gastos_comunes": user["estado_gastos_comunes"] or "Al día"
            },
            "total": len(rows),
            "historial": [
                {
                    "id_suspension": r["id_suspension"],
                    "accion": r["accion"],
                    "motivo": r["motivo"],
                    "fecha": str(r["fecha"])[:19] if r["fecha"] else None,
                    "email_enviado": bool(r["email_enviado"]),
                    "email_estado": r["email_estado"],
                    "email_error": r["email_error"],
                    "admin_id": r["admin_id"],
                    "admin_nombre": r["admin_nombre"] or "Administrador"
                }
                for r in rows
            ]
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error al consultar historial de suspensiones de usuario %s: %s", id_usuario, e)
        raise HTTPException(status_code=500, detail="Error al consultar el historial de suspensiones.")


@router.post("/usuarios/{id_usuario}/reintentar-notificacion-suspension")
async def reintentar_notificacion_suspension(
    id_usuario: int,
    admin: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Reintenta el envío de la notificación por correo electrónico a un residente cuya cuenta esté suspendida.
    """
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                """
                SELECT id_usuario, nombre, apellido, correo, suspendido, motivo_suspension, comunidad
                FROM USUARIO
                WHERE id_usuario = $1;
                """,
                id_usuario
            )
            if not user:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")

            if not user["suspendido"]:
                raise HTTPException(status_code=400, detail="El usuario no se encuentra suspendido actualmente.")

        nombre_completo = f"{user['nombre']} {user['apellido']}".strip()
        email_resultado = {}
        email_enviado = False
        email_estado = "NO_ENVIADO"
        email_error = None

        try:
            res = await asyncio.to_thread(
                enviar_correo_suspension,
                destinatario=user["correo"],
                nombre_residente=nombre_completo,
                comunidad=user["comunidad"],
                motivo=user["motivo_suspension"]
            )
            email_resultado = res
            email_enviado = (res.get("estado") in ("enviado", "simulado"))
            email_estado = "ENVIADO" if res.get("estado") == "enviado" else "SIMULADO"
        except Exception as e:
            logger.error("Error al reintentar correo de suspensión para %s: %s", user["correo"], e)
            email_enviado = False
            email_estado = "ERROR"
            email_error = str(e)

        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO historial_suspension (
                    usuario_id, admin_id, accion, motivo, fecha, email_enviado, email_estado, email_error
                )
                VALUES ($1, $2, 'REINTENTO_NOTIFICACION', $3, NOW(), $4, $5, $6);
                """,
                id_usuario,
                admin.id_usuario,
                "Reintento manual de notificación por correo",
                email_enviado,
                email_estado,
                email_error
            )

        return {
            "exito": True,
            "email_enviado": email_enviado,
            "email_estado": email_estado,
            "email_error": email_error,
            "mensaje": "Notificación reenviada exitosamente." if email_enviado else f"Fallo al enviar correo: {email_error}"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error al reintentar notificación para usuario %s: %s", id_usuario, e)
        raise HTTPException(status_code=500, detail="Error al reintentar la notificación.")


@router.put("/usuarios/{id_usuario}/gastos-comunes")
async def actualizar_gastos_comunes(
    id_usuario: int,
    body: ActualizarGastosComunesRequest,
    admin: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Actualiza la información de comunidad, departamento o estado de gastos comunes de un residente.
    """
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            user = await conn.fetchrow(
                "SELECT id_usuario, correo, comunidad, departamento, estado_gastos_comunes FROM USUARIO WHERE id_usuario = $1;",
                id_usuario
            )
            if not user:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")

            nuevo_edificio = body.comunidad.strip() if body.comunidad is not None else user["comunidad"]
            nuevo_depto = body.departamento.strip() if body.departamento is not None else user["departamento"]
            nuevo_estado = body.estado_gastos_comunes.strip() if body.estado_gastos_comunes is not None else user["estado_gastos_comunes"]

            await conn.execute(
                """
                UPDATE USUARIO
                SET comunidad = $1, departamento = $2, estado_gastos_comunes = $3
                WHERE id_usuario = $4;
                """,
                nuevo_edificio,
                nuevo_depto,
                nuevo_estado,
                id_usuario
            )

            await conn.execute(
                """
                INSERT INTO log_auditoria (usuario_id, accion, detalle)
                VALUES ($1, 'ACTUALIZAR_GASTOS_COMUNES', $2);
                """,
                admin.id_usuario,
                f"Actualización de datos para {user['correo']}: comunidad='{nuevo_edificio}', depto='{nuevo_depto}', estado='{nuevo_estado}'"
            )

        return {
            "exito": True,
            "id_usuario": id_usuario,
            "comunidad": nuevo_edificio,
            "departamento": nuevo_depto,
            "estado_gastos_comunes": nuevo_estado,
            "mensaje": "Información de gastos comunes actualizada."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error al actualizar gastos comunes de usuario %s: %s", id_usuario, e)
        raise HTTPException(status_code=500, detail="Error al actualizar información.")


# ==================================
# Gestión de la base de conocimiento
# ==================================

@router.patch("/documentos/{id_documento}/toggle")
async def toggle_estado_documentos(
    id_documento: int,
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """Alterna el estado publicado/borrador de un documento (RN-01) y lo audita."""
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                doc = await conn.fetchrow(
                    """
                    UPDATE DOCUMENTO 
                    SET activo = NOT COALESCE(activo, TRUE)
                    WHERE id_documento = $1
                    RETURNING id_documento, titulo, activo;
                    """,
                    id_documento
                )

                if not doc:
                    raise HTTPException(status_code=404, detail="Documento no encontrado.")

                nuevo_estado = "Publicado" if doc["activo"] else "Despublicado"

                await conn.execute(
                    """
                    INSERT INTO log_auditoria (usuario_id, accion, detalle)
                    VALUES ($1, 'TOGGLE_DOCUMENTO', $2);
                    """,
                    usuario.id_usuario,
                    f"Documento '{doc['titulo']}' marcado como {nuevo_estado}"
                )

                return {
                    "id_documento": doc["id_documento"],
                    "titulo": doc["titulo"],
                    "activo": doc["activo"]
                }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error en toggle_estado_documento: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al actualizar el documento.")


@router.put("/documentos/{id_documento}")
async def actualizar_documento(
    id_documento: int,
    titulo: Optional[str] = Form(None),
    archivo: Optional[UploadFile] = File(None),
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    
    pool = obtener_db_pool()
    try:
        async with pool.acquire() as conn:
            # 1. Verificar existencia con las columnas reales
            doc_existente = await conn.fetchrow(
                "SELECT id_documento, titulo, ruta_archivo FROM DOCUMENTO WHERE id_documento = $1;",
                id_documento
            )
            if not doc_existente:
                raise HTTPException(status_code=404, detail="Documento no encontrado.")

            nuevo_titulo = titulo.strip() if titulo and titulo.strip() else doc_existente["titulo"]

            # ============================================================
            # Caso 1: Solo cambio de título (sin reindexación)
            # ============================================================
            if not archivo or not archivo.filename:
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE DOCUMENTO SET titulo = $1 WHERE id_documento = $2;",
                        nuevo_titulo, id_documento
                    )
                    await conn.execute(
                        """
                        INSERT INTO log_auditoria (usuario_id, accion, detalle)
                        VALUES ($1, 'UPDATE_DOCUMENTO', $2);
                        """,
                        usuario.id_usuario,
                        f"Título del documento #{id_documento} actualizado a '{nuevo_titulo}'"
                    )

                return {
                    "status": "ok",
                    "mensaje": "Título actualizado con éxito.",
                    "reindexado": False,
                    "titulo": nuevo_titulo
                }

            # ============================================================
            # Caso 2: Reemplazo de archivo y reindexación vectorial RAG
            # ============================================================

            # Valida extensión (pdf/docx/txt) y tamaño máximo (25 MB)
            contenido_bytes, extension = await leer_archivo_validado(archivo)

            # extraer_texto y fragmentar_texto son funciones síncronas (sin await)
            texto = extraer_texto(contenido_bytes, TIPOS_PERMITIDOS[extension])
            if not texto or not texto.strip():
                raise HTTPException(
                    status_code=400,
                    detail="No fue posible extraer texto legible del documento seleccionado."
                )

            chunks = fragmentar_texto(texto)
            if not chunks:
                raise HTTPException(status_code=400, detail="No se obtuvieron fragmentos de texto válidos.")

            embeddings = [generar_embedding_documento(chunk) for chunk in chunks]

            nombre_original = sanitizar_nombre_archivo(archivo.filename)
            ruta_bd = guardar_archivo(contenido_bytes, archivo.filename)

            # Transacción atómica en PostgreSQL
            async with conn.transaction():
                # 1. Purgar vectores anteriores
                await conn.execute(
                    "DELETE FROM FRAGMENTO WHERE documento_id = $1;",
                    id_documento
                )

                # 2. Insertar los nuevos fragmentos en pgvector
                for i, (chunk, vector) in enumerate(zip(chunks, embeddings)):
                    vector_str = f"[{','.join(map(str, vector))}]"
                    await conn.execute(
                        """
                        INSERT INTO FRAGMENTO (documento_id, contenido, embedding, orden)
                        VALUES ($1, $2, $3::vector, $4);
                        """,
                        id_documento, chunk, vector_str, i + 1
                    )

                # 3. Actualizar la tabla DOCUMENTO
                await conn.execute(
                    """
                    UPDATE DOCUMENTO 
                    SET titulo = $1,
                        ruta_archivo = $2,
                        fecha_carga = NOW()
                    WHERE id_documento = $3;
                    """,
                    nuevo_titulo, ruta_bd, id_documento
                )

                # 4. Registrar trazabilidad
                await conn.execute(
                    """
                    INSERT INTO log_auditoria (usuario_id, accion, detalle)
                    VALUES ($1, 'REINDEX_DOCUMENTO', $2);
                    """,
                    usuario.id_usuario,
                    f"Documento #{id_documento} reindexado con '{nombre_original}' ({len(chunks)} fragmentos)"
                )

            return {
                "status": "ok",
                "mensaje": "Documento y vectores RAG actualizados con éxito.",
                "reindexado": True,
                "fragmentos_totales": len(chunks),
                "titulo": nuevo_titulo
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error en PUT /documentos/%s: %s", id_documento, e, exc_info=True)
        raise HTTPException(status_code=500, detail="Ocurrió un error al actualizar el documento.")


# ==========================================
# DIAGNÓSTICO Y GESTIÓN DE LA API DE GMAIL
# ==========================================

class ProbarGmailRequest(BaseModel):
    destinatario: EmailStr


@router.get("/gmail/estado")
async def consultar_estado_gmail(
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Comprueba el estado de configuración y autenticación OAuth 2.0 de Gmail,
    permitiendo diagnosticar si las credenciales y el refresh token están activos.
    """
    resultado_conexion = await asyncio.to_thread(probar_conexion_gmail)
    return resultado_conexion


@router.post("/gmail/probar")
async def enviar_correo_prueba(
    body: ProbarGmailRequest,
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Envía un correo de prueba para verificar el correcto funcionamiento
    del flujo de despacho y la validez de los permisos de Gmail.
    """
    destinatario = body.destinatario.strip().lower()
    asunto = "SupportAI - Verificación de Integración Gmail"
    mensaje = (
        "¡Hola!\n\n"
        "Este es un mensaje de prueba generado desde la plataforma SupportAI "
        "para certificar que la integración con la API de Gmail (OAuth 2.0) "
        "funciona de manera exitosa y estable.\n\n"
        f"Fecha y hora de despacho: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
        f"Solicitado por el administrador ID #{usuario.id_usuario}.\n\n"
        "Equipo SupportAI"
    )

    try:
        resultado = await asyncio.to_thread(enviar_correo, destinatario, asunto, mensaje)

        pool = obtener_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO log_auditoria (usuario_id, accion, detalle)
                VALUES ($1, 'PRUEBA_GMAIL', $2);
                """,
                usuario.id_usuario,
                f"Prueba de correo a {destinatario}: estado {resultado.get('estado')}"
            )

        return {
            "exito": True,
            "mensaje": f"Correo de prueba despachado a {destinatario}",
            "resultado": resultado
        }
    except Exception as e:
        logger.error("Error al enviar correo de prueba a %s: %s", destinatario, e)
        raise HTTPException(
            status_code=500,
            detail=f"Fallo al enviar correo mediante Gmail: {str(e)}"
        )


@router.get("/gmail/mensajes")
async def consultar_correos_recientes(
    usuario: UsuarioToken = Depends(requiere_rol("Administrador"))
):
    """
    Obtiene los correos recientes recibidos en la bandeja de entrada para verificar
    si la cuenta configurada tiene capacidad de recepción y lectura.
    """
    mensajes = await asyncio.to_thread(listar_correos_recientes, 5)
    return {
        "total": len(mensajes),
        "mensajes": mensajes
    }
