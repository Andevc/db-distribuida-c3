"""
conexiones.py — Funciones de conexión a los 3 nodos distribuidos
QuickShip Nacional — Nodo Coordinador M1
"""

import logging
import pyodbc
import psycopg2

from config import M1_CONFIG, M2_CONFIG, M3_CONFIG

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────
# CONEXIONES A LOS NODOS
# ──────────────────────────────────────────────────────────

def conectar_m1():
    """M1 — SQL Server principal (pedidos + clientes)."""
    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={M1_CONFIG['server']};"
        f"DATABASE={M1_CONFIG['database']};"
        f"UID={M1_CONFIG['user']};"
        f"PWD={M1_CONFIG['password']};"
        f"TrustServerCertificate={M1_CONFIG['trust']};"
    )
    return pyodbc.connect(conn_str)


def conectar_m2():
    """M2 — PostgreSQL (eventos_rastreo) — HETEROGÉNEO."""
    return psycopg2.connect(
        host=M2_CONFIG['host'],
        port=M2_CONFIG['port'],
        dbname=M2_CONFIG['dbname'],
        user=M2_CONFIG['user'],
        password=M2_CONFIG['password'],
        connect_timeout=5,
    )


def conectar_m3():
    """M3 — SQL Server réplica (pedidos activos en_transito)."""
    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={M3_CONFIG['server']};"
        f"DATABASE={M3_CONFIG['database']};"
        f"UID={M3_CONFIG['user']};"
        f"PWD={M3_CONFIG['password']};"
        f"TrustServerCertificate={M3_CONFIG['trust']};"
    )
    return pyodbc.connect(conn_str)


# ──────────────────────────────────────────────────────────
# UTILIDADES
# ──────────────────────────────────────────────────────────

def rows_to_dict(cursor, rows):
    """Convierte filas del cursor a lista de diccionarios."""
    cols = [col[0] for col in cursor.description]
    return [dict(zip(cols, row)) for row in rows]


def verificar_nodo(conectar_fn, nombre):
    """Verifica si un nodo está disponible. Retorna 'Conectado' o 'Desconectado'."""
    try:
        conn = conectar_fn()
        conn.close()
        return "Conectado"
    except Exception as e:
        logger.warning(f"[{nombre}] Sin conexión: {e}")
        return "Desconectado"


def verificar_linked_server():
    """Verifica el linked server de PostgreSQL desde SQL Server usando OPENQUERY."""
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM OPENQUERY(POSTGRES_QUICKSHIP, 'SELECT 1 AS test')")
        cur.fetchone()
        cur.close()
        conn.close()
        return "Conectado"
    except Exception as e:
        logger.warning(f"[Linked Server] Sin conexión: {e}")
        return "Desconectado"
