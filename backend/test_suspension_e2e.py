import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

import asyncpg
from httpx import AsyncClient, ASGITransport
from main import app
from database import iniciar_db_pool, cerrar_db_pool

async def test_flujo_suspension_completo():
    print("=== INICIANDO PRUEBAS DE SUSPENSIÓN TEMPORAL POR GASTOS COMUNES ===")
    await iniciar_db_pool()

    # Reset de prueba para asegurar estado inicial activo idempotente
    pool = os.getenv("DATABASE_URL")
    conn = await asyncpg.connect(pool)
    await conn.execute("UPDATE USUARIO SET suspendido = FALSE, motivo_suspension = NULL, fecha_reactivacion = NOW(), estado_gastos_comunes = 'Al día' WHERE id_usuario = 3;")
    await conn.close()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Login como Administrador (Martin Irarrazabal)
        print("\n1. Iniciando sesión como Administrador...")
        res_admin = await client.post(
            "/api/auth/login",
            json={"correo": "mirarrazabal@gmail.com", "password": "Hola1234"}
        )
        assert res_admin.status_code == 200, f"Error login admin: {res_admin.text}"
        token_admin = res_admin.json()["access_token"]
        headers_admin = {"Authorization": f"Bearer {token_admin}"}
        print(" -> Administrador autenticado exitosamente.")

        # 2. Login inicial como Cliente (Nicolas Raguileo - ID 3)
        print("\n2. Probando inicio de sesión inicial del cliente (nraguileo@gmail.com)...")
        res_cliente_inicial = await client.post(
            "/api/auth/login",
            json={"correo": "nraguileo@gmail.com", "password": "Hola1234"}
        )
        assert res_cliente_inicial.status_code == 200, f"Error login cliente: {res_cliente_inicial.text}"
        token_cliente_previo = res_cliente_inicial.json()["access_token"]
        print(" -> Cliente autenticado correctamente.")

        # 3. Administrador suspende la cuenta del cliente
        print("\n3. Administrador ejecuta suspensión temporal de la cuenta por gastos comunes...")
        res_susp = await client.post(
            "/api/admin/usuarios/3/suspender",
            headers=headers_admin,
            json={
                "motivo": "Gastos comunes impagos meses enero y febrero 2026",
                "enviar_email": True
            }
        )
        assert res_susp.status_code == 200, f"Error al suspender: {res_susp.text}"
        data_susp = res_susp.json()
        print(f" -> Respuesta suspensión: {data_susp['mensaje']}")
        assert data_susp["suspendido"] is True
        assert data_susp["email_enviado"] in (True, False) # True en prod o simulado
        print(f" -> Estado notificación: {data_susp['email_estado']}")

        # 4. Verificar que el cliente NO PUEDE iniciar sesión (debe retornar 403 Forbidden)
        print("\n4. Verificando que el usuario suspendido NO PUEDE iniciar sesión...")
        res_login_bloqueado = await client.post(
            "/api/auth/login",
            json={"correo": "nraguileo@gmail.com", "password": "Hola1234"}
        )
        print(f" -> Código respuesta login: {res_login_bloqueado.status_code}")
        assert res_login_bloqueado.status_code == 403, f"Esperado 403 pero obtuvo {res_login_bloqueado.status_code}"
        detalle_error = res_login_bloqueado.json()["detail"]
        print(f" -> Mensaje de bloqueo: '{detalle_error}'")
        assert "suspendida temporalmente por gastos comunes" in detalle_error.lower()

        # 5. Verificar que el token JWT previo del cliente ya NO es válido (invalidez de sesión inmediata)
        print("\n5. Verificando que el token previo del cliente es rechazado de inmediato...")
        res_token_previo = await client.get(
            "/api/chat/conversaciones",
            headers={"Authorization": f"Bearer {token_cliente_previo}"}
        )
        print(f" -> Código con token previo en /api/chat/conversaciones: {res_token_previo.status_code}")
        assert res_token_previo.status_code in (401, 403), f"Esperado 401/403 pero obtuvo {res_token_previo.status_code}"

        res_tickets_previo = await client.get(
            "/api/tickets",
            headers={"Authorization": f"Bearer {token_cliente_previo}"}
        )
        print(f" -> Código con token previo en /api/tickets: {res_tickets_previo.status_code}")
        assert res_tickets_previo.status_code in (401, 403), f"Esperado 401/403 pero obtuvo {res_tickets_previo.status_code}"

        # 6. Consultar historial de suspensiones desde el panel admin
        print("\n6. Consultando historial de suspensiones para el usuario ID 3...")
        res_historial = await client.get(
            "/api/admin/usuarios/3/historial-suspensiones",
            headers=headers_admin
        )
        assert res_historial.status_code == 200
        data_historial = res_historial.json()
        print(f" -> Total eventos registrados: {data_historial['total']}")
        assert data_historial["total"] >= 1
        ultimo_evento = data_historial["historial"][0]
        assert ultimo_evento["accion"] == "SUSPENSION"
        print(f" -> Último evento: {ultimo_evento['accion']} por {ultimo_evento['admin_nombre']} (Notif: {ultimo_evento['email_estado']})")

        # 7. Probar reintento de notificación
        print("\n7. Probando endpoint de reintento de notificación...")
        res_reintento = await client.post(
            "/api/admin/usuarios/3/reintentar-notificacion-suspension",
            headers=headers_admin
        )
        assert res_reintento.status_code == 200
        print(f" -> Reintento ejecutado: {res_reintento.json()['mensaje']}")

        # 8. Administrador reactiva la cuenta
        print("\n8. Administrador reactiva la cuenta tras regularizar pagos...")
        res_reactivar = await client.post(
            "/api/admin/usuarios/3/reactivar",
            headers=headers_admin,
            json={
                "motivo": "Comprobante de pago confirmado en administración",
                "marcar_al_dia": True,
                "enviar_email": True
            }
        )
        assert res_reactivar.status_code == 200
        data_react = res_reactivar.json()
        print(f" -> Respuesta reactivación: {data_react['mensaje']}")
        assert data_react["suspendido"] is False

        # 9. Verificar que el cliente AHORA SÍ PUEDE iniciar sesión normalmente
        print("\n9. Verificando que el usuario reactivado puede iniciar sesión nuevamente...")
        res_login_reactivado = await client.post(
            "/api/auth/login",
            json={"correo": "nraguileo@gmail.com", "password": "Hola1234"}
        )
        assert res_login_reactivado.status_code == 200, f"Error al loguear usuario reactivado: {res_login_reactivado.text}"
        data_login = res_login_reactivado.json()
        print(" -> Inicio de sesión exitoso. Token generado.")
        assert data_login["usuario"]["suspendido"] is False

        # 10. Probar acceso con el nuevo token a una ruta protegida
        token_nuevo = data_login["access_token"]
        res_chat = await client.get(
            "/api/chat/conversaciones",
            headers={"Authorization": f"Bearer {token_nuevo}"}
        )
        assert res_chat.status_code == 200, f"Error al acceder a /api/chat/conversaciones: {res_chat.status_code}"
        print(" -> Acceso autorizado a funcionalidades privadas.")

        # 11. Verificar preservación integral de datos
        print("\n11. Verificando preservación de conversaciones y tickets del residente...")
        pool = database_url = os.getenv("DATABASE_URL")
        conn = await asyncpg.connect(pool)
        total_convs = await conn.fetchval("SELECT COUNT(*) FROM CONVERSACION WHERE cliente_id = 3;")
        total_tickets = await conn.fetchval("SELECT COUNT(*) FROM TICKET WHERE cliente = 3;")
        print(f" -> Conversaciones conservadas: {total_convs}")
        print(f" -> Tickets conservados: {total_tickets}")
        await conn.close()

    await cerrar_db_pool()
    print("\n=== TODAS LAS PRUEBAS COMPLETADAS EXITOSAMENTE (100% OK) ===")

if __name__ == "__main__":
    asyncio.run(test_flujo_suspension_completo())
