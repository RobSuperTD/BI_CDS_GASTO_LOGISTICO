"""Tablero Costo Logístico por Cliente: la página.

Orden: encabezado -> carga -> filtros -> KPIs -> evolución mensual -> tablas.
Los filtros se aplican solo al pulsar "Aplicar filtros". Los cálculos están en datos.py y las
piezas visuales en ui.py. La app no maneja autenticación: la resuelve MS_BI en el borde.
"""

from __future__ import annotations

import streamlit as st

import datos
import ui

TITULO, SUBTITULO = "COSTO LOGÍSTICO POR CLIENTE", "Logística • Cadena de Suministros"
OPCIONES_COSTO = ["Flete + descargue + standby", "Sumar adicionales y otros"]
TOP_CLIENTES = 15

st.set_page_config(page_title="Costo Logístico por Cliente", layout="wide")
ui.estilos()
header = st.empty()
header.markdown(ui.encabezado(TITULO, SUBTITULO), unsafe_allow_html=True)

# ============================================================================ carga
try:
    with st.spinner("Cargando datos desde Snowflake..."):
        carga = datos.cargar_datos()
except Exception as exc:  # conexión, permisos de las tablas, SQL
    st.error(f"No se pudo consultar Snowflake: {exc}")
    st.stop()
header.markdown(ui.encabezado(TITULO, SUBTITULO, carga["actualizado"]), unsafe_allow_html=True)
tabla, sin_pedido = carga["tabla"], carga["sin_pedido"]
if not sin_pedido.empty:  # la tabla de pedidos de Snowflake tiene huecos en este momento
    meses_incompletos = ", ".join(datos.periodo(a, m) for a, m in zip(sin_pedido["Anio"], sin_pedido["Mes"]))
    st.warning(
        f"Datos incompletos en {meses_incompletos}: {ui.numero(sin_pedido['entregas'].sum())} entregas "
        f"({ui.millones(sin_pedido['venta'].sum())} de venta) no aparecen porque su pedido no está en la tabla de "
        "pedidos de Snowflake, que se recarga por tramos durante el día. Vuelve a cargar más tarde "
        "(tecla C para limpiar el caché).", icon="⚠️")

# ============================================================================ filtros
VACIOS = {"anios": (), "meses": (), "unidades": (), "clientes": (), "poblaciones": (), "estados": (),
          "umbral": datos.UMBRAL_DEFECTO, "incluir_adicionales": False}
filtros = st.session_state.setdefault("filtros_aplicados", dict(VACIOS))  # al entrar: todo el periodo cargado


def selector(etiqueta: str, clave: str, opciones: list, titulo: bool = True, **kwargs) -> tuple:
    if titulo:
        st.markdown(f"**{etiqueta}**")
    return tuple(st.multiselect(
        etiqueta, opciones, default=[v for v in filtros[clave] if v in opciones], placeholder="Todos",
        label_visibility="collapsed", key=f"filtros_{clave}", **kwargs))


with st.form("filtros", border=False):
    sel = {}
    fila1, fila2 = st.columns([1.7, 1, 1, 1, 1]), st.columns([1.7, 1, 1, 1, 1])
    with fila1[0]:
        st.markdown("**Año | Mes**")
        with st.container(key="fecha_filtro"):
            c_anio, c_mes = st.columns(2, gap=None)
            with c_anio:
                sel["anios"] = selector("Año", "anios", datos.opciones(tabla, "Anio"), titulo=False)
            with c_mes:
                sel["meses"] = selector("Mes", "meses", list(datos.MESES), titulo=False, format_func=datos.MESES.get)
    with fila1[1]:
        sel["unidades"] = selector("Unidad Comercial", "unidades", datos.opciones(tabla, "UNIDAD_COMERCIAL"))
    with fila1[2]:
        sel["clientes"] = selector("Cliente", "clientes", datos.opciones(tabla, "CLIENTE"))
    with fila1[3]:
        sel["poblaciones"] = selector("Población", "poblaciones", datos.opciones(tabla, "POBLACION"))
    with fila1[4]:
        sel["estados"] = selector("Estado Frente Al Umbral", "estados", datos.ESTADOS)
    with fila2[0]:
        st.markdown("**Costo Logístico**")
        sel["incluir_adicionales"] = st.radio(
            "Qué entra al costo logístico", OPCIONES_COSTO, horizontal=True, index=int(filtros["incluir_adicionales"]),
            label_visibility="collapsed", key="filtros_modo_costo") == OPCIONES_COSTO[1]
    with fila2[1]:
        st.markdown("**Umbral (% Sobre La Venta)**")
        sel["umbral"] = st.number_input(
            "Umbral", min_value=0.0, max_value=100.0, value=float(filtros["umbral"]), step=0.5, format="%.1f",
            label_visibility="collapsed", key="filtros_umbral")
    with fila2[4]:
        st.markdown("**&nbsp;**")
        aplicar = st.form_submit_button("Aplicar filtros", type="primary", width="stretch")

if aplicar and sel != filtros:
    st.session_state["filtros_aplicados"] = sel
    st.rerun()

v = datos.vista(tabla, filtros)
if not v["hay_datos"]:
    st.info("Sin registros para los filtros seleccionados.")
    st.stop()
t, comp, umbral, meses, clientes = v["total"], v["componentes"], v["umbral"], v["meses"], v["clientes"]
DETALLE_COSTO = "Flete + descargue + standby" + (" + adicionales + otros" if filtros["incluir_adicionales"] else "")

# ============================================================================ KPIs
ui.titulo_seccion("RESUMEN DEL PERIODO")
kpis = [
    ("Venta", ui.millones(t["VENTA"]), f"{ui.porcentaje(t['pct_venta_con_gasto'])} en viajes con gasto", None),
    ("Costo logístico", ui.millones(t["COSTO"]), DETALLE_COSTO, None),
    ("% costo logístico", ui.porcentaje(t["pct_costo"]) or "Sin gasto",
     f"Umbral {ui.umbral_texto(umbral)} · sobre la venta de viajes con gasto",
     ui.color_frente_al_umbral(t["pct_costo"], umbral)),
    ("Clientes sobre el umbral", ui.numero(t["sobre_umbral"]),
     f"de {ui.numero(t['con_gasto'])} {'cliente' if t['con_gasto'] == 1 else 'clientes'} con gasto",
     "rojo" if t["sobre_umbral"] else "verde"),
    ("Transportes", ui.numero(t["transportes"]), f"{ui.numero(t['transportes_sin_gasto'])} sin gasto en la VI11", None),
]
for columna, datos_kpi in zip(st.columns(len(kpis)), kpis):
    with columna:
        ui.kpi(*datos_kpi)

# ============================================================================ evolución mensual
izquierda, derecha = st.columns(2)
with izquierda, ui.tarjeta("Costo logístico por mes (millones de pesos)"):
    ui.leyenda([(datos.COMPONENTES[c], ui.COLOR_COMPONENTE[c], "barra") for c in comp])
    ui.grafico(ui.fig_costo_mensual(meses, comp), "costo_logistico_por_mes")
with derecha, ui.tarjeta("% de costo logístico por mes"):
    ui.leyenda([("% costo logístico", ui.AZUL, "linea"), (f"Umbral {ui.umbral_texto(umbral)}", ui.GRIS, "linea")])
    ui.grafico(ui.fig_pct_mensual(meses, umbral), "pct_costo_logistico_por_mes")
st.caption("El mes es el del documento de transporte. Los meses más recientes pueden tener viajes sin liquidar: "
           "su costo sube a medida que llegan las liquidaciones a la VI11.")

# ============================================================================ tablas
# Columnas: (título, campo, tipo). El tipo define cómo se pinta en pantalla y el formato en Excel.
GASTO = [(nombre, campo, "moneda") for campo, nombre in datos.COMPONENTES.items()]
TRANSPORTES = [("Transportes", "transportes", "entero"), ("Transportes Sin Gasto", "transportes_sin_gasto", "entero")]
COSTO = [("Venta", "VENTA", "moneda"), ("Venta De Viajes Con Gasto", "VENTA_CON_GASTO", "moneda"),
         ("% Venta Con Gasto", "pct_venta_con_gasto", "pct"), *GASTO, ("Costo Logístico", "COSTO", "total"),
         ("% Flete", "pct_flete", "pct"), ("% Descargue", "pct_descargue", "pct"), ("% Standby", "pct_standby", "pct"),
         ("% Costo Logístico", "pct_costo", "pastilla")]
VOLUMEN = [("Entregas", "ENTREGAS", "entero"), ("Pacas", "PACAS", "entero"), ("Bolsas", "BOLSAS", "entero"),
           ("Pacas Equivalentes", "PACAS_EQUIVALENTES", "decimal")]  # todo llevado a pacas: la base del reparto

with ui.tarjeta("Por unidad comercial"):
    ui.tabla(
        v["unidades"], "costo_logistico_unidad_comercial", umbral=umbral, total=t,
        columnas=[("Unidad Comercial", "UNIDAD_COMERCIAL", "nombre"), ("Clientes", "clientes", "entero"),
                  ("Clientes Sobre El Umbral", "sobre_umbral", "entero"), *TRANSPORTES, *COSTO],
        nota=f"Costo logístico = {DETALLE_COSTO.lower()}. Los porcentajes se calculan sobre la venta de los viajes "
             "que tienen gasto en la VI11; la venta de los viajes sin gasto no entra al cálculo.")

with ui.tarjeta("Clientes"):
    ui.tabla(
        clientes, "costo_logistico_clientes", umbral=umbral, altura=520,
        columnas=[("Cliente", "CLIENTE", "nombre"), ("Unidad Comercial", "UNIDAD_COMERCIAL", "texto"),
                  ("Población", "POBLACION", "texto"), *TRANSPORTES, *VOLUMEN, *COSTO],
        nota="Ordenados de mayor a menor % de costo logístico; al final, los clientes sin viajes con gasto. "
             "Pacas equivalentes: todo lo entregado llevado a pacas (una bolsa cuenta como su fracción de paca); "
             "es la base con la que se reparte el gasto de cada transporte.")

# Un solo cliente: su histórico mes a mes y sus transportes.
# Cualquier otro caso: los clientes sobre el umbral que más pesan en pesos.
if v["cliente_unico"]:
    with ui.tarjeta(f"Histórico de {v['cliente_unico']}"):
        ui.tabla(meses, "historico_del_cliente", umbral=umbral,
                 columnas=[("Mes", "Periodo", "texto"), *TRANSPORTES, *VOLUMEN, *COSTO])
    with ui.tarjeta("Transportes del cliente"):
        ui.tabla(
            v["transportes"], "transportes_del_cliente", umbral=umbral, altura=420,
            columnas=[("Fecha Transporte", "FECHA_TRANSPORTE", "fecha"), ("Transporte", "ID_TRANSPORTE", "texto"),
                      ("Con Gasto", "LIQUIDADO", "si_no"), *VOLUMEN, ("Venta", "VENTA", "moneda"), *GASTO,
                      ("Costo Logístico", "COSTO", "total"), ("% Costo Logístico", "pct_costo", "pastilla")],
            nota="Flete, descargue y standby son la parte del gasto del transporte que le toca al cliente, "
                 "repartida según las pacas equivalentes que viajaron para él.")
else:
    sobre = clientes[clientes["estado"] == datos.SOBRE].nlargest(TOP_CLIENTES, "COSTO")
    with ui.tarjeta(f"Clientes sobre el umbral de {ui.umbral_texto(umbral)} con mayor costo logístico (millones de pesos)"):
        if sobre.empty:
            st.info("Ningún cliente supera el umbral con los filtros seleccionados.")
        else:
            ui.grafico(ui.fig_clientes(sobre), "clientes_sobre_el_umbral", altura=max(240, 34 * len(sobre) + 70))
            st.caption(f"Hasta {TOP_CLIENTES} clientes, de mayor a menor costo. Junto a cada barra, el costo logístico "
                       "y el porcentaje que representa sobre su venta. Filtra un solo cliente para ver su histórico "
                       "mes a mes y sus transportes.")
