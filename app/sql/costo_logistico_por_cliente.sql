/* Costo logístico por cliente.
   Una fila por mes, unidad comercial y cliente.

   Requisito (reunión del 25 de noviembre de 2026): saber cuánto cuesta entregarle a cada
   cliente, repartiendo el gasto de cada orden de transporte entre los clientes que
   viajaron en ella, y expresarlo como porcentaje sobre la venta.

   Periodo: los últimos seis meses completos, sin el mes en curso, por fecha del documento
   de transporte ("Fe Doc Trans"). Se calcula solo, en el CTE PARAMETRO.
   El gasto NO se filtra por fecha: cada transporte trae su liquidación aunque se haya
   hecho meses después. Los viajes sin gasto se cuentan aparte y no entran al porcentaje.

   Definiciones confirmadas por Logística (7 de diciembre de 2026): la venta es lo
   facturado menos las notas crédito; al costo logístico entra todo el gasto del
   transporte; los viajes sin gasto se registran por otro lado y se ignoran; la meta es 5 %.

   Reglas:
     - Gasto por transporte: EEO_MAESTRO_ORDEN_TRANSPORTE_LETRA, una vez por gasto y posición.
         ZT05 flete | ZDES descargue | ZSTB standby | ZSAD adicionales | cualquier otro tipo -> otros
     - Reparto: proporcional a las pacas equivalentes de cada entrega sobre el total del
       transporte. Todo se lleva a pacas (una bolsa o una unidad suelta pesan su fracción
       de paca); pacas y bolsas en unidad de venta se muestran además por separado.
       El total del transporte incluye entregas de otras clases de pedido, para no
       cargarles a los clientes la parte del camión que no es de ellos.
     - Venta: valor facturado vigente de la entrega.
         1. Lo que GEV_VENTADIARIALOTE amarra a la entrega: factura nacional (ZFN1) menos
            sus anulaciones (ZFNC). Si la entrega se anuló y se volvió a facturar, queda
            la factura nueva; si se anuló y no se refacturó, queda en cero.
         2. Si alguna de esas facturas está ahí, en todo o en parte, sin número de entrega
            (pasa sobre todo en el mes más reciente), o la entrega no tiene venta por lote:
            precio de cada material en la factura (GEV_VentaDiaria) por la cantidad
            entregada. Se toma la factura más reciente del pedido que traiga el material.
     - Notas crédito nacionales (ZAN1 de GEV_VentaDiaria): se restan de la venta. Como
       Snowflake no las ata a la entrega ni a la factura, se cruzan por cliente y mes (mes de
       la nota contra mes del transporte) y bajan en la misma proporción la venta de todas
       las entregas del cliente en ese mes. Si superan la venta del mes, la venta queda en
       cero; si el cliente no tiene venta ese mes, la nota no se aplica. Las notas débito
       (ZFND) no se suman.
     - Cada entrega se cuenta una vez, con el pedido de su documento de entrega. El
       documento de transporte trae algunas entregas repetidas con un pedido ajeno, y una
       fila por cada factura del pedido: su columna de factura no identifica la factura
       de la entrega.
     - Clases de pedido: las mismas de la selección de la ZSD010.
     - Costo logístico = flete + descargue + standby + adicionales + otros.
       Porcentaje de costo logístico = costo logístico / venta (ya sin notas crédito) de
       los viajes que tienen gasto.
     - Un viaje "sin gasto" no tiene documento de gastos en la VI11: su costo se registra
       por otro lado, así que ni su venta ni su costo entran al porcentaje.

   Validado con junio a noviembre de 2026 contra los exports de SAP (ZSD010 por mes y
   VI11 con liquidaciones hasta el 7 de diciembre de 2026):
     - Pedido, cliente, transporte y mes: iguales en las 45.833 entregas comunes. Cantidad
       igual en 45.818; las otras 15 se entregaron pero no se facturaron (la ZSD010
       muestra cantidad facturada cero).
     - Gasto por transporte: igual a la VI11 al peso en 3.856 de 3.898 transportes con
       gasto. Los 2.482 transportes sin gasto tampoco lo tienen en la VI11.
     - Reparto del gasto: con la regla anterior (cantidad en unidad de venta) daba igual
       al cruce manual (cantidad de la ZSD010 por gasto de la VI11) en 41.285 de 41.293
       entregas. El 7 de diciembre de 2026 se pasó a pacas equivalentes: el gasto total
       no cambia, ningún transporte queda sin repartir y se mueven $27,6 M entre clientes
       (0,3 % del costo), sobre todo de clientes que llevan bolsas hacia los que llevan pacas.
     - Venta: igual al "Valor Neto" de la ZSD010 en 18.085 de 18.095 entregas sin
       particularidades. En el resto la ZSD010 no muestra el valor facturado vigente:
         · entregas con nota crédito: muestra la nota (documento 20...) en vez de la factura;
         · posiciones con partición de lote o material repetido en el pedido: muestra el
           valor en cero o repetido;
         · entregas anuladas y vueltas a facturar: muestra la factura anulada.
     - Notas crédito: de los $9.150 M de notas ZAN1 del periodo se restan $8.809 M (96 %);
       el resto es de clientes sin venta en el mes de la nota o excede la venta del mes.
       Este cruce no tiene contraparte en SAP para validarlo entrega por entrega.
   Noviembre de 2026: gasto todavía incompleto (liquidaciones en curso). */
WITH PARAMETRO AS (
    -- Los últimos seis meses completos, sin el mes en curso (fecha de Colombia). El 7 de
    -- diciembre de 2026 da del 1 de junio al 30 de noviembre de 2026; en enero se corre un mes.
    -- Para un periodo fijo: SELECT TO_DATE('2026-06-01') AS FECHA_DESDE, TO_DATE('2026-06-30') AS FECHA_HASTA
    SELECT DATEADD(MONTH, -6, MES_ACTUAL) AS FECHA_DESDE, DATEADD(DAY, -1, MES_ACTUAL) AS FECHA_HASTA
    FROM (SELECT DATE_TRUNC('MONTH', CONVERT_TIMEZONE('America/Bogota', CURRENT_TIMESTAMP())::DATE) AS MES_ACTUAL)
),
-- Filas del documento de transporte del periodo. Una entrega puede venir repetida con un
-- pedido que no es el suyo: se depura más abajo, en ENTREGA_TRANSPORTE.
TRANSPORTE_PERIODO AS (
    SELECT T."DDT_IdTransporte" AS ID_TRANSPORTE, T."DDT_IdEntrega" AS ID_ENTREGA, T."DDT_IdPedido" AS ID_PEDIDO,
           TO_DATE(T."DDT_FechaCreacion") AS FECHA_TRANSPORTE, NULLIF(T."DDT_IdFactura", '') AS ID_FACTURA,
           T."DDT_FechaInsercion" AS FECHA_INSERCION
    FROM DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC."EEO_DetalleDocumentoTransporte" T, PARAMETRO
    WHERE TO_DATE(T."DDT_FechaCreacion") BETWEEN FECHA_DESDE AND FECHA_HASTA
      AND NULLIF(T."DDT_IdEntrega", '') IS NOT NULL
),
-- Partidas de entrega. La tabla trae filas repetidas por recarga: se deja la última.
PARTIDA_ENTREGA AS (
    SELECT E."MDE_IdEntrega" AS ID_ENTREGA, E."MDE_CantidadEntregaUmp" AS CANTIDAD, E."MDE_UnidadMedidaVenta" AS UNIDAD,
           NULLIF(E."MDE_DocumentoModeloPedidoOC", '') AS ID_PEDIDO,
           LTRIM(E."MDE_IdMaterial", '0') AS ID_MATERIAL, E."MDE_CantidadEntregaUmb" AS CANTIDAD_BASE,
           COALESCE(E."MDE_CantidadEntregaPaca", 0) AS CANTIDAD_PACA
    FROM DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC."EEO_DocumentoEntrega" E
    WHERE E."MDE_IdEntrega" IN (SELECT ID_ENTREGA FROM TRANSPORTE_PERIODO)
    QUALIFY ROW_NUMBER() OVER (PARTITION BY E."MDE_IdEntrega", E."MDE_Posicion" ORDER BY E."MDE_FechaInsercion" DESC) = 1
),
-- Unidades de medida base que trae una paca de cada material (maestro de materiales).
MATERIAL_PACA AS (
    SELECT LTRIM(M."MAP_IdMaterial", '0') AS ID_MATERIAL, MAX(M."MAP_TransformarUMBaPAC") AS UNIDADES_POR_PACA
    FROM DB_DESARROLLOMARCASYMERCADOS.PUBLIC."DMM_MarcaProducto" M
    GROUP BY 1
),
-- Cantidad entregada y pedido de cada entrega. PACAS_EQUIVALENTES lleva todo a pacas y es
-- la base del reparto: una bolsa o una unidad suelta pesan su fracción de paca, no una paca.
-- Sale de la cantidad en pacas del documento de entrega; el 0,7 % de las partidas no la
-- trae y se completa así: si se vendió en pacas, la cantidad; si no, la cantidad en unidad
-- base entre las unidades por paca del maestro (cero si el material no está en el maestro).
CANTIDAD_ENTREGA AS (
    SELECT P.ID_ENTREGA,
           MAX(P.ID_PEDIDO)                                    AS ID_PEDIDO,
           SUM(P.CANTIDAD)                                     AS CANTIDAD,
           SUM(IFF(P.UNIDAD = 'PAC', P.CANTIDAD, 0))           AS PACAS,
           SUM(IFF(P.UNIDAD = 'BOL', P.CANTIDAD, 0))           AS BOLSAS,
           SUM(IFF(P.UNIDAD NOT IN ('PAC', 'BOL'), P.CANTIDAD, 0)) AS OTRAS_UNIDADES,
           SUM(CASE WHEN P.CANTIDAD_PACA <> 0 THEN P.CANTIDAD_PACA
                    WHEN P.UNIDAD = 'PAC' THEN P.CANTIDAD
                    ELSE COALESCE(DIV0(P.CANTIDAD_BASE, M.UNIDADES_POR_PACA), 0)
               END)                                            AS PACAS_EQUIVALENTES
    FROM PARTIDA_ENTREGA P
    LEFT JOIN MATERIAL_PACA M ON M.ID_MATERIAL = P.ID_MATERIAL
    GROUP BY 1
),
-- Entregas que viajaron en cada transporte del periodo, una fila por entrega, con el pedido
-- que dice el documento de entrega.
ENTREGA_TRANSPORTE AS (
    SELECT T.ID_TRANSPORTE, T.ID_ENTREGA, COALESCE(C.ID_PEDIDO, T.ID_PEDIDO) AS ID_PEDIDO, T.FECHA_TRANSPORTE
    FROM TRANSPORTE_PERIODO T
    LEFT JOIN CANTIDAD_ENTREGA C ON C.ID_ENTREGA = T.ID_ENTREGA
    QUALIFY ROW_NUMBER() OVER (PARTITION BY T.ID_ENTREGA ORDER BY IFF(T.ID_PEDIDO = C.ID_PEDIDO, 0, 1), T.FECHA_INSERCION DESC) = 1
),
-- Facturas candidatas de cada entrega. El documento de transporte NO dice cuál es la
-- factura de la entrega: trae una fila por cada factura del pedido (las de sus otras
-- entregas y las anuladas incluidas). Solo sirven para el respaldo de más abajo.
FACTURA_CANDIDATA AS (
    SELECT DISTINCT T.ID_ENTREGA, T.ID_FACTURA
    FROM TRANSPORTE_PERIODO T
    LEFT JOIN CANTIDAD_ENTREGA C ON C.ID_ENTREGA = T.ID_ENTREGA
    WHERE T.ID_FACTURA IS NOT NULL
      AND (C.ID_PEDIDO IS NULL OR T.ID_PEDIDO = C.ID_PEDIDO)
),
-- Venta por lote que sí viene amarrada a la entrega: factura nacional (ZFN1) y sus
-- anulaciones (ZFNC). Es la fuente principal de la venta.
LOTE_ENTREGA AS (
    SELECT V.IDENTREGA AS ID_ENTREGA, V.IDFACTURA AS ID_FACTURA, V.IDCLASEFACTURA AS CLASE,
           SUM(V.VENTAMONEDALOCAL) AS VENTA
    FROM DB_GENERACIONVALOR.PUBLIC.GEV_VENTADIARIALOTE V
    WHERE V.IDCLASEFACTURA IN ('ZFN1', 'ZFNC')
      AND V.IDENTREGA IN (SELECT ID_ENTREGA FROM ENTREGA_TRANSPORTE)
    GROUP BY 1, 2, 3
),
-- Facturas que la venta por lote trae, en todo o en parte, sin número de entrega. Pasa
-- sobre todo en el mes más reciente. En ellas la venta por lote de la entrega queda corta.
FACTURA_INCOMPLETA AS (
    SELECT DISTINCT V.IDFACTURA AS ID_FACTURA
    FROM DB_GENERACIONVALOR.PUBLIC.GEV_VENTADIARIALOTE V
    WHERE V.IDCLASEFACTURA = 'ZFN1'
      AND NULLIF(V.IDENTREGA, '') IS NULL
      AND (V.IDFACTURA IN (SELECT ID_FACTURA FROM FACTURA_CANDIDATA)
           OR V.IDFACTURA IN (SELECT ID_FACTURA FROM LOTE_ENTREGA))
),
VENTA_ENTREGA AS (
    SELECT L.ID_ENTREGA,
           SUM(IFF(L.CLASE = 'ZFN1', L.VENTA, 0)) AS VENTA,
           SUM(IFF(L.CLASE = 'ZFNC', L.VENTA, 0)) AS ANULACION,
           COUNT_IF(L.CLASE = 'ZFN1') AS FACTURAS,
           COUNT_IF(L.CLASE = 'ZFN1' AND FI.ID_FACTURA IS NOT NULL) AS FACTURAS_INCOMPLETAS,
           MAX(IFF(L.CLASE = 'ZFN1', L.ID_FACTURA, NULL)) AS ULTIMA_FACTURA
    FROM LOTE_ENTREGA L
    LEFT JOIN FACTURA_INCOMPLETA FI ON FI.ID_FACTURA = L.ID_FACTURA
    GROUP BY 1
),
-- Entregas con una factura candidata incompleta y posterior a la última que tienen
-- amarrada: es donde puede estar la refacturación de una entrega anulada.
FACTURA_SUELTA AS (
    SELECT DISTINCT C.ID_ENTREGA
    FROM FACTURA_CANDIDATA C
    JOIN FACTURA_INCOMPLETA FI ON FI.ID_FACTURA = C.ID_FACTURA
    LEFT JOIN VENTA_ENTREGA V ON V.ID_ENTREGA = C.ID_ENTREGA
    WHERE V.ULTIMA_FACTURA IS NULL OR C.ID_FACTURA > V.ULTIMA_FACTURA
),
-- Respaldo cuando la venta por lote de la entrega está incompleta: precio de cada material
-- en la factura (venta diaria) por la cantidad entregada, en unidad de medida base. Entre
-- las candidatas que traen el material se prefiere una incompleta y, de ellas, la más reciente.
FACTURA_MATERIAL AS (
    SELECT D."VEN_IdFactura" AS ID_FACTURA, LTRIM(D."VEN_IdMaterial", '0') AS ID_MATERIAL,
           SUM(D."VEN_VentaMonedaLocal") AS VENTA, SUM(D."VEN_VentaUnidadMedidaBase") AS CANTIDAD_BASE
    FROM DB_GENERACIONVALOR.PUBLIC."GEV_VentaDiaria" D
    WHERE D."VEN_IdFactura" IN (SELECT ID_FACTURA FROM FACTURA_CANDIDATA)
    GROUP BY 1, 2
),
ENTREGA_MATERIAL AS (
    SELECT ID_ENTREGA, ID_MATERIAL, SUM(CANTIDAD_BASE) AS CANTIDAD_BASE
    FROM PARTIDA_ENTREGA
    GROUP BY 1, 2
),
RESPALDO_MATERIAL AS (
    SELECT EM.ID_ENTREGA, EM.ID_MATERIAL,
           FM.VENTA * LEAST(DIV0(EM.CANTIDAD_BASE, FM.CANTIDAD_BASE), 1) AS VENTA
    FROM ENTREGA_MATERIAL EM
    JOIN FACTURA_CANDIDATA C ON C.ID_ENTREGA = EM.ID_ENTREGA
    JOIN FACTURA_MATERIAL FM ON FM.ID_FACTURA = C.ID_FACTURA AND FM.ID_MATERIAL = EM.ID_MATERIAL
    LEFT JOIN FACTURA_INCOMPLETA FI ON FI.ID_FACTURA = C.ID_FACTURA
    QUALIFY ROW_NUMBER() OVER (PARTITION BY EM.ID_ENTREGA, EM.ID_MATERIAL
                               ORDER BY IFF(FI.ID_FACTURA IS NULL, 1, 0), C.ID_FACTURA DESC) = 1
),
VENTA_RESPALDO AS (
    SELECT ID_ENTREGA, SUM(VENTA) AS VENTA
    FROM RESPALDO_MATERIAL
    GROUP BY 1
),
-- Cabecera del pedido: clase, cliente y canal.
PEDIDO AS (
    SELECT P."PED_IdPedido" AS ID_PEDIDO, MIN(P."PED_ClaseDocumentoPedido") AS CLASE_PEDIDO, MIN(P."PED_IdResponsablePago") AS ID_CLIENTE,
           MIN(P."PED_IdDestinatarioMercancia") AS ID_DESTINATARIO, MIN(P."PED_IdCanalDistribucion") AS ID_CANAL
    FROM DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC."EEO_Pedido" P
    WHERE P."PED_IdPedido" IN (SELECT ID_PEDIDO FROM ENTREGA_TRANSPORTE)
    GROUP BY 1
    UNION ALL
    SELECT P."PEI_IdPedido", MIN(P."PEI_ClaseDocumentoPedido"), MIN(P."PEI_IdResponsablePago"),
           MIN(P."PEI_IdDestinatarioMercancia"), MIN(P."PEI_IdCanalDistribucion")
    FROM DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC."EEO_PedidoIntercompany" P
    WHERE P."PEI_IdPedido" IN (SELECT ID_PEDIDO FROM ENTREGA_TRANSPORTE)
    GROUP BY 1
),
PEDIDO_UNICO AS (
    SELECT * FROM PEDIDO
    QUALIFY ROW_NUMBER() OVER (PARTITION BY ID_PEDIDO ORDER BY CLASE_PEDIDO) = 1
),
-- Gasto liquidado de cada transporte, una vez por gasto y posición.
POSICION_GASTO AS (
    SELECT L.LET_ID_ORDEN_TRANSPORTE AS ID_TRANSPORTE, L.LET_ID_TIPO_POSICION AS TIPO_POSICION,
           L.LET_VALOR_GASTO_TRANSPORTE_TOTAL AS VALOR, L.LET_FECHA_CREACION_GASTO_CABECERA AS FECHA_LIQUIDACION
    FROM DB_EXCELENCIAYEFECTIVIDADORGANIZACIONAL.PUBLIC.EEO_MAESTRO_ORDEN_TRANSPORTE_LETRA L
    WHERE L.LET_ID_ORDEN_TRANSPORTE IN (SELECT ID_TRANSPORTE FROM ENTREGA_TRANSPORTE)
    QUALIFY ROW_NUMBER() OVER (PARTITION BY L.LET_ID_ORDEN_GASTO_TRANSPORTE, L.LET_POSICION_GASTO_TRANSPORTE
                               ORDER BY L.LET_FECHA_INSERCION DESC, L.LET_ID_ENTREGA) = 1
),
GASTO_TRANSPORTE AS (
    SELECT ID_TRANSPORTE,
           SUM(IFF(TIPO_POSICION = 'ZT05', VALOR, 0)) AS FLETE,
           SUM(IFF(TIPO_POSICION = 'ZDES', VALOR, 0)) AS DESCARGUE,
           SUM(IFF(TIPO_POSICION = 'ZSTB', VALOR, 0)) AS STANDBY,
           SUM(IFF(TIPO_POSICION = 'ZSAD', VALOR, 0)) AS ADICIONALES,
           SUM(IFF(TIPO_POSICION NOT IN ('ZT05', 'ZDES', 'ZSTB', 'ZSAD'), VALOR, 0)) AS OTROS,
           MAX(FECHA_LIQUIDACION) AS FECHA_LIQUIDACION
    FROM POSICION_GASTO
    GROUP BY 1
),
-- Cada entrega con su parte del transporte. La participación se calcula sobre TODAS las
-- entregas del viaje, antes de filtrar por clase de pedido.
REPARTO AS (
    SELECT ET.ID_TRANSPORTE, ET.FECHA_TRANSPORTE, ET.ID_ENTREGA, ET.ID_PEDIDO,
           COALESCE(C.CANTIDAD, 0) AS CANTIDAD, COALESCE(C.PACAS, 0) AS PACAS, COALESCE(C.BOLSAS, 0) AS BOLSAS,
           COALESCE(C.OTRAS_UNIDADES, 0) AS OTRAS_UNIDADES, COALESCE(C.PACAS_EQUIVALENTES, 0) AS PACAS_EQUIVALENTES,
           CASE -- todo lo amarrado a la entrega se anuló: vale cero, salvo que se haya vuelto
                -- a facturar en una factura que aún no viene amarrada (respaldo)
                WHEN V.FACTURAS > 0 AND V.ANULACION <> 0 AND ABS(V.VENTA + V.ANULACION) < 1
                    THEN IFF(FS.ID_ENTREGA IS NOT NULL, COALESCE(VR.VENTA, 0), 0)
                -- sus facturas vienen completas: venta por lote menos anulación
                WHEN V.FACTURAS > 0 AND V.FACTURAS_INCOMPLETAS = 0 THEN V.VENTA + V.ANULACION
                -- sin venta por lote, o con alguna factura incompleta: respaldo
                ELSE COALESCE(VR.VENTA, V.VENTA + V.ANULACION, 0)
           END AS VENTA,
           DIV0(COALESCE(C.PACAS_EQUIVALENTES, 0),
                SUM(COALESCE(C.PACAS_EQUIVALENTES, 0)) OVER (PARTITION BY ET.ID_TRANSPORTE)) AS PARTICIPACION,
           G.ID_TRANSPORTE IS NOT NULL AS LIQUIDADO,
           G.FLETE, G.DESCARGUE, G.STANDBY, G.ADICIONALES, G.OTROS
    FROM ENTREGA_TRANSPORTE ET
    LEFT JOIN CANTIDAD_ENTREGA C ON C.ID_ENTREGA = ET.ID_ENTREGA
    LEFT JOIN VENTA_ENTREGA V ON V.ID_ENTREGA = ET.ID_ENTREGA
    LEFT JOIN VENTA_RESPALDO VR ON VR.ID_ENTREGA = ET.ID_ENTREGA
    LEFT JOIN FACTURA_SUELTA FS ON FS.ID_ENTREGA = ET.ID_ENTREGA
    LEFT JOIN GASTO_TRANSPORTE G ON G.ID_TRANSPORTE = ET.ID_TRANSPORTE
),
CLIENTE AS (
    SELECT C."CLI_IdDestinatarioMercancia" AS ID_CLIENTE, C."CLI_ResponsablePago" AS CLIENTE,
           C."CLI_AreaComercial" AS UNIDAD_COMERCIAL, C."CLI_Poblacion" AS POBLACION
    FROM DB_DESARROLLOMARCASYMERCADOS.PUBLIC."DMM_Cliente" C
    QUALIFY ROW_NUMBER() OVER (PARTITION BY C."CLI_IdDestinatarioMercancia" ORDER BY C."CLI_ResponsablePago") = 1
),
-- Notas crédito nacionales (ZAN1) del periodo, por mes de la nota y cliente. Snowflake no las
-- ata a la entrega ni a la factura: se restan de la venta del cliente en ese mes.
NOTA_CREDITO AS (
    SELECT DATE_TRUNC('MONTH', TO_DATE(D."VEN_FechaFactura")) AS MES,
           LTRIM(TO_VARCHAR(D."VEN_IdResponsablePago"), '0') AS ID_CLIENTE,
           LEAST(SUM(D."VEN_VentaMonedaLocal"), 0) AS VALOR
    FROM DB_GENERACIONVALOR.PUBLIC."GEV_VentaDiaria" D, PARAMETRO
    WHERE D."VEN_IdClaseFactura" = 'ZAN1'
      AND TO_DATE(D."VEN_FechaFactura") BETWEEN FECHA_DESDE AND FECHA_HASTA
    GROUP BY 1, 2
),
-- Venta facturada de cada cliente en cada mes (mes del transporte).
VENTA_CLIENTE_MES AS (
    SELECT DATE_TRUNC('MONTH', R.FECHA_TRANSPORTE) AS MES, P.ID_CLIENTE, SUM(R.VENTA) AS VENTA
    FROM REPARTO R
    JOIN PEDIDO_UNICO P ON P.ID_PEDIDO = R.ID_PEDIDO
    WHERE P.CLASE_PEDIDO IN ('ZN01', 'ZN11', 'ZN15', 'ZN04', 'ZDGN')
    GROUP BY 1, 2
),
-- Fracción (entre -1 y 0) que las notas crédito le restan a la venta del cliente en el mes;
-- se aplica por igual a todas sus entregas de ese mes. Si las notas superan la venta, la
-- venta queda en cero. Si el cliente no tiene venta ese mes, la nota no se aplica.
AJUSTE_NOTA AS (
    SELECT V.MES, V.ID_CLIENTE, DIV0(GREATEST(N.VALOR, -V.VENTA), V.VENTA) AS FRACCION
    FROM VENTA_CLIENTE_MES V
    JOIN NOTA_CREDITO N ON N.MES = V.MES AND N.ID_CLIENTE = LTRIM(TO_VARCHAR(V.ID_CLIENTE), '0')
    WHERE V.VENTA > 0
),
POR_CLIENTE AS (
    SELECT DATE_TRUNC('MONTH', R.FECHA_TRANSPORTE)          AS MES,
           P.ID_CLIENTE,
           COUNT(DISTINCT R.ID_TRANSPORTE)                  AS TRANSPORTES,
           COUNT(DISTINCT IFF(R.LIQUIDADO, NULL, R.ID_TRANSPORTE)) AS TRANSPORTES_SIN_LIQUIDAR,
           COUNT(DISTINCT P.ID_DESTINATARIO)                AS PUNTOS_ENTREGA,
           COUNT(DISTINCT R.ID_ENTREGA)                     AS ENTREGAS,
           SUM(R.CANTIDAD)                                  AS CANTIDAD,
           SUM(R.PACAS)                                     AS PACAS,
           SUM(R.BOLSAS)                                    AS BOLSAS,
           SUM(R.OTRAS_UNIDADES)                            AS OTRAS_UNIDADES,
           SUM(R.PACAS_EQUIVALENTES)                        AS PACAS_EQUIVALENTES,
           SUM(R.VENTA)                                     AS VENTA_FACTURADA,
           SUM(R.VENTA * COALESCE(A.FRACCION, 0))           AS NOTAS_CREDITO,
           SUM(R.VENTA * (1 + COALESCE(A.FRACCION, 0)))     AS VENTA,
           SUM(IFF(R.LIQUIDADO, R.VENTA * (1 + COALESCE(A.FRACCION, 0)), 0)) AS VENTA_LIQUIDADA,
           COALESCE(SUM(R.FLETE * R.PARTICIPACION), 0)      AS FLETE,
           COALESCE(SUM(R.DESCARGUE * R.PARTICIPACION), 0)  AS DESCARGUE,
           COALESCE(SUM(R.STANDBY * R.PARTICIPACION), 0)    AS STANDBY,
           COALESCE(SUM(R.ADICIONALES * R.PARTICIPACION), 0) AS ADICIONALES,
           COALESCE(SUM(R.OTROS * R.PARTICIPACION), 0)      AS OTROS
    FROM REPARTO R
    JOIN PEDIDO_UNICO P ON P.ID_PEDIDO = R.ID_PEDIDO
    LEFT JOIN AJUSTE_NOTA A ON A.MES = DATE_TRUNC('MONTH', R.FECHA_TRANSPORTE) AND A.ID_CLIENTE = P.ID_CLIENTE
    WHERE P.CLASE_PEDIDO IN ('ZN01', 'ZN11', 'ZN15', 'ZN04', 'ZDGN')
    GROUP BY 1, 2
)
SELECT
    PC.MES                                                        AS "Mes",
    CL.UNIDAD_COMERCIAL                                           AS "Unidad comercial",
    PC.ID_CLIENTE                                                 AS "Cliente",
    CL.CLIENTE                                                    AS "Nombre cliente",
    CL.POBLACION                                                  AS "Población",
    PC.TRANSPORTES                                                AS "Transportes",
    PC.TRANSPORTES_SIN_LIQUIDAR                                   AS "Transportes sin gasto",
    PC.PUNTOS_ENTREGA                                             AS "Puntos de entrega",
    PC.ENTREGAS                                                   AS "Entregas",
    PC.CANTIDAD                                                   AS "Cantidad",
    PC.PACAS                                                      AS "Pacas",
    PC.BOLSAS                                                     AS "Bolsas",
    PC.OTRAS_UNIDADES                                             AS "Otras unidades",
    ROUND(PC.PACAS_EQUIVALENTES, 3)                               AS "Pacas equivalentes",
    ROUND(PC.VENTA_FACTURADA)                                     AS "Venta facturada",
    ROUND(PC.NOTAS_CREDITO)                                       AS "Notas crédito",
    ROUND(PC.VENTA)                                               AS "Venta",
    ROUND(PC.VENTA_LIQUIDADA)                                     AS "Venta de viajes con gasto",
    ROUND(PC.FLETE)                                               AS "Flete",
    ROUND(PC.DESCARGUE)                                           AS "Descargue",
    ROUND(PC.STANDBY)                                             AS "Standby",
    ROUND(PC.ADICIONALES)                                         AS "Adicionales",
    ROUND(PC.OTROS)                                               AS "Otros",
    ROUND(PC.FLETE + PC.DESCARGUE + PC.STANDBY + PC.ADICIONALES + PC.OTROS) AS "Costo logístico",
    ROUND(DIV0(PC.FLETE, PC.VENTA_LIQUIDADA) * 100, 2)            AS "% flete",
    ROUND(DIV0(PC.DESCARGUE, PC.VENTA_LIQUIDADA) * 100, 2)        AS "% descargue",
    ROUND(DIV0(PC.STANDBY, PC.VENTA_LIQUIDADA) * 100, 2)          AS "% standby",
    ROUND(DIV0(PC.ADICIONALES, PC.VENTA_LIQUIDADA) * 100, 2)      AS "% adicionales",
    ROUND(DIV0(PC.OTROS, PC.VENTA_LIQUIDADA) * 100, 2)            AS "% otros",
    ROUND(DIV0(PC.FLETE + PC.DESCARGUE + PC.STANDBY + PC.ADICIONALES + PC.OTROS, PC.VENTA_LIQUIDADA) * 100, 2) AS "% costo logístico"
FROM POR_CLIENTE PC
LEFT JOIN CLIENTE CL ON CL.ID_CLIENTE = PC.ID_CLIENTE
ORDER BY 1, 2, PC.VENTA DESC
