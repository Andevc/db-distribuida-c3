# QuickShip — Demo de Base de Datos Distribuida (M1/M2/M3)

Este repositorio contiene una demo educativa que muestra tres tipos de fragmentación de datos
en una arquitectura distribuida sencilla:

- M1 — SQL Server  (Maestro / Coordinador): tablas `dbo.pedidos`, `dbo.clientes`.
- M2 — PostgreSQL (Esclavo heterogéneo): tabla `eventos_rastreo` (tracking/eventos).
- M3 — SQL Server  (Esclavo réplica): réplica parcial de `pedidos` con estado `en_transito`.

El objetivo es demostrar:
- Fragmentación horizontal (pedidos por `sede_depto` — LP/CB/SC).
- Fragmentación vertical (pedidos en M1, eventos en M2; join heterogéneo coordinado desde M1).
- Fragmentación híbrida / réplica parcial (copiar a M3 solo pedidos con `estado = 'en_transito'`).

Contenido principal:
- `app.py` — fábrica de la app Flask.
- `routes.py` — controladores HTTP (migrados desde la versión monolítica).
- `config.py` — configuración de conexión y catálogo de fragmentación.
- `conexiones.py` — funciones para conectar a M1, M2 y M3.
- `consultas.py` — lógica de fragmentación y réplica (lectura/merge).
- `templates/index.html` — interfaz web demo (formularios y tablas).
- `static/` — JS/CSS estáticos.

Requisitos
----------
- Python 3.10+ (probado con 3.11)
- Dependencias (instalar con `pip install -r requirements.txt`)

Configuración de entornos y variables
------------------------------------
Las conexiones se configuran por variables de entorno en `config.py`.
Valores por defecto están definidos para facilitar pruebas locales, pero en producción
debe usar variables de entorno apropiadas.

Variables importantes (ejemplos):

```
SQL_SERVER=26.2.175.158
SQL_DATABASE=quickship_central
SQL_USER=sa
SQL_PASSWORD=your_sa_password

PG_HOST=26.234.231.227
PG_PORT=5432
PG_DB=quickship_rastreo
PG_USER=postgres
PG_PASSWORD=your_pg_password

SQL_SERVER_M3=26.108.137.171
SQL_DATABASE_M3=quickship_replica
SQL_USER_M3=sa
SQL_PASSWORD_M3=your_sa_password_m3
```

Linked Server (PostgreSQL ↔ SQL Server)
---------------------------------------
La demo usa un linked server en SQL Server llamado `POSTGRES_QUICKSHIP` que apunta a
un System DSN ODBC hacia la base PostgreSQL. Recomendaciones principales:

- Crear un System DSN de 64-bit (si SQL Server es 64-bit) usando el driver `psqlODBC`.
- Usar el proveedor `MSDASQL` y marcar `AllowInProcess` si es necesario.
- El servicio de SQL Server necesita permiso para usar el DSN (System DSN), no un User DSN.

Ejemplo básico (ejecutar en SQL Server):

```
EXEC sp_addlinkedserver
  @server = N'POSTGRES_QUICKSHIP',
  @srvproduct=N'PostgreSQL',
  @provider=N'MSDASQL',
  @datasrc=N'POSTGRES_QUICKSHIP'; -- nombre del System DSN

EXEC sp_addlinkedsrvlogin
  @rmtsrvname = N'POSTGRES_QUICKSHIP',
  @useself = N'False',
  @rmtuser = N'postgres',
  @rmtpassword = N'123456';
```

En PostgreSQL (postgresql.conf / pg_hba.conf): asegúrese de permitir la IP del SQL Server
y habilitar `listen_addresses = '*'` si procede. Añada una línea en `pg_hba.conf` como:

```
host    quickship_rastreo    postgres    26.2.175.158/32    md5
```

Funcionalidad de la aplicación
-------------------------------
Interfaz principal: `templates/index.html`.

- Crear Pedido (`/pedidos/create`, formulario lateral):
  - `codigo_seguimiento` (texto),
  - `id_cliente` (select poblado desde `dbo.clientes` para evitar violaciones FK),
  - `origen`, `destino`,
  - `estado` (select restringido a valores permitidos),
  - `sede_depto` (select con LP/CB/SC).
  - Validaciones en servidor en `routes.py` (`_cliente_existe`, `ESTADOS_PEDIDO`).

- Insertar Evento (`/eventos/create`): escribe directamente en M2 (PostgreSQL).
  - `codigo_seguimiento` ahora es un select poblado desde pedidos existentes para evitar typos.
  - `sede` es normalizada vía `SEDE_EVENTO_MAP` (acepta nombres largos o códigos).

- Guardar Réplica (`/replica`, POST): invoca `replicar_activos_a_m3()` en `consultas.py`.
  - Replica hacia M3 solo los pedidos cuyo `estado = 'en_transito'`.
  - El SQL usado es un `MERGE` para hacer upsert en M3 (`replica_upsert_m3`).

- Consulta distribuida (JOIN heterogéneo): la página muestra un historial combinado
  usando `OPENQUERY` desde M1 hacia el Linked Server `POSTGRES_QUICKSHIP`.

Dónde cambiar el destino de la réplica
-------------------------------------
Para apuntar la réplica a otro SQL Server M3, cambie las variables en `config.py` o
exporte las variables de entorno `SQL_SERVER_M3`, `SQL_DATABASE_M3`, `SQL_USER_M3`, `SQL_PASSWORD_M3`.

Ejecutar la aplicación localmente
---------------------------------
1. Crear y activar un entorno virtual (recomendado):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Exportar variables de entorno (Windows PowerShell ejemplo):

```powershell
$env:SQL_SERVER='26.2.175.158'
$env:SQL_USER='sa'
$env:SQL_PASSWORD='...'
$env:PG_HOST='26.234.231.227'
$env:PG_PASSWORD='...'
$env:SQL_SERVER_M3='26.108.137.171'
```

3. Iniciar la app (modo desarrollo):

```powershell
python app.py
```

La app escucha por defecto en `http://127.0.0.1:5000`.

Notas de diseño y consideraciones
---------------------------------
- Los joins heterogéneos con OPENQUERY requieren que el linked server funcione correctamente;
  si obtienes errores 7303/7399 revisa:
  - que el System DSN existe y es 64-bit si SQL Server es 64-bit,
  - el proveedor usado (`MSDASQL`) y la opción `AllowInProcess`,
  - permisos del servicio de SQL Server para leer el DSN,
  - conectividad de red y `pg_hba.conf` en PostgreSQL.

- Input controlado: los formularios usan `select` para `id_cliente`, `estado` y
  `codigo_seguimiento` para evitar violaciones de FK y entradas inválidas.

- Logging: `conexiones.py` y `consultas.py` usan `logging` para errores y avisos.

Archivos relevantes
------------------
- `config.py` — catálogo de fragmentación y plantillas SQL.
- `conexiones.py` — `conectar_m1()`, `conectar_m2()`, `conectar_m3()`, `verificar_linked_server()`.
- `consultas.py` — `obtener_*` y `replicar_activos_a_m3()`.
- `routes.py` — handlers HTTP y validaciones.

Siguientes pasos sugeridos
-------------------------
- Probar la creación del linked server desde el mismo servidor donde corre SQL Server.
- Ejecutar la app y verificar que los selects de clientes y códigos se cargan correctamente.
- (Opcional) Añadir pruebas unitarias para `consultas.py` y mocks para las conexiones.

Contacto
-------
Si necesitas que adapte el README con ejemplos concretos de la configuración de tu
entorno (IP, credenciales, o scripts de creación de DSN), dime qué sección quieres
que detalle y lo añado.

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
