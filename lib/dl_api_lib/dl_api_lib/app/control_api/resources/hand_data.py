"""
Hand Data API - сервис для работы с ручными данными (таблицы с префиксом hand_).
Перенесён внутрь control-api для устранения проблемы с роутингом.
"""
from __future__ import annotations

import os
import re
import logging
from typing import TYPE_CHECKING

from flask import request
from flask_restx import abort
from psycopg2.extras import RealDictCursor
from psycopg2.sql import SQL, Identifier, Literal
from datetime import date, datetime

from dl_api_lib.app.control_api.resources import API
from dl_api_lib.app.control_api.resources.base import BIResource
from dl_api_lib.api_decorators import schematic_request

if TYPE_CHECKING:
    from psycopg2.extensions import connection

LOGGER = logging.getLogger(__name__)

TABLE_PREFIX = "hand_"
VALID_FIELD_TYPES = {
    "text": "TEXT",
    "integer": "INTEGER",
    "real": "REAL",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
}

HAND_DB_HOST = os.environ.get("HAND_DB_HOST", "postgres")
HAND_DB_PORT = os.environ.get("HAND_DB_PORT", "5432")
HAND_DB_NAME = os.environ.get("HAND_DB_NAME", "database_cardio")
HAND_DB_USER = os.environ.get("HAND_DB_USER", "pg-user")
HAND_DB_PASSWORD = os.environ.get("HAND_DB_PASSWORD", "postgres")

US_DB_HOST = os.environ.get("US_DB_HOST", "postgres")
US_DB_PORT = os.environ.get("US_DB_PORT", "5432")
US_DB_NAME = os.environ.get("US_DB_NAME", "pg-us-db")
US_DB_USER = os.environ.get("US_DB_USER", "pg-user")
US_DB_PASSWORD = os.environ.get("US_DB_PASSWORD", "postgres")

CONTROL_API_CRYPTO_KEY = os.environ.get("CONTROL_API_CRYPTO_KEY", "")

_connections_cache: dict = {}


def get_us_db_connection() -> "connection":
    import psycopg2
    return psycopg2.connect(
        host=US_DB_HOST, port=US_DB_PORT, dbname=US_DB_NAME,
        user=US_DB_USER, password=US_DB_PASSWORD,
    )


def get_data_db_connection(connection_id: str | None = None) -> "connection":
    import psycopg2
    if not connection_id:
        return psycopg2.connect(
            host=HAND_DB_HOST, port=HAND_DB_PORT, dbname=HAND_DB_NAME,
            user=HAND_DB_USER, password=HAND_DB_PASSWORD,
        )

    if connection_id in _connections_cache:
        return psycopg2.connect(**_connections_cache[connection_id])

    us_conn = get_us_db_connection()
    try:
        with us_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT e.entry_id,
                       e.name                as name,
                       r.data->>'host'       as host,
                       r.data->>'port'       as port,
                       r.data->>'db_name'   as database,
                       r.data->>'username'   as username,
                       e.unversioned_data->'password'->>'cypher_text' as enc_password
                FROM entries e
                JOIN revisions r ON r.rev_id = COALESCE(e.saved_id, e.published_id)
                WHERE e.entry_id = %s::bigint
                  AND e.is_deleted = false
            """, (connection_id,))
            row = cur.fetchone()
            if not row:
                abort(404, f"Connection {connection_id} not found")
    finally:
        us_conn.close()

    from cryptography.fernet import Fernet
    password = ""
    if row['enc_password'] and CONTROL_API_CRYPTO_KEY:
        key = CONTROL_API_CRYPTO_KEY.encode() if isinstance(CONTROL_API_CRYPTO_KEY, str) else CONTROL_API_CRYPTO_KEY
        fernet = Fernet(key)
        password = fernet.decrypt(row['enc_password'].encode()).decode()

    params = {
        'host': row['host'] or 'localhost',
        'port': row['port'] or '5432',
        'dbname': row['database'] or '',
        'user': row['username'] or '',
        'password': password,
    }
    _connections_cache[connection_id] = params
    return psycopg2.connect(**params)


def validate_table_name(name: str) -> tuple[bool, str | None]:
    if not name.startswith(TABLE_PREFIX):
        return False, f"Table name must start with '{TABLE_PREFIX}'"
    if not re.match(r"^[a-z_][a-z0-9_]*$", name):
        return False, "Table name must contain only lowercase letters, digits and underscores"
    return True, None


def validate_field_name(name: str) -> tuple[bool, str | None]:
    if not re.match(r"^[a-z_][a-z0-9_]*$", name):
        return False, "Field name must contain only lowercase letters, digits and underscores"
    return True, None


def format_value(v):
    if isinstance(v, datetime):
        return v.strftime('%d.%m.%Y %H:%M')
    if isinstance(v, date):
        return v.strftime('%d.%m.%Y')
    return v


def parse_date_value(v):
    if not isinstance(v, str) or not v:
        return v
    for fmt in ('%d.%m.%Y %H:%M', '%d.%m.%Y'):
        try:
            dt = datetime.strptime(v, fmt)
            return dt.isoformat() if '%H:%M' in fmt else dt.date().isoformat()
        except ValueError:
            continue
    return v


ns = API.namespace("HandData", path="/hand-data")


@ns.route("/hand-tables")
class HandTablesList(BIResource):
    @schematic_request(ns=ns)
    def get(self) -> dict:
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT table_name,
                           (SELECT count(*) FROM information_schema.columns
                            WHERE table_schema = 'public' AND table_name = t.table_name) as column_count
                    FROM information_schema.tables t
                    WHERE table_schema = 'public'
                      AND table_type = 'BASE TABLE'
                      AND table_name LIKE %s
                    ORDER BY table_name
                """, (TABLE_PREFIX + "%",))
                return {"tables": [dict(r) for r in cur.fetchall()]}
        finally:
            conn.close()

    @schematic_request(ns=ns)
    def post(self) -> tuple[dict, int]:
        data = request.get_json()
        table_name = data.get("tableName", "").strip()
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        fields = data.get("fields", [])
        if not fields:
            return {"error": "At least one field is required"}, 400
        column_defs = [SQL("{} SERIAL PRIMARY KEY").format(Identifier("id"))]
        for f in fields:
            fn = f.get("name", "").strip()
            ft = f.get("type", "text")
            ok, e = validate_field_name(fn)
            if not ok:
                return {"error": f"Field '{fn}': {e}"}, 400
            if ft not in VALID_FIELD_TYPES:
                return {"error": f"Field '{fn}': unknown type '{ft}'"}, 400
            column_defs.append(SQL("{} {}").format(Identifier(fn), SQL(VALID_FIELD_TYPES[ft])))
        column_defs.append(SQL("{} TIMESTAMP DEFAULT NOW()").format(Identifier("created_at")))
        connection_id = data.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (table_name,))
                if cur.fetchone():
                    return {"error": f"Table '{table_name}' already exists"}, 409
                cur.execute(SQL("CREATE TABLE {} ({})").format(Identifier(table_name), SQL(", ").join(column_defs)))
                conn.commit()
                return {"message": f"Table '{table_name}' created", "tableName": table_name}, 201
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>")
class HandTableItem(BIResource):
    @schematic_request(ns=ns)
    def delete(self, table_name: str) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor() as cur:
                cur.execute(SQL("DROP TABLE IF EXISTS {}").format(Identifier(table_name)))
                conn.commit()
                return {"message": f"Table '{table_name}' dropped"}
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>/schema")
class HandTableSchema(BIResource):
    @schematic_request(ns=ns)
    def get(self, table_name: str) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT column_name, data_type, is_nullable, column_default
                    FROM information_schema.columns
                    WHERE table_schema='public' AND table_name=%s
                    ORDER BY ordinal_position
                """, (table_name,))
                cols = cur.fetchall()
                if not cols:
                    return {"error": f"Table '{table_name}' not found"}, 404
                return {"tableName": table_name, "columns": [dict(c) for c in cols]}
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>/fields", methods=["POST"])
class HandTableAddField(BIResource):
    @schematic_request(ns=ns)
    def post(self, table_name: str) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        data = request.get_json()
        fn = data.get("name", "").strip()
        ft = data.get("type", "text")
        ok, e = validate_field_name(fn)
        if not ok:
            return {"error": e}, 400
        if ft not in VALID_FIELD_TYPES:
            return {"error": f"Unknown type '{ft}'"}, 400
        connection_id = data.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor() as cur:
                cur.execute(SQL("ALTER TABLE {} ADD COLUMN {} {}").format(
                    Identifier(table_name), Identifier(fn), SQL(VALID_FIELD_TYPES[ft])))
                conn.commit()
                return {"message": f"Field '{fn}' added"}
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>/fields/<field_name>")
class HandTableDeleteField(BIResource):
    @schematic_request(ns=ns)
    def delete(self, table_name: str, field_name: str) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor() as cur:
                cur.execute(SQL("ALTER TABLE {} DROP COLUMN IF EXISTS {}").format(
                    Identifier(table_name), Identifier(field_name)))
                conn.commit()
                return {"message": f"Field '{field_name}' dropped"}
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>/data")
class HandTableData(BIResource):
    @schematic_request(ns=ns)
    def get(self, table_name: str) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("perPage", 50))
        offset = (page - 1) * per_page
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(SQL("SELECT count(*) as total FROM {}").format(Identifier(table_name)))
                total = cur.fetchone()["total"]
                cur.execute(SQL("SELECT * FROM {} ORDER BY id LIMIT %s OFFSET %s").format(Identifier(table_name)), (per_page, offset))
                rows = []
                for r in cur.fetchall():
                    row = dict(r)
                    for k, v in row.items():
                        row[k] = format_value(v)
                    rows.append(row)
                return {"data": rows, "total": total, "page": page, "perPage": per_page}
        except Exception as e:
            return {"error": str(e)}, 500
        finally:
            conn.close()

    @schematic_request(ns=ns)
    def post(self, table_name: str) -> tuple[dict, int]:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        data = request.get_json()
        data = {k: v for k, v in (data or {}).items() if k not in ("id", "created_at")}
        data = {k: parse_date_value(v) for k, v in data.items()}
        if not data:
            return {"error": "No valid fields provided"}, 400
        cols = [Identifier(k) for k in data]
        vals = [Literal(v) for v in data.values()]
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
                    Identifier(table_name), SQL(", ").join(cols), SQL(", ").join(vals)))
                row = cur.fetchone()
                conn.commit()
                return dict(row), 201
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/hand-tables/<table_name>/data/<int:row_id>")
class HandTableRowItem(BIResource):
    @schematic_request(ns=ns)
    def put(self, table_name: str, row_id: int) -> tuple[dict, int]:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        data = request.get_json()
        data = {k: v for k, v in (data or {}).items() if k not in ("id", "created_at")}
        data = {k: parse_date_value(v) for k, v in data.items()}
        if not data:
            return {"error": "No valid fields to update"}, 400
        sets = [SQL("{} = {}").format(Identifier(k), Literal(v)) for k, v in data.items()]
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(SQL("UPDATE {} SET {} WHERE id = {} RETURNING *").format(
                    Identifier(table_name), SQL(", ").join(sets), Literal(row_id)))
                row = cur.fetchone()
                if not row:
                    return {"error": f"Row {row_id} not found"}, 404
                conn.commit()
                return dict(row)
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()

    @schematic_request(ns=ns)
    def delete(self, table_name: str, row_id: int) -> dict:
        valid, err = validate_table_name(table_name)
        if not valid:
            return {"error": err}, 400
        connection_id = request.args.get("connectionId")
        conn = get_data_db_connection(connection_id)
        try:
            with conn.cursor() as cur:
                cur.execute(SQL("DELETE FROM {} WHERE id = {}").format(Identifier(table_name), Literal(row_id)))
                if cur.rowcount == 0:
                    return {"error": f"Row {row_id} not found"}, 404
                conn.commit()
                return {"message": f"Row {row_id} deleted"}
        except Exception as e:
            conn.rollback()
            return {"error": str(e)}, 500
        finally:
            conn.close()


@ns.route("/connections")
class HandConnectionsList(BIResource):
    @schematic_request(ns=ns)
    def get(self) -> dict:
        conn = get_us_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT e.entry_id::text as entry_id,
                           e.name              as name,
                           r.data->>'host'     as host,
                           r.data->>'port'     as port,
                           r.data->>'db_name' as database
                    FROM entries e
                    JOIN revisions r ON r.rev_id = COALESCE(e.saved_id, e.published_id)
                    WHERE e.type = 'postgres'
                      AND e.is_deleted = false
                    ORDER BY e.name
                """)
                return {"connections": [dict(r) for r in cur.fetchall()]}
        except Exception as e:
            return {"error": str(e)}, 500
        finally:
            conn.close()
