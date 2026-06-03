"""
config.py — Configuración de los 3 nodos y catálogo de fragmentación
QuickShip Nacional — Nodo Coordinador M1
"""

import os

# ──────────────────────────────────────────────────────────
# CONFIGURACIÓN DE LOS 3 NODOS
# ──────────────────────────────────────────────────────────

# M1 — SQL Server principal (pedidos + clientes)
M1_CONFIG = {
    'server':   os.environ.get('SQL_SERVER',   '26.2.175.158'),
    'database': os.environ.get('SQL_DATABASE', 'quickship_central'),
    'user':     os.environ.get('SQL_USER',     'sa'),
    'password': os.environ.get('SQL_PASSWORD', 'And3v2icr15!'),
    'trust':    os.environ.get('TRUST_CERT',   'yes'),
}

# M2 — PostgreSQL (eventos_rastreo) — HETEROGÉNEO
M2_CONFIG = {
    'host':     os.environ.get('PG_HOST',     '26.234.231.227'),
    'port':     int(os.environ.get('PG_PORT', '5432')),
    'dbname':   os.environ.get('PG_DB',       'quickship_rastreo'),
    'user':     os.environ.get('PG_USER',     'postgres'),
    'password': os.environ.get('PG_PASSWORD', '123456'),
}

# M3 — SQL Server réplica (pedidos activos en_transito)
M3_CONFIG = {
    'server':   os.environ.get('SQL_SERVER_M3',   '26.108.137.171'),
    'database': os.environ.get('SQL_DATABASE_M3', 'quickship_replica'),
    'user':     os.environ.get('SQL_USER_M3',     'sa'),
    'password': os.environ.get('SQL_PASSWORD_M3', '123456'),
    'trust':    os.environ.get('TRUST_CERT_M3',   'yes'),
}

# ──────────────────────────────────────────────────────────
# CATÁLOGO DE FRAGMENTACIÓN (en memoria — Coordinador M1)
#
# Fragmentación 1 — HORIZONTAL: pedidos por sede_depto
#   LP, CB, SC → todos en M1 SQL Server, consultados
#   por predicado WHERE sede_depto = '...'
#
# Fragmentación 2 — VERTICAL: tabla por tipo de dato
#   pedidos    → M1 SQL Server  (datos operacionales)
#   eventos    → M2 PostgreSQL  (datos de tracking)
#
# Fragmentación 3 — HÍBRIDA: réplica parcial activos
#   pedidos WHERE estado='en_transito' → M3 SQL Server réplica
# ──────────────────────────────────────────────────────────

CATALOGO = {
    # Fragmentación HORIZONTAL — predicados por sede
    'fragmentos_horizontales': {
        'LP': {'nodo': 'M1', 'motor': 'sqlserver', 'predicado': "sede_depto = 'LP'", 'descripcion': 'La Paz → M1 SQL Server'},
        'CB': {'nodo': 'M1', 'motor': 'sqlserver', 'predicado': "sede_depto = 'CB'", 'descripcion': 'Cochabamba → M1 SQL Server'},
        'SC': {'nodo': 'M1', 'motor': 'sqlserver', 'predicado': "sede_depto = 'SC'", 'descripcion': 'Santa Cruz → M1 SQL Server'},
    },
    # Fragmentación VERTICAL — tabla por nodo
    'fragmentos_verticales': {
        'pedidos':         {'nodo': 'M1', 'motor': 'sqlserver',  'tabla': 'dbo.pedidos'},
        'eventos_rastreo': {'nodo': 'M2', 'motor': 'postgresql', 'tabla': 'eventos_rastreo'},
    },
    # Fragmentación HÍBRIDA — réplica parcial activos
    'fragmento_replica': {
        'nodo':        'M3',
        'motor':       'sqlserver',
        'predicado':   "estado = 'en_transito'",
        'descripcion': 'Réplica pedidos activos → M3 SQL Server',
    },
    # Consultas SQL usadas por cada fragmentación
    'consultas': {

        'horizontal_por_sede': """
            SELECT p.id_pedido, p.codigo_seguimiento, c.nombre, c.ci,
                   p.origen, p.destino, p.estado, p.fecha_registro, p.sede_depto
            FROM dbo.pedidos p WITH (NOLOCK)
            INNER JOIN dbo.clientes c WITH (NOLOCK) ON p.id_cliente = c.id_cliente
            WHERE {predicado}
            ORDER BY p.fecha_registro DESC
        """,



        'horizontal_todos': """
            SELECT p.id_pedido, p.codigo_seguimiento, c.nombre, c.ci,
                   p.origen, p.destino, p.estado, p.fecha_registro, p.sede_depto
            FROM dbo.pedidos p WITH (NOLOCK)
            INNER JOIN dbo.clientes c WITH (NOLOCK) ON p.id_cliente = c.id_cliente
            ORDER BY p.sede_depto, p.fecha_registro DESC
        """,


        'vertical_pedido_m1': """
            SELECT p.id_pedido, p.codigo_seguimiento, c.nombre AS cliente,
                   p.origen, p.destino, p.estado, p.fecha_registro, p.sede_depto
            FROM dbo.pedidos p WITH (NOLOCK)
            INNER JOIN dbo.clientes c WITH (NOLOCK) ON p.id_cliente = c.id_cliente
            WHERE p.codigo_seguimiento = ?
        """,


        'vertical_eventos_m2': """
            SELECT ubicacion, descripcion, fecha_evento, sede
            FROM eventos_rastreo
            WHERE codigo_seguimiento = %s
            ORDER BY fecha_evento DESC
        """,


        'vertical_join_openquery': """
            SELECT
                p.codigo_seguimiento,
                c.nombre AS cliente,
                p.origen,
                p.destino,
                p.estado,
                e.ubicacion,
                e.descripcion,
                e.fecha_evento,
                e.sede
            FROM dbo.pedidos p WITH (NOLOCK)
            INNER JOIN dbo.clientes c WITH (NOLOCK) ON p.id_cliente = c.id_cliente
            INNER JOIN OPENQUERY(
                POSTGRES_QUICKSHIP,
                'SELECT codigo_seguimiento, ubicacion, descripcion, fecha_evento, sede
                 FROM eventos_rastreo'
            ) e ON p.codigo_seguimiento = e.codigo_seguimiento
            ORDER BY p.codigo_seguimiento, e.fecha_evento DESC
        """,


        'replica_origen_m1': """
            SELECT codigo_seguimiento, id_cliente, origen, destino,
                   estado, fecha_registro, sede_depto
            FROM dbo.pedidos WITH (NOLOCK)
            WHERE estado = 'en_transito'
        """,


        'replica_upsert_m3': """
            MERGE dbo.pedidos AS target
            USING (
                SELECT
                    ? AS codigo_seguimiento,
                    ? AS id_cliente,
                    ? AS origen,
                    ? AS destino,
                    ? AS estado,
                    ? AS fecha_registro,
                    ? AS sede_depto
            ) AS source
            ON target.codigo_seguimiento = source.codigo_seguimiento
            WHEN MATCHED THEN
                UPDATE SET
                    id_cliente = source.id_cliente,
                    origen = source.origen,
                    destino = source.destino,
                    estado = source.estado,
                    fecha_registro = source.fecha_registro,
                    sede_depto = source.sede_depto
            WHEN NOT MATCHED THEN
                INSERT (codigo_seguimiento, id_cliente, origen, destino, estado, fecha_registro, sede_depto)
                VALUES (source.codigo_seguimiento, source.id_cliente, source.origen, source.destino, source.estado, source.fecha_registro, source.sede_depto);
        """,
        
        'replica_destino_m3': """
            SELECT codigo_seguimiento, origen, destino, estado,
                   fecha_registro, sede_depto
            FROM dbo.pedidos WITH (NOLOCK)
            ORDER BY fecha_registro DESC
        """,
    },
}
