"""Initialization of dashboard_permissions table in US PostgreSQL database."""

from __future__ import annotations

import logging
import os
from typing import Any

import psycopg2
from psycopg2.extensions import connection

LOGGER = logging.getLogger(__name__)

DASHBOARD_PERMISSIONS_TABLE_SQL = """
-- Создаём таблицу, если её ещё нет
CREATE TABLE IF NOT EXISTS dashboard_permissions (
    id integer NOT NULL,
    user_id bigint NOT NULL,
    entry_id bigint NOT NULL,
    access_level character varying(50) NOT NULL DEFAULT 'view',
    granted_by bigint,
    granted_at timestamp without time zone DEFAULT now()
);

-- Последовательность для id
CREATE SEQUENCE IF NOT EXISTS dashboard_permissions_id_seq
    AS integer START WITH 1 INCREMENT BY 1 NO MINVALUE NO MAXVALUE CACHE 1;

ALTER SEQUENCE dashboard_permissions_id_seq OWNED BY dashboard_permissions.id;

ALTER TABLE dashboard_permissions
    ALTER COLUMN id SET DEFAULT nextval('dashboard_permissions_id_seq'::regclass);

-- Первичный ключ
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'dashboard_permissions_pkey'
          AND conrelid = 'dashboard_permissions'::regclass
    ) THEN
        ALTER TABLE dashboard_permissions
            ADD CONSTRAINT dashboard_permissions_pkey PRIMARY KEY (id);
    END IF;
END $$;

-- Уникальное ограничение (user_id, entry_id)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'dashboard_permissions_user_id_entry_id_key'
          AND conrelid = 'dashboard_permissions'::regclass
    ) THEN
        ALTER TABLE dashboard_permissions
            ADD CONSTRAINT dashboard_permissions_user_id_entry_id_key UNIQUE (user_id, entry_id);
    END IF;
END $$;

-- Индексы
CREATE INDEX IF NOT EXISTS idx_dashboard_permissions_entry ON dashboard_permissions USING btree (entry_id);
CREATE INDEX IF NOT EXISTS idx_dashboard_permissions_user ON dashboard_permissions USING btree (user_id);

-- Если таблица существовала со старыми типами — приводим к актуальным
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'dashboard_permissions'
          AND column_name = 'user_id'
          AND data_type <> 'bigint'
    ) THEN
        ALTER TABLE dashboard_permissions
            ALTER COLUMN user_id TYPE bigint USING user_id::bigint;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'dashboard_permissions'
          AND column_name = 'entry_id'
          AND data_type <> 'bigint'
    ) THEN
        ALTER TABLE dashboard_permissions
            ALTER COLUMN entry_id TYPE bigint USING entry_id::bigint;
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'dashboard_permissions'
          AND column_name = 'granted_by'
          AND data_type <> 'bigint'
    ) THEN
        ALTER TABLE dashboard_permissions
            ALTER COLUMN granted_by TYPE bigint USING granted_by::bigint;
    END IF;
END $$;
"""


def _get_us_pg_dsn() -> str | None:
    """Get PostgreSQL DSN for US database from environment."""
    # Try to get DSN from environment variables
    pg_host = os.environ.get("POSTGRES_HOST", "postgres")
    pg_port = os.environ.get("POSTGRES_PORT", "5432")
    pg_user = os.environ.get("POSTGRES_USER", "pg-user")
    pg_password = os.environ.get("POSTGRES_PASSWORD", "postgres")
    pg_db = os.environ.get("POSTGRES_DB_US", "pg-us-db")

    return f"host={pg_host} port={pg_port} user={pg_user} password={pg_password} dbname={pg_db}"


def ensure_dashboard_permissions_table(conn: connection) -> None:
    """Ensure dashboard_permissions table exists in the database."""
    try:
        with conn.cursor() as cur:
            cur.execute(DASHBOARD_PERMISSIONS_TABLE_SQL)
        conn.commit()
        LOGGER.info("dashboard_permissions table is ready.")
    except Exception as e:
        conn.rollback()
        LOGGER.warning("Failed to ensure dashboard_permissions table: %s", e)


def init_dashboard_permissions_table() -> None:
    """Initialize dashboard_permissions table in US PostgreSQL database."""
    try:
        dsn = _get_us_pg_dsn()
        if not dsn:
            LOGGER.warning("No PostgreSQL DSN found for US database, skipping dashboard_permissions init")
            return

        LOGGER.info("Ensuring dashboard_permissions table exists in US database...")
        conn = psycopg2.connect(dsn)
        try:
            ensure_dashboard_permissions_table(conn)
        finally:
            conn.close()
    except Exception as e:
        LOGGER.warning("Failed to initialize dashboard_permissions table: %s", e)
