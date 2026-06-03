"""
consultas.py — Lógica de fragmentación y réplica distribuida
QuickShip Nacional — Nodo Coordinador M1

Las 3 fragmentaciones implementadas:
  1. HORIZONTAL  — pedidos divididos por sede_depto (LP/CB/SC) en M1
  2. VERTICAL    — pedidos en M1 (SQL Server), eventos en M2 (PostgreSQL)
  3. HÍBRIDA     — réplica parcial de pedidos activos (en_transito) en M3
"""

import logging

from config import CATALOGO
from conexiones import conectar_m1, conectar_m2, conectar_m3, rows_to_dict

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────
# FRAGMENTACIÓN 1 — HORIZONTAL
# Consulta pedidos filtrando por sede_depto.
# Demuestra que cada sede es un fragmento independiente.
# ──────────────────────────────────────────────────────────

def obtener_pedidos_por_sede(sede: str):
    """
    Fragmentación HORIZONTAL.
    Aplica el predicado del catálogo: WHERE sede_depto = 'LP' | 'CB' | 'SC'
    Todos los fragmentos horizontales viven en M1 (SQL Server).
    """
    frag = CATALOGO['fragmentos_horizontales'].get(sede.upper())
    if not frag:
        raise ValueError(f"Sede '{sede}' no existe en el catálogo de fragmentación.")

    logger.info(f"[FRAG HORIZONTAL] {frag['descripcion']} | predicado: {frag['predicado']}")

    conn = conectar_m1()
    cur = conn.cursor()
    consulta = CATALOGO['consultas']['horizontal_por_sede'].format(predicado=frag['predicado'])
    cur.execute(consulta)
    pedidos = rows_to_dict(cur, cur.fetchall())
    cur.close()
    conn.close()
    return pedidos


def obtener_todos_los_pedidos():
    """
    Fragmentación HORIZONTAL — UNION de los 3 fragmentos de M1.
    LP ∪ CB ∪ SC = Pedidos completo (completitud).
    LP ∩ CB = LP ∩ SC = CB ∩ SC = ∅ (disjunción).
    """
    conn = conectar_m1()
    cur = conn.cursor()
    cur.execute(CATALOGO['consultas']['horizontal_todos'])
    pedidos = rows_to_dict(cur, cur.fetchall())
    cur.close()
    conn.close()
    return pedidos


# ──────────────────────────────────────────────────────────
# FRAGMENTACIÓN 2 — VERTICAL (heterogénea)
# pedidos → M1 SQL Server
# eventos → M2 PostgreSQL
# Join entre motores distintos se hace en M1 (coordinador Python)
# ──────────────────────────────────────────────────────────

def obtener_eventos_postgres(codigo_seguimiento: str):
    """
    Fragmentación VERTICAL — fragmento eventos en M2 PostgreSQL.
    Motor distinto a M1: demuestra heterogeneidad.
    """
    frag = CATALOGO['fragmentos_verticales']['eventos_rastreo']
    logger.info(f"[FRAG VERTICAL] eventos → {frag['nodo']} {frag['motor']} | cod: {codigo_seguimiento}")

    conn = conectar_m2()
    cur = conn.cursor()
    cur.execute(CATALOGO['consultas']['vertical_eventos_m2'], (codigo_seguimiento,))
    eventos = rows_to_dict(cur, cur.fetchall())
    cur.close()
    conn.close()
    return eventos


def obtener_eventos_todos_postgres():
    """Lee todos los eventos almacenados en PostgreSQL para la vista de fragmentación vertical."""
    conn = conectar_m2()
    cur = conn.cursor()
    cur.execute("""
        SELECT codigo_seguimiento, ubicacion, descripcion, fecha_evento, sede
        FROM eventos_rastreo
        ORDER BY codigo_seguimiento, fecha_evento DESC
    """)
    eventos = rows_to_dict(cur, cur.fetchall())
    cur.close()
    conn.close()
    return eventos


def obtener_historial_completo(codigo_seguimiento: str):
    """
    Consulta distribuida heterogénea:
      - Subconsulta 1 → M1 SQL Server: datos del pedido
      - Subconsulta 2 → M2 PostgreSQL: eventos de tracking
      - Join final en el coordinador (este proceso Python)
    Demuestra fragmentación VERTICAL entre dos motores distintos.
    """
    pedido = None
    eventos = []
    fuente_pedido  = CATALOGO['fragmentos_verticales']['pedidos']
    fuente_eventos = CATALOGO['fragmentos_verticales']['eventos_rastreo']

    # Sub-consulta 1 → M1 SQL Server
    logger.info(f"[JOIN HETERO] pedido desde {fuente_pedido['nodo']} ({fuente_pedido['motor']})")
    conn_m1 = conectar_m1()
    cur = conn_m1.cursor()
    cur.execute(CATALOGO['consultas']['vertical_pedido_m1'], (codigo_seguimiento,))
    rows = cur.fetchall()
    if rows:
        pedido = rows_to_dict(cur, rows)[0]
    cur.close()
    conn_m1.close()

    # Sub-consulta 2 → M2 PostgreSQL
    logger.info(f"[JOIN HETERO] eventos desde {fuente_eventos['nodo']} ({fuente_eventos['motor']})")
    try:
        eventos = obtener_eventos_postgres(codigo_seguimiento)
    except Exception as e:
        logger.error(f"[M2-PG] Error obteniendo eventos: {e}")

    # Join en el coordinador (M1 Python)
    return pedido, eventos


def obtener_historial_distribuido():
    """
    Historial completo: JOIN entre M1 (pedidos SQL Server) y M2 (eventos PostgreSQL).
    Usa OPENQUERY de SQL Server hacia el Linked Server de PostgreSQL.
    Fragmentación VERTICAL demostrada en una sola consulta.
    """
    historial = []
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute(CATALOGO['consultas']['vertical_join_openquery'])
        historial = rows_to_dict(cur, cur.fetchall())
        cur.close()
        conn.close()
    except Exception as e:
        logger.error(f"[OPENQUERY] Error en join heterogéneo: {e}")
    return historial


# ──────────────────────────────────────────────────────────
# FRAGMENTACIÓN 3 — HÍBRIDA
# Réplica parcial de pedidos activos (en_transito) hacia M3.
# Combina: vertical (solo pedidos, no eventos) +
#          horizontal parcial (solo estado='en_transito')
# ──────────────────────────────────────────────────────────

def replicar_activos_a_m3():
    """
    Fragmentación HÍBRIDA — réplica parcial hacia M3.
    Predicado: estado = 'en_transito'  (fragmento horizontal parcial)
    Tabla:     pedidos sin eventos      (fragmento vertical — solo datos operacionales)
    Propósito: failover y consultas rápidas de pedidos en tránsito desde M3.
    """
    frag = CATALOGO['fragmento_replica']
    logger.info(f"[FRAG HÍBRIDA] Iniciando réplica → {frag['descripcion']}")

    # Leer pedidos activos desde M1
    conn_m1 = conectar_m1()
    cur_m1 = conn_m1.cursor()
    cur_m1.execute(CATALOGO['consultas']['replica_origen_m1'])
    pedidos_activos = cur_m1.fetchall()
    cur_m1.close()
    conn_m1.close()

    logger.info(f"[FRAG HÍBRIDA] {len(pedidos_activos)} pedidos en_transito a replicar → M3")

    # Escribir en M3 (SQL Server réplica)
    conn_m3 = conectar_m3()
    cur_m3 = conn_m3.cursor()
    copiados = 0
    for row in pedidos_activos:
        cur_m3.execute(CATALOGO['consultas']['replica_upsert_m3'], (
            row[0], row[1], row[2], row[3], row[4], row[5], row[6],
        ))
        copiados += 1
    conn_m3.commit()
    cur_m3.close()
    conn_m3.close()

    return copiados


def obtener_pedidos_m3():
    """Lee la réplica parcial almacenada en M3."""
    try:
        conn = conectar_m3()
        cur = conn.cursor()
        cur.execute(CATALOGO['consultas']['replica_destino_m3'])
        pedidos = rows_to_dict(cur, cur.fetchall())
        cur.close()
        conn.close()
        return pedidos
    except Exception as e:
        logger.error(f"[M3] Error leyendo réplica: {e}")
        return []
