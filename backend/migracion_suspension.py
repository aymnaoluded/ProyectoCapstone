import asyncio
import os
from dotenv import load_dotenv
import asyncpg

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

MIGRATION_SQL = """
-- 1. Agregar columnas a USUARIO si no existen
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS suspendido BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS motivo_suspension TEXT;
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS fecha_suspension TIMESTAMPTZ;
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS fecha_reactivacion TIMESTAMPTZ;
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS admin_suspension_id INT REFERENCES USUARIO(id_usuario);
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS comunidad VARCHAR(150) NOT NULL DEFAULT 'Edificio Central';
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS departamento VARCHAR(50);
ALTER TABLE USUARIO ADD COLUMN IF NOT EXISTS estado_gastos_comunes VARCHAR(50) NOT NULL DEFAULT 'Al día';

-- 2. Crear tabla historial_suspension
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

-- 3. Índices de optimización
CREATE INDEX IF NOT EXISTS idx_historial_suspension_usuario ON historial_suspension(usuario_id);
CREATE INDEX IF NOT EXISTS idx_usuario_suspendido ON USUARIO(suspendido);
"""

async def run_migration():
    database_url = os.getenv("DATABASE_URL")
    print(f"Conectando a {database_url}...")
    conn = await asyncpg.connect(database_url)
    try:
        print("Ejecutando migración SQL...")
        await conn.execute(MIGRATION_SQL)
        print("Migración completada exitosamente.")

        # Verificar columnas en USUARIO
        cols = await conn.fetch(
            """
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_name = 'usuario'
            ORDER BY ordinal_position;
            """
        )
        print("\nColumnas actuales de USUARIO:")
        for c in cols:
            print(f" - {c['column_name']} ({c['data_type']}) default={c['column_default']}")

        # Verificar tabla historial_suspension
        existe_historial = await conn.fetchval(
            "SELECT 1 FROM information_schema.tables WHERE table_name = 'historial_suspension';"
        )
        print(f"\n¿Tabla historial_suspension existe?: {bool(existe_historial)}")

    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(run_migration())
