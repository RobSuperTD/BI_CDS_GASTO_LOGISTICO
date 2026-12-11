# Gasto Logístico de Distribución

Tablero Streamlit (nativo, sin iframes) conectado a Snowflake. Responde cuánto nos cuesta entregarle a cada cliente:
reparte el gasto de cada orden de transporte (flete, descargue, standby, adicionales y otros de la VI11) entre los
clientes que viajaron en ella y lo expresa como porcentaje sobre la venta, para decidir qué clientes conviene atender
directo y cuáles por distribuidor.

Definiciones confirmadas por Logística (7 de diciembre de 2026): la venta es lo facturado menos las notas crédito, al
costo logístico entra todo el gasto del transporte, los viajes sin gasto se registran por otro lado y no se tienen en
cuenta, y la meta es 5 % sobre la venta.

## Contenido
- **Resumen del periodo:** venta, costo logístico, % de costo logístico, clientes sobre el umbral y transportes.
- **Evolución mensual:** costo logístico por mes (barras apiladas por componente) y % de costo logístico contra el umbral.
- **Por unidad comercial:** clientes, clientes sobre el umbral, transportes, venta, componentes del gasto y porcentajes,
  con fila Total General.
- **Clientes:** un renglón por cliente en el periodo filtrado, de mayor a menor % de costo logístico.
- Con **un solo cliente** filtrado: su histórico mes a mes y el detalle de sus transportes. En cualquier otro caso: los
  15 clientes sobre el umbral con mayor costo logístico.

## Filtros
Formulario que se aplica solo con **Aplicar filtros**; vacío = todos. Todos los filtros aplican a todo.
- Año | Mes (del documento de transporte), Unidad Comercial, Cliente, Población.
- **Estado frente al umbral:** Sobre el umbral, Dentro del umbral o Sin gasto. Se decide por cliente con los demás
  filtros ya aplicados.

El costo logístico (todo el gasto) y el umbral (5 %, la meta de Logística) no son filtros: están fijos y la página lo
recuerda en una nota bajo los filtros. El umbral se cambia en `UMBRAL_DEFECTO` (`app/datos.py`).

## Descargas
- **Gráficas:** botón de cámara arriba a la derecha de cada gráfica: descarga JPG (fondo blanco).
- **Tablas:** botón **Descargar Excel** debajo de cada tabla. Trae los valores reales con formato (%, $, fechas) y la
  tabla completa, aunque en pantalla se pinten solo las primeras 500 filas.

## Reglas de negocio
Las reglas de venta, gasto y reparto están en `app/sql/costo_logistico_por_cliente.sql` (documentadas en su encabezado y
validadas contra SAP); `app/datos.py` solo filtra y suma.
- **Periodo:** los últimos seis meses completos, sin el mes en curso, por fecha del documento de transporte. Lo calcula
  la consulta (CTE `PARAMETRO`) y se corre solo cada mes; el tablero usa ese mismo periodo. El mes en curso no se
  muestra porque sus viajes todavía se están liquidando. El gasto no se filtra por fecha: cada transporte trae su liquidación
  aunque se haya hecho meses después.
- **Gasto por transporte:** réplica de la VI11, una vez por gasto y posición. ZT05 flete, ZDES descargue, ZSTB standby,
  ZSAD adicionales; cualquier otro tipo (ruta adicional, cliente adicional, devolución, standby en CEDI, cargue) va a "Otros".
- **Reparto:** proporcional a las pacas equivalentes de cada entrega sobre el total del transporte. Todo se lleva a
  pacas con la cantidad en pacas del documento de entrega (una bolsa pesa su fracción de paca, unas 18 bolsas por
  paca); el 0,7 % de las partidas que no la trae se completa con el maestro de materiales. El total incluye las
  entregas de otras clases de pedido (traslados, exportaciones), para no cargarles a los clientes la parte del camión
  que no es de ellos.
- **Venta:** valor facturado vigente de la entrega (factura nacional menos anulaciones; si se refacturó, la factura
  nueva) menos las notas crédito.
- **Notas crédito:** las nacionales (clase ZAN1). Snowflake no las ata a la entrega ni a la factura, así que se cruzan
  por cliente y mes (mes de la nota contra mes del transporte) y bajan en la misma proporción la venta de todas las
  entregas del cliente en ese mes. Si superan la venta del mes, la venta queda en cero; si el cliente no tiene venta
  ese mes, la nota no se aplica. Las tablas muestran Venta Facturada, Notas Crédito y Venta.
- **Clases de pedido:** ZN01, ZN11, ZN15, ZN04 y ZDGN (las de la selección de la ZSD010).
- **Costo logístico** = flete + descargue + standby + adicionales + otros. **Porcentaje** = costo / venta de los
  viajes que tienen gasto. Un viaje "sin gasto" no tiene documento en la VI11: su costo se registra por otro lado, así
  que ni su venta ni su costo entran al porcentaje, y se cuenta aparte.
- **Sobre el umbral:** el porcentaje del cliente supera el 5 %.

## Validación contra SAP (junio a noviembre de 2026)
Contra los exports de la ZSD010 (por mes) y de la VI11 (liquidaciones hasta el 7 de diciembre de 2026):
- Pedido, cliente, transporte y mes: iguales en las 45.833 entregas comunes.
- Gasto por transporte: igual a la VI11 al peso en 3.856 de 3.898 transportes con gasto.
- Reparto: con la regla anterior (cantidad en unidad de venta) daba igual al cruce manual en 41.285 de 41.293
  entregas. Al pasar a pacas equivalentes el gasto total no cambia y se mueven $27,6 M entre clientes (0,3 %).
- Venta facturada: igual al "Valor Neto" de la ZSD010 en 18.085 de 18.095 entregas sin particularidades. La ZSD010 no
  muestra el valor facturado vigente en entregas con nota crédito, con partición de lote o anuladas y refacturadas.
- Notas crédito: de los $9.150 M de notas ZAN1 de junio a noviembre se restan $8.809 M (96 %). Los $341 M restantes
  son de clientes sin venta en el mes de la nota, o el exceso de la nota sobre la venta del mes. Este cruce no tiene
  contraparte en SAP contra la cual validarlo entrega por entrega.

## Fuentes (Snowflake)
| Fuente | Uso |
|---|---|
| `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC.EEO_DetalleDocumentoTransporte` | entregas de cada transporte |
| `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC.EEO_DocumentoEntrega` | cantidades y pedido de la entrega |
| `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC.EEO_Pedido` / `EEO_PedidoIntercompany` | clase de pedido y cliente |
| `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC.EEO_MAESTRO_ORDEN_TRANSPORTE_LETRA` | gasto por transporte (VI11) |
| `DB_GENERACIONVALOR.PUBLIC.GEV_VENTADIARIALOTE` / `GEV_VentaDiaria` | venta por entrega y notas crédito (ZAN1) |
| `DB_DESARROLLOMARCASYMERCADOS.PUBLIC.DMM_Cliente` | nombre, unidad comercial y población |
| `DB_DESARROLLOMARCASYMERCADOS.PUBLIC.DMM_MarcaProducto` | unidades por paca de cada material (respaldo del reparto) |

Se traen los transportes de los últimos seis meses completos, una fila por transporte y cliente; el caché dura 1 hora.

**Aviso de datos incompletos.** `EEO_Pedido` se recarga por tramos durante el día y a ratos le faltan pedidos. Cuando
pasa, el tablero muestra un aviso amarillo con el mes, las entregas y la venta que faltan: esas entregas no entran a
los cálculos hasta que la tabla vuelve a estar completa.

## Correr en local (PowerShell)
```powershell
cd "<ruta>\BI_CDS_GASTO_LOGÍSTICO"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m streamlit run app\main.py
```
Se arranca con `python -m streamlit` y no con `streamlit` a secas: en los equipos de la organización el Control de
aplicaciones de Windows bloquea `streamlit.exe`. Abre `http://localhost:8501/BI/GastoLogisticoDistribucion`. Las credenciales se leen de `.streamlit/secrets.toml` (sección `[snowflake]`, igual que en el servidor) o, si no existe, del `.env` de la carpeta `Snowflake` que está junto al repo
(`RUTA_ENV` en `app/datos.py`), solo estas variables: `SF_USER`, `SF_ACCOUNT`, `SF_PRIVATE_KEY_PATH` (llave `.p8`), `SF_ROLE`,
`SF_WAREHOUSE`. Ese archivo nunca se sube al repo. Tras un `git pull`, limpia el caché de Streamlit (tecla **C** en la app).

## Estructura
```
app/main.py       la página: encabezado, filtros, KPIs, gráficos y tablas
app/datos.py      datos: consulta a Snowflake (caché de 1 hora), filtros y agregados; sin nada visual
app/ui.py         piezas visuales: formatos, tarjetas, KPIs, tablas con descarga a Excel y gráficos
app/recursos.py   estilos (CSS) y logo en base64, dentro del código: no hay archivos estáticos
app/sql/          costo_logistico_por_cliente.sql: reglas validadas; se puede correr tal cual en Snowflake
                  sp_costo_logistico_distribucion.sql: el procedimiento que se crea en Snowflake (se genera de la consulta)
.streamlit/       tema y ruta /BI/GastoLogisticoDistribucion (solo en local)
Dockerfile, deploy.sh, deploy.conf, requirements.txt   publicación en el servidor de BI
```
Para agregar una tabla basta una llamada a `ui.tabla` con sus columnas como `(título, campo, tipo)`: el tipo define
cómo se pinta en pantalla y el formato con el que baja a Excel.

## Entrega para publicación
El tablero se publica en el servidor de BI, detrás de MS_BI. La app no maneja login: la sesión y el permiso los resuelve
MS_BI. El responsable de BI gestiona el puerto, la ruta, el permiso en CONECTA, la configuración del servidor, el
despliegue y la validación; este repositorio entrega la app.

| Dato | Valor |
|---|---|
| Repositorio | `RobSuperTD/BI_CDS_GASTO_LOGISTICO`. Los cambios van por rama y Pull Request, nunca directo a `main` |
| Nombre del tablero | Gasto Logístico de Distribución |
| Ruta | `/BI/GastoLogisticoDistribucion` → https://app.administracionsuper.com:8443/BI/GastoLogisticoDistribucion/ |
| Servidor | `APP_NAME=BI_CDS_GASTO_LOGISTICO`, puerto `8521`, `MEM_LIMIT=512m` (`deploy.conf`) |
| Área | Logística de Distribución, Cadena de Suministros |
| Quiénes lo ven | la lista de personas va en la solicitud de publicación, no en el repositorio |
| Fuente de datos | Snowflake, solo lectura (tablas en "Fuentes") |
| Memoria | entre 210 y 240 MB con una sesión abierta, medido en local (Windows); cabe en el tope de 512 MB |
| Python | 3.12 en el servidor. Probado en local con Python 3.12.10 y las versiones exactas de `requirements.txt`, contra Snowflake |

**Cómo cumple el estándar**
- `requirements.txt` con versiones fijas, las mismas con las que se probó en local; pandas 2.x.
- Sin credenciales en el repositorio: en el servidor la conexión lee `[snowflake]` de `st.secrets` (conexión de
  servicio `USR_STREAMLIT` / `ROL_STREAMLIT` / `WH_STREAMLIT`, montada desde `/opt/config/BI_CDS_GASTO_LOGISTICO/`).
- Los datos llegan por un procedimiento: `CALL DB_STREAMLIT.TABLEAUDATASOURCE_CADENASUMINISTRO.STR_TDS_SP_CDS_GASTO_LOGISTICO_DISTRIBUCION()`,
  creado con `app/sql/sp_costo_logistico_distribucion.sql`. Si cambian las reglas de `costo_logistico_por_cliente.sql`,
  hay que regenerar ese archivo y volver a crear el procedimiento.
- Solo lectura. No escribe archivos en disco: el Excel de cada tabla se arma en memoria.
- Menú y botón Deploy de Streamlit ocultos. No tiene panel lateral.
- Colores, fuentes y estilos van como CSS dentro del código y el logo va incrustado en base64 (`app/recursos.py`).
  La app no lee ningún archivo de imagen ni de estilos.
  No depende del tema de `.streamlit/config.toml`, que solo sirve en local (ruta y tema).
- La hora de "Datos actualizados al" está fijada en zona Bogotá en el código, aunque el servidor corra en UTC.
- Caché con `ttl` de 1 hora y `max_entries=1`. Trae solo los últimos seis meses completos, una fila por transporte y
  cliente: unas 21.000 filas, 8 MB.

**Publicación**
- `Dockerfile`, `deploy.sh` y `.dockerignore` son las plantillas del servidor de BI; solo cambia `deploy.conf`.
- `starlette` va fijo en `requirements.txt` (`streamlit` no la fija y una versión nueva puede romper la app).
- `ROL_STREAMLIT`, dueño del procedimiento, debe poder leer `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL`,
  `DB_GENERACIONVALOR` y `DB_DESARROLLOMARCASYMERCADOS`.

**Lo que no se puede probar antes:** la construcción de la imagen en Linux y la conexión a Snowflake desde el
servidor se confirman en el primer despliegue.

## Identidad visual (Somos Super)
Colores, tipografía y logo según el manual de identidad Somos Super:
- **Colores:** azul Pantone 286c `#0033A0` (principal) y amarillo `#F9DC0A`; acentos y gráficos con los secundarios
  celeste `#008FD0`, verde `#8CB136`, naranja `#CD7408`, morado `#87007E` y dorado `#DFA600`. Cada componente del
  gasto lleva siempre el mismo color (`COLOR_COMPONENTE` en `app/ui.py`). El rojo se usa solo para lo que pasa el umbral.
- **Tipografía:** títulos en Baloo 2, cuerpo en Dosis y tablas en Century Gothic (respaldo Nunito), cargadas de
  Google Fonts en el CSS de `app/recursos.py`; los gráficos usan Dosis.
- **Logo:** incrustado en base64 en `app/recursos.py` (versión blanca, la indicada sobre fondo azul), sin sombras ni
  brillos que lo alteren.
