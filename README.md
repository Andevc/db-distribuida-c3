# QuickShip Nacional

Sistema distribuido de rastreo de envios construido con Flask, SQL Server y PostgreSQL. La aplicacion central vive en `app.py` y coordina la conexion entre tres maquinas, ademas de mostrar la logica de fragmentacion horizontal, vertical e hibrida.

## Que hace la aplicacion

La app permite:

* consultar pedidos almacenados en SQL Server,
* consultar eventos de rastreo en PostgreSQL,
* combinar datos de ambos motores para mostrar historial completo,
* replicar pedidos activos hacia una segunda instancia de SQL Server,
* exponer una vista web y endpoints JSON para pruebas y demostraciones.

## Arquitectura de las 3 maquinas

La solucion esta pensada para ejecutarse asi:

```text
M1 - Nodo coordinador Flask
  - Ejecuta la interfaz web
  - Conecta con SQL Server principal
  - Consulta PostgreSQL
  - Ejecuta el join distribuido y la replica

M2 - PostgreSQL
  - Guarda eventos_rastreo
  - Representa la parte heterogenea del sistema

M3 - SQL Server replica
  - Guarda una copia parcial de pedidos con estado en_transito
  - Sirve como fragmento hibrido / respaldo operativo
```

## Donde esta cada parte en app.py

El archivo esta organizado por responsabilidades. Los puntos clave son estos:

* Configuracion de conexion a los 3 nodos: [app.py](app.py#L24)
* Catalogo de fragmentacion en memoria: [app.py](app.py#L87)
* Conexion a M1, M2 y M3: [app.py](app.py#L113), [app.py](app.py#L126), [app.py](app.py#L138)
* Fragmentacion horizontal por sede_depto: [app.py](app.py#L172)
* Join heterogeneo entre pedidos y eventos: [app.py](app.py#L250)
* Consulta distribuida usando OPENQUERY: [app.py](app.py#L291)
* Replica parcial hacia M3: [app.py](app.py#L337)
* Rutas web y API: [app.py](app.py#L403), [app.py](app.py#L462), [app.py](app.py#L517)

## Conexion entre las maquinas

La conexion la centraliza Flask desde M1.

### M1 - SQL Server principal

La funcion `conectar_m1()` abre la conexion hacia la base `quickship_central`. Desde aqui se leen y escriben los pedidos y clientes.

### M2 - PostgreSQL

La funcion `conectar_m2()` conecta con `quickship_rastreo`. Aqui viven los eventos de rastreo y se demuestra la heterogeneidad entre motores.

### M3 - SQL Server replica

La funcion `conectar_m3()` abre la conexion hacia `quickship_replica`. Esta base recibe una copia parcial de los pedidos activos.

### Validacion de estado

En la ruta principal `/`, la app llama a `verificar_nodo()` para mostrar si cada maquina esta conectada o no.

## Fragmentaciones implementadas

### 1. Fragmentacion horizontal

Los pedidos se dividen por `sede_depto` en tres fragmentos: LP, CB y SC. El catalogo se define en `CATALOGO['fragmentos_horizontales']` y la consulta que aplica el filtro por sede esta en `obtener_pedidos_por_sede()`.

Esto se usa para mostrar que cada sede actua como un fragmento independiente, aunque todos los datos residan en M1.

### 2. Fragmentacion vertical

Los datos se separan por tipo:

* `pedidos` se consulta desde M1 SQL Server,
* `eventos_rastreo` se consulta desde M2 PostgreSQL.

La funcion `obtener_historial_completo()` hace el ensamblado del resultado en Python, mientras que `obtener_historial_distribuido()` muestra una version con `OPENQUERY` desde SQL Server hacia PostgreSQL.

### 3. Fragmentacion hibrida

La replica parcial se realiza con pedidos cuyo estado es `en_transito`. Esa logica esta en `replicar_activos_a_m3()` y guarda solo el subconjunto operativo en M3.

El endpoint `/replica` dispara el proceso de copia y la funcion `obtener_pedidos_m3()` permite revisar lo que quedo replicado.

## Rutas principales

* `/` muestra el panel principal con estado de nodos, pedidos e historial.
* `/fragmentos` devuelve un resumen JSON del catalogo y de los fragmentos consultados.
* `/api/pedido/<codigo>` devuelve el pedido y sus eventos en formato JSON.
* `/pedidos/create`, `/pedidos/update/<id>` y `/pedidos/delete/<id>` manejan el CRUD sobre pedidos en M1.
* `/replica` ejecuta la replica parcial hacia M3.

## Requisitos

* Python 3.12 o superior.
* SQL Server 2022 para M1 y M3.
* PostgreSQL 15 para M2.
* ODBC Driver 18 for SQL Server.
* psycopg2 y pyodbc instalados en el entorno de Python.

## Instalacion y ejecucion

1. Crear y activar el entorno virtual.
2. Instalar dependencias con `pip install -r requirements.txt`.
3. Ajustar las variables de entorno si las IP, usuarios o claves cambian.
4. Ejecutar la aplicacion con `python app.py`.

## Variables de entorno usadas en app.py

La aplicacion puede tomar estas variables para no dejar credenciales fijas:

* `SQL_SERVER`, `SQL_DATABASE`, `SQL_USER`, `SQL_PASSWORD`, `TRUST_CERT`
* `PG_HOST`, `PG_PORT`, `PG_DB`, `PG_USER`, `PG_PASSWORD`
* `SQL_SERVER_M3`, `SQL_DATABASE_M3`, `SQL_USER_M3`, `SQL_PASSWORD_M3`, `TRUST_CERT_M3`

## Notas tecnicas

* El coordinador ejecuta el join final en Python cuando mezcla datos de motores distintos.
* La replica hacia M3 no copia eventos, solo pedidos activos.
* La estructura del archivo esta pensada para una demostracion academica de fragmentacion distribuida heterogenea.
