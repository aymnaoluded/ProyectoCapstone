import os
import asyncpg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
pool: asyncpg.pool = None

async def iniciar_db_pool():
    global pool
    pool = await asyncpg.create_pool(
        dsn=DATABASE_URL,
        min_size=2,
        max_size=10
    )
    async with pool.acquire() as conn:
        # Migraciones automáticas idempotentes
        await conn.execute("ALTER TABLE CONVERSACION ADD COLUMN IF NOT EXISTS calificacion INTEGER;")
        await conn.execute("ALTER TABLE CONVERSACION ADD COLUMN IF NOT EXISTS titulo VARCHAR(255);")
        await conn.execute("ALTER TABLE DOCUMENTO ADD COLUMN IF NOT EXISTS hash_archivo VARCHAR(64);")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_documento_hash ON DOCUMENTO(hash_archivo);")

        # Columnas para suspensión y gastos comunes
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS suspendido BOOLEAN NOT NULL DEFAULT FALSE;")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS motivo_suspension TEXT;")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS fecha_suspension TIMESTAMPTZ;")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS fecha_reactivacion TIMESTAMPTZ;")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS admin_suspension_id INT REFERENCES USUARIO(id_usuario);")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS comunidad VARCHAR(150) NOT NULL DEFAULT 'Edificio Central';")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS departamento VARCHAR(50);")
        await conn.execute("ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS estado_gastos_comunes VARCHAR(50) NOT NULL DEFAULT 'Al día';")

        # Tabla de historial de suspensiones y reactivaciones
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS historial_suspension (
                id_suspension SERIAL PRIMARY KEY,
                usuario_id INT NOT NULL REFERENCES USUARIO(id_usuario) ON DELETE CASCADE,
                admin_id INT NOT NULL REFERENCES USUARIO(id_usuario),
                accion VARCHAR(30) NOT NULL,
                motivo TEXT,
                fecha TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                email_enviado BOOLEAN NOT NULL DEFAULT FALSE,
                email_estado VARCHAR(50) NOT NULL DEFAULT 'PENDIENTE',
                email_error TEXT
            );
        """)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_historial_suspension_usuario ON historial_suspension(usuario_id);")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_usuario_suspendido ON USUARIO(suspendido);")

async def cerrar_db_pool():
    global pool
    if pool:
        await pool.close()

def obtener_db_pool() -> asyncpg.Pool:
    return pool


