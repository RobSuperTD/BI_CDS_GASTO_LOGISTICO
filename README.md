# Costo Logístico por Cliente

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
aplicaciones de Windows bloquea `streamlit.exe`. Abre `http://localhost:8501/BI/CostoLogistico`. Las credenciales se leen del `.env` en la ruta fija de `app/datos.py`
(`RUTA_ENV`), solo estas variables: `SF_USER`, `SF_ACCOUNT`, `SF_PRIVATE_KEY_PATH` (llave `.p8`), `SF_ROLE`,
`SF_WAREHOUSE`. Ese archivo nunca se sube al repo. Tras un `git pull`, limpia el caché de Streamlit (tecla **C** en la app).

## Estructura
```
app/main.py       la página: encabezado, filtros, KPIs, gráficos y tablas
app/datos.py      datos: consulta a Snowflake (caché de 1 hora), filtros y agregados; sin nada visual
app/ui.py         piezas visuales: formatos, tarjetas, KPIs, tablas con descarga a Excel y gráficos
app/sql/          costo_logistico_por_cliente.sql: reglas validadas; se puede correr tal cual en Snowflake
app/assets/       estilos.css y logo
.streamlit/       tema y ruta /BI/CostoLogistico
Dockerfile, deploy.sh, deploy.conf, requirements.txt   publicación en el servidor de BI
```
Para agregar una tabla basta una llamada a `ui.tabla` con sus columnas como `(título, campo, tipo)`: el tipo define
cómo se pinta en pantalla y el formato con el que baja a Excel.

## Entrega para publicación
El tablero se publica en el servidor de BI (EC2 Linux), detrás de MS_BI, y la publicación se pide por ticket. La app no
maneja login: la sesión y el permiso los resuelve MS_BI.

| Dato | Valor |
|---|---|
| Repositorio | `juanfernandopatino/BI_CDS_GASTO_LOGISTICO`, rama `main` |
| `APP_NAME` | `Dash_Costo_Logistico` |
| `RUTA` | `CostoLogistico` → `https://app.administracionsuper.com:8443/BI/CostoLogistico/` |
| `PUERTO` | `8506` (propuesto; confirmar que está libre) |
| `PERMISO_ID` | por asignar: lo define quien administra los permisos de CONECTA |

**Pasos para quien lo monta**
1. Subir a `/opt/apps/Dash_Costo_Logistico/`: `app/`, `.streamlit/` (trae la ruta `/BI/CostoLogistico`; sin ella la
   imagen no construye), `Dockerfile`, `.dockerignore`, `requirements.txt`, `deploy.sh` y `deploy.conf`.
2. Crear `/opt/config/Dash_Costo_Logistico/.env` con las variables `SF_USER`, `SF_ACCOUNT`, `SF_PRIVATE_KEY_PATH`,
   `SF_ROLE` y `SF_WAREHOUSE` **sin comillas**, y dejar la llave `.p8` en esa misma carpeta. `deploy.sh` monta la
   carpeta en el contenedor (solo lectura, misma ruta), así que
   `SF_PRIVATE_KEY_PATH=/opt/config/Dash_Costo_Logistico/<llave>.p8`.
3. Registrar el permiso en `/opt/config/MS_BI/permisos.json` (`"/BI/CostoLogistico": "<PERMISO_ID>"`) y reiniciar
   MS_BI (`docker restart ms_bi`).
4. Confirmar que el puerto 8506 está libre y desplegar:
   `sed -i 's/\r$//' deploy.sh deploy.conf && chmod +x deploy.sh && ./deploy.sh`. El healthcheck debe dar 200 en
   `/BI/CostoLogistico/_stcore/health`.
5. Agregar en el Nginx del EC2 (`/etc/nginx/conf.d/bi-backend.conf`) el bloque de abajo y recargar
   (`sudo nginx -t && sudo systemctl reload nginx`). El Nginx de Windows no se toca.
6. Agregar el enlace en el hub de CONECTA.

```nginx
location = /BI/CostoLogistico { return 301 /BI/CostoLogistico/; }

location /BI/CostoLogistico/ {
    auth_request /_authcheck;
    error_page 401 = @login;
    error_page 403 /__forbidden.html;

    proxy_pass http://127.0.0.1:8506;
    proxy_http_version 1.1;
    proxy_set_header Upgrade            $http_upgrade;
    proxy_set_header Connection         "upgrade";
    proxy_set_header Host               $host;
    proxy_set_header X-Real-IP          $remote_addr;
    proxy_set_header X-Forwarded-For    $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto  $scheme;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}
```

**Diferencias frente al instructivo genérico**
- Hay que subir también la carpeta `.streamlit/` y el `.dockerignore`: el instructivo no los lista.
- Las credenciales van como `.env` + llave `.p8` en `/opt/config/Dash_Costo_Logistico/`, no como `secrets.toml`.
- Snowflake: usuario de servicio con llave `.p8` (un usuario personal pide el autenticador Duo). Su rol debe poder leer
  `DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL`, `DB_GENERACIONVALOR` y `DB_DESARROLLOMARCASYMERCADOS`.
- Nunca van credenciales, `.env` ni llaves en el repositorio ni en el ticket.

**Lo que no se puede probar antes:** la construcción de la imagen Docker y la conexión a Snowflake desde el servidor
se confirman en el primer despliegue.

El contenedor corre con hora de Colombia (`TZ=America/Bogota` en el `Dockerfile`): de ahí sale "Datos actualizados al".
`requirements.txt` trae las mismas versiones fijas del tablero de OTIF (las que ya corren en el servidor). La prueba en
local de este tablero se hizo con el entorno compartido (Streamlit 1.60, pandas 2.3, Plotly 6.9): antes de publicar,
probar una vez con las versiones del `requirements.txt`.

## Identidad visual (Somos Super)
Colores, tipografía y logo según el manual de identidad Somos Super:
- **Colores:** azul Pantone 286c `#0033A0` (principal) y amarillo `#F9DC0A`; acentos y gráficos con los secundarios
  celeste `#008FD0`, verde `#8CB136`, naranja `#CD7408`, morado `#87007E` y dorado `#DFA600`. Cada componente del
  gasto lleva siempre el mismo color (`COLOR_COMPONENTE` en `app/ui.py`). El rojo se usa solo para lo que pasa el umbral.
- **Tipografía:** títulos en Baloo 2, cuerpo en Dosis y tablas en Century Gothic (respaldo Nunito), cargadas de
  Google Fonts en `app/assets/estilos.css`; los gráficos usan Dosis.
- **Logo:** `app/assets/logo_somos_super_blanco.png` (versión blanca, la indicada sobre fondo azul), sin sombras ni
  brillos que lo alteren.
