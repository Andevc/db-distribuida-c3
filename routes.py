"""
routes.py — Registro de rutas Flask del Coordinador M1
QuickShip Nacional — Nodo Coordinador M1
"""

import logging

from flask import flash, jsonify, redirect, render_template, request, url_for

from config import CATALOGO
from conexiones import conectar_m1, conectar_m2, conectar_m3, verificar_linked_server, verificar_nodo
from consultas import (
    obtener_eventos_todos_postgres,
    obtener_historial_completo,
    obtener_historial_distribuido,
    obtener_pedidos_m3,
    obtener_pedidos_por_sede,
    obtener_todos_los_pedidos,
    replicar_activos_a_m3,
)

logger = logging.getLogger(__name__)


SEDE_EVENTO_MAP = {
    'LA PAZ': 'LP',
    'COCHABAMBA': 'CB',
    'SANTA CRUZ': 'SC',
    'LP': 'LP',
    'CB': 'CB',
    'SC': 'SC',
}


ESTADOS_PEDIDO = ['registrado', 'en_transito', 'pendiente', 'entregado', 'cancelado', 'rechazado', 'retenido']


def _obtener_clientes_disponibles():
    """Retorna clientes existentes para poblar el select del formulario."""
    clientes = []
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id_cliente, nombre, ci
            FROM dbo.clientes WITH (NOLOCK)
            ORDER BY nombre
            """
        )
        for row in cur.fetchall():
            clientes.append({
                'id_cliente': row[0],
                'nombre': row[1],
                'ci': row[2],
            })
        cur.close()
        conn.close()
    except Exception as e:
        logger.warning(f"[M1-CLIENTES] No se pudo cargar clientes: {e}")
    return clientes


def _cliente_existe(id_cliente):
    """Valida si el id_cliente existe en dbo.clientes para cumplir la FK."""
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT 1
            FROM dbo.clientes WITH (NOLOCK)
            WHERE id_cliente = ?
            """,
            (id_cliente,),
        )
        existe = cur.fetchone() is not None
        cur.close()
        conn.close()
        return existe
    except Exception as e:
        logger.warning(f"[M1-CLIENTES] Error validando cliente {id_cliente}: {e}")
        return False


def inicio():
    error = ""

    estado_m1 = verificar_nodo(conectar_m1, "M1-SQLServer")
    estado_m2 = verificar_nodo(conectar_m2, "M2-PostgreSQL")
    estado_m3 = verificar_nodo(conectar_m3, "M3-SQLServer-Replica")
    estado_linked_server = verificar_linked_server()
    clientes_disponibles = _obtener_clientes_disponibles()

    pedidos = []
    try:
        pedidos = obtener_todos_los_pedidos()
    except Exception as e:
        error += f"[M1] {e}  "

    codigos_seguimiento = []
    vistos_codigos = set()
    for pedido in pedidos:
        codigo = pedido.get('codigo_seguimiento')
        if codigo and codigo not in vistos_codigos:
            vistos_codigos.add(codigo)
            codigos_seguimiento.append(codigo)

    historial = []
    try:
        historial = obtener_historial_distribuido()
    except Exception as e:
        error += f"[JOIN M1-M2] {e}  "

    conteo_sede = {'LP': 0, 'CB': 0, 'SC': 0}
    for p in pedidos:
        sede = p.get('sede_depto', '??')
        conteo_sede[sede] = conteo_sede.get(sede, 0) + 1

    fragmentos_resultado = {'horizontales': {}, 'verticales': {}, 'hibrida': {}}

    for sede, frag in CATALOGO['fragmentos_horizontales'].items():
        try:
            filas = obtener_pedidos_por_sede(sede)
            fragmentos_resultado['horizontales'][sede] = {
                'meta': frag, 'total': len(filas), 'filas': filas,
            }
        except Exception as e:
            fragmentos_resultado['horizontales'][sede] = {
                'meta': frag, 'total': 0, 'filas': [], 'error': str(e),
            }

    try:
        pedidos_m1_fragmento = obtener_todos_los_pedidos()
    except Exception as e:
        pedidos_m1_fragmento = []
        fragmentos_resultado['verticales']['pedidos_m1_error'] = str(e)

    try:
        eventos_m2_fragmento = obtener_eventos_todos_postgres()
    except Exception as e:
        eventos_m2_fragmento = []
        fragmentos_resultado['verticales']['eventos_m2_error'] = str(e)

    try:
        join_m1_m2 = obtener_historial_distribuido()
    except Exception as e:
        join_m1_m2 = []
        fragmentos_resultado['verticales']['join_error'] = str(e)

    try:
        replica_m3 = obtener_pedidos_m3()
    except Exception as e:
        replica_m3 = []
        fragmentos_resultado['hibrida']['error'] = str(e)

    fragmentos_resultado['verticales'].update({
        'pedidos_m1': {
            'meta': CATALOGO['fragmentos_verticales']['pedidos'],
            'total': len(pedidos_m1_fragmento),
            'filas': pedidos_m1_fragmento,
        },
        'eventos_m2': {
            'meta': CATALOGO['fragmentos_verticales']['eventos_rastreo'],
            'total': len(eventos_m2_fragmento),
            'filas': eventos_m2_fragmento,
        },
        'join_m1_m2': {'total': len(join_m1_m2), 'filas': join_m1_m2},
    })

    fragmentos_resultado['hibrida'] = {
        'meta': CATALOGO['fragmento_replica'],
        'total': len(replica_m3),
        'filas': replica_m3,
    }

    consultas_fragmentacion = {
        'horizontales': {
            sede: CATALOGO['consultas']['horizontal_por_sede'].format(predicado=frag['predicado'])
            for sede, frag in CATALOGO['fragmentos_horizontales'].items()
        },
        'verticales': {
            'pedidos_m1': CATALOGO['consultas']['vertical_pedido_m1'],
            'eventos_m2': CATALOGO['consultas']['vertical_eventos_m2'],
            'join_m1_m2': CATALOGO['consultas']['vertical_join_openquery'],
        },
        'hibrida': {
            'origen_m1': CATALOGO['consultas']['replica_origen_m1'],
            'upsert_m3': CATALOGO['consultas']['replica_upsert_m3'],
            'destino_m3': CATALOGO['consultas']['replica_destino_m3'],
        },
    }

    return render_template(
        "index.html",
        estado_sqlserver=estado_m1,
        estado_postgres=estado_m2,
        estado_linked_server=estado_linked_server,
        estado_m3=estado_m3,
        pedidos=pedidos,
        clientes_disponibles=clientes_disponibles,
        codigos_seguimiento=codigos_seguimiento,
        historial=historial,
        error=error,
        catalogo=CATALOGO,
        consultas_fragmentacion=consultas_fragmentacion,
        fragmentos_resultado=fragmentos_resultado,
        stats={'total_pedidos': len(pedidos), 'conteo_sede': conteo_sede},
    )


def ver_fragmentos():
    fragmentos_data = {}
    for sede, frag in CATALOGO['fragmentos_horizontales'].items():
        try:
            pedidos = obtener_pedidos_por_sede(sede)
            fragmentos_data[sede] = {
                'descripcion': frag['descripcion'],
                'predicado': frag['predicado'],
                'motor': frag['motor'],
                'nodo': frag['nodo'],
                'total': len(pedidos),
                'pedidos': pedidos[:5],
            }
        except Exception as e:
            fragmentos_data[sede] = {'error': str(e), 'total': 0, 'pedidos': []}

    replica_m3 = obtener_pedidos_m3()

    return jsonify({
        'catalogo': CATALOGO,
        'consultas': {
            'horizontales': {
                sede: CATALOGO['consultas']['horizontal_por_sede'].format(predicado=frag['predicado'])
                for sede, frag in CATALOGO['fragmentos_horizontales'].items()
            },
            'verticales': {
                'pedidos_m1': CATALOGO['consultas']['vertical_pedido_m1'],
                'eventos_m2': CATALOGO['consultas']['vertical_eventos_m2'],
                'join_m1_m2': CATALOGO['consultas']['vertical_join_openquery'],
            },
            'hibrida': {
                'origen_m1': CATALOGO['consultas']['replica_origen_m1'],
                'upsert_m3': CATALOGO['consultas']['replica_upsert_m3'],
                'destino_m3': CATALOGO['consultas']['replica_destino_m3'],
            },
        },
        'fragmentos_horizontales': {
            sede: {
                'descripcion': d.get('descripcion'),
                'predicado': d.get('predicado'),
                'motor': d.get('motor'),
                'total': d.get('total', 0),
            }
            for sede, d in fragmentos_data.items()
        },
        'fragmento_vertical_eventos': {'nodo': 'M2', 'motor': 'postgresql', 'tabla': 'eventos_rastreo'},
        'fragmento_hibrido_replica': {
            'nodo': 'M3',
            'motor': 'sqlserver',
            'predicado': CATALOGO['fragmento_replica']['predicado'],
            'total_m3': len(replica_m3),
        },
    })


def api_pedido(codigo):
    """Join distribuido heterogéneo: pedido (M1) + eventos (M2)."""
    try:
        pedido, eventos = obtener_historial_completo(codigo)
        if not pedido:
            return jsonify({'error': 'Pedido no encontrado'}), 404
        return jsonify({
            'pedido': pedido,
            'eventos': eventos,
            'resolucion': {
                'pedido_desde': 'M1 — SQL Server 2022',
                'eventos_desde': 'M2 — PostgreSQL 15 (heterogéneo)',
                'join_en': 'Coordinador M1 (Python)',
            },
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def api_demo_nodos():
    """Verifica en tiempo real el estado y conteo de registros en los 3 nodos."""
    resultado = {
        'M1': {'motor': 'SQL Server 2022', 'rol': 'Maestro / Coordinador', 'estado': 'desconectado', 'total_pedidos': 0},
        'M2': {'motor': 'PostgreSQL 15', 'rol': 'Esclavo heterogéneo', 'estado': 'desconectado', 'total_eventos': 0},
        'M3': {'motor': 'SQL Server 2022', 'rol': 'Esclavo réplica', 'estado': 'desconectado', 'total_replica': 0},
    }
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM dbo.pedidos WITH (NOLOCK)")
        resultado['M1']['total_pedidos'] = cur.fetchone()[0]
        resultado['M1']['estado'] = 'conectado'
        cur.close()
        conn.close()
    except Exception as e:
        resultado['M1']['error'] = str(e)

    try:
        conn = conectar_m2()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM eventos_rastreo")
        resultado['M2']['total_eventos'] = cur.fetchone()[0]
        resultado['M2']['estado'] = 'conectado'
        cur.close()
        conn.close()
    except Exception as e:
        resultado['M2']['error'] = str(e)

    try:
        conn = conectar_m3()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM dbo.pedidos WITH (NOLOCK)")
        resultado['M3']['total_replica'] = cur.fetchone()[0]
        resultado['M3']['estado'] = 'conectado'
        cur.close()
        conn.close()
    except Exception as e:
        resultado['M3']['error'] = str(e)

    return jsonify(resultado)


def crear_pedido():
    codigo = request.form.get('codigo_seguimiento', '').strip()
    id_cliente_raw = request.form.get('id_cliente', '').strip()
    origen = request.form.get('origen', '').strip()
    destino = request.form.get('destino', '').strip()
    estado = request.form.get('estado', 'registrado').strip().lower()
    sede = request.form.get('sede_depto', '').upper().strip()

    try:
        id_cliente = int(id_cliente_raw)
    except ValueError:
        flash('ID Cliente inválido. Seleccione un cliente de la lista.', 'error')
        return redirect(url_for('inicio'))

    if sede not in CATALOGO['fragmentos_horizontales']:
        flash(f'Sede inválida: "{sede}". Use LP, CB o SC.', 'error')
        return redirect(url_for('inicio'))

    if estado not in ESTADOS_PEDIDO:
        flash(
            f'Estado inválido: "{estado}". Use uno de: {", ".join(ESTADOS_PEDIDO)}.',
            'error',
        )
        return redirect(url_for('inicio'))

    if not _cliente_existe(id_cliente):
        flash(
            f'El cliente {id_cliente} no existe en M1. '
            'Seleccione un cliente válido para crear el pedido.',
            'error',
        )
        return redirect(url_for('inicio'))

    frag = CATALOGO['fragmentos_horizontales'][sede]
    logger.info(f"[INSERT] {codigo} → {frag['descripcion']}")

    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO dbo.pedidos
                (codigo_seguimiento, id_cliente, origen, destino, estado, sede_depto)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (codigo, id_cliente, origen, destino, estado, sede),
        )
        conn.commit()
        cur.close()
        conn.close()
        flash(f'Pedido creado en fragmento {sede} ({frag["descripcion"]}).', 'success')
    except Exception as e:
        flash(f'Error: {e}', 'error')

    return redirect(url_for('inicio'))


def actualizar_pedido(id_pedido):
    origen = request.form.get('origen', '')
    destino = request.form.get('destino', '')
    estado = request.form.get('estado', '')
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE dbo.pedidos SET origen = ?, destino = ?, estado = ?
            WHERE id_pedido = ?
            """,
            (origen, destino, estado, id_pedido),
        )
        conn.commit()
        cur.close()
        conn.close()
        flash('Pedido actualizado en M1.', 'success')
    except Exception as e:
        flash(f'Error: {e}', 'error')
    return redirect(url_for('inicio'))


def eliminar_pedido(id_pedido):
    try:
        conn = conectar_m1()
        cur = conn.cursor()
        cur.execute("DELETE FROM dbo.pedidos WHERE id_pedido = ?", (id_pedido,))
        conn.commit()
        cur.close()
        conn.close()
        flash('Pedido eliminado de M1.', 'success')
    except Exception as e:
        flash(f'Error: {e}', 'error')
    return redirect(url_for('inicio'))


def guardar_replica():
    """Fragmentación HÍBRIDA — réplica parcial M1 → M3 (solo en_transito)."""
    try:
        copiados = replicar_activos_a_m3()
        flash(
            f'Fragmentación híbrida completada: {copiados} pedidos en_transito '
            f'replicados a M3 ({CATALOGO["fragmento_replica"]["descripcion"]}).',
            'success',
        )
    except Exception as e:
        flash(f'Error en réplica híbrida M1→M3: {e}', 'error')
    return redirect(url_for('inicio'))


def crear_evento():
    """INSERT directo en M2 (PostgreSQL) — demuestra escritura en fragmento vertical."""
    codigo = request.form.get('codigo_seguimiento', '').strip()
    ubicacion = request.form.get('ubicacion', '').strip()
    descripcion = request.form.get('descripcion', '').strip()
    sede_raw = request.form.get('sede', '').strip()
    sede = SEDE_EVENTO_MAP.get(sede_raw.upper(), sede_raw.upper())

    if not all([codigo, ubicacion, descripcion, sede]):
        flash('Todos los campos del evento son obligatorios.', 'error')
        return redirect(url_for('inicio'))

    if sede not in CATALOGO['fragmentos_horizontales']:
        flash(f'Sede inválida para evento: "{sede_raw}". Use LP, CB o SC.', 'error')
        return redirect(url_for('inicio'))

    try:
        conn = conectar_m2()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO eventos_rastreo
                (codigo_seguimiento, ubicacion, descripcion, sede)
            VALUES (%s, %s, %s, %s)
            """,
            (codigo, ubicacion, descripcion, sede),
        )
        conn.commit()
        cur.close()
        conn.close()
        flash(
            f'Evento insertado en M2 — PostgreSQL (fragmento vertical). '
            f'Código: {codigo} · Sede: {sede}. '
            f'Ahora visible en el historial distribuido (JOIN M1+M2).',
            'success',
        )
        logger.info(f"[DEMO M2] Evento creado: {codigo} / {sede}")
    except Exception as e:
        flash(f'Error insertando evento en M2 (PostgreSQL): {e}', 'error')
        logger.error(f"[DEMO M2] Error: {e}")

    return redirect(url_for('inicio'))


def register_routes(app):
    """Registra todas las rutas HTTP de la aplicacion."""
    app.add_url_rule('/', view_func=inicio)
    app.add_url_rule('/fragmentos', view_func=ver_fragmentos)
    app.add_url_rule('/api/pedido/<codigo>', view_func=api_pedido)
    app.add_url_rule('/api/demo/nodos', view_func=api_demo_nodos)

    app.add_url_rule('/pedidos/create', view_func=crear_pedido, methods=['POST'])
    app.add_url_rule('/pedidos/update/<int:id_pedido>', view_func=actualizar_pedido, methods=['POST'])
    app.add_url_rule('/pedidos/delete/<int:id_pedido>', view_func=eliminar_pedido, methods=['POST'])

    app.add_url_rule('/replica', view_func=guardar_replica, methods=['POST'])
    app.add_url_rule('/eventos/create', view_func=crear_evento, methods=['POST'])