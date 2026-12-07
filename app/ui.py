"""Piezas visuales del tablero: estilos, formatos, encabezado, tarjetas, KPIs, tablas con descarga y gráficos.

Identidad Somos Super: los estilos están en assets/estilos.css y el logo en assets/. Cada componente
del gasto lleva siempre el mismo color. Los gráficos usan un solo eje: los pesos y el porcentaje
van en gráficos separados, para que ninguna escala se lea contra la otra.
"""

from __future__ import annotations

import base64
import html
import io
import re
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from datos import COMPONENTES, MESES

ASSETS = Path(__file__).parent / "assets"
AZUL, TEXTO, GRIS, REJILLA = "#0033A0", "#2C2C2C", "#6B7280", "#E8ECF2"
# Colores del manual Somos Super, en un orden que se distingue bien entre vecinos (también con daltonismo)
COLOR_COMPONENTE = {"FLETE": "#0033A0", "DESCARGUE": "#CD7408", "STANDBY": "#008FD0",
                    "ADICIONALES": "#87007E", "OTROS": "#8CB136"}
MAX_FILAS = 500  # filas que se pintan en una tabla; el Excel las trae todas


def estilos() -> None:
    st.markdown(f"<style>{(ASSETS / 'estilos.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def _slug(nombre: str) -> str:
    """'% Costo logístico' -> 'pct_costo_logistico' (para claves de Streamlit y nombres de archivo)."""
    plano = unicodedata.normalize("NFKD", nombre.lower().replace("%", "pct")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plano).strip("_")


# ============================================================================ formatos
_A_ESPANOL = str.maketrans(",.", ".,")  # punto de miles y coma decimal


def numero(valor, decimales: int = 0) -> str:
    """1234567.8 -> '1.234.568'; nulo -> ''."""
    return "" if pd.isna(valor) else f"{valor:,.{decimales}f}".translate(_A_ESPANOL)


def moneda(valor) -> str:
    """'$ 1.234.568'."""
    return "" if pd.isna(valor) else f"$ {numero(valor)}"


def millones(valor) -> str:
    """Pesos en millones: '$ 49.032 M'; con un decimal por debajo de 100 millones ('$ 6,3 M')."""
    return "" if pd.isna(valor) else f"$ {numero(valor / 1e6, 1 if abs(valor) < 100e6 else 0)} M"


def porcentaje(fraccion) -> str:
    """0.2307 -> '23,07%'."""
    return "" if pd.isna(fraccion) else numero(fraccion * 100, 2) + "%"


def umbral_texto(umbral: float) -> str:
    """8.0 -> '8%'; 7.5 -> '7,5%'."""
    return f"{umbral:g}".replace(".", ",") + "%"


def fecha(valor) -> str:
    """'25/03/2026'."""
    return "" if pd.isna(valor) else pd.Timestamp(valor).strftime("%d/%m/%Y")


def fecha_larga(valor) -> str:
    """'14 de octubre de 2026, 15:30'."""
    return f"{valor.day} de {MESES[valor.month].lower()} de {valor.year}, {valor:%H:%M}"


def texto(valor) -> str:
    """Texto escapado para HTML; nulo -> ''."""
    return "" if pd.isna(valor) else html.escape(str(valor))


def pastilla(pct, umbral: float) -> str:
    """Pastilla del % de costo logístico: roja si pasa el umbral, verde si no; vacía si no hay
    viajes con gasto (no hay sobre qué calcular el porcentaje)."""
    if pd.isna(pct):
        return ""
    return f'<span class="pct-pill {"sobre" if pct * 100 > umbral else "dentro"}">{porcentaje(pct)}</span>'


def color_frente_al_umbral(pct, umbral: float) -> str:
    """Color del KPI del % de costo logístico: "gris" sin gasto, "rojo" sobre el umbral, "verde" dentro."""
    return "gris" if pd.isna(pct) else "rojo" if pct * 100 > umbral else "verde"


# ============================================================================ bloques de la página
def encabezado(titulo: str, subtitulo: str, actualizado=None) -> str:
    """Franja azul con el logo blanco (el indicado sobre fondo azul), el título y la fecha de los datos."""
    logo = base64.b64encode((ASSETS / "logo_somos_super_blanco.png").read_bytes()).decode()
    sello = f'<div class="updated">Datos actualizados al <b>{fecha_larga(actualizado)}</b></div>' if actualizado else ""
    return (f'<div class="hero"><img class="logo" src="data:image/png;base64,{logo}" alt="Somos Super">'
            f'<h1>{html.escape(titulo)}</h1><div class="bar"></div>'
            f'<div class="sub">{html.escape(subtitulo)}</div>{sello}</div>')


def titulo_seccion(titulo: str) -> None:
    st.markdown(f'<div class="section-title">{html.escape(titulo)}<div class="rule"></div></div>', unsafe_allow_html=True)


@contextmanager
def tarjeta(titulo: str | None = None, clave: str | None = None, height: int | None = None):
    """Tarjeta blanca: un st.container con key "card-..." (el CSS pinta .st-key-card-*)."""
    with st.container(border=False, key=f"card-{_slug(clave or titulo)}", **({"height": height} if height else {})):
        if titulo:
            st.markdown(f'<div class="card-title">{html.escape(titulo)}</div>', unsafe_allow_html=True)
        yield


def kpi(titulo: str, valor: str, detalle: str, color: str | None = None) -> None:
    """Tarjeta con etiqueta, valor ya formateado y una línea de detalle. color: "verde" | "rojo" | "gris"."""
    with tarjeta(clave=f"kpi {titulo}", height=128):
        st.markdown(
            f'<div class="kpi-block"><div class="kpi-label">{html.escape(titulo)}</div>'
            f'<div class="kpi-value {f"kpi-{color}" if color else ""}">{valor}</div>'
            f'<div class="kpi-sub">{html.escape(detalle)}</div></div>', unsafe_allow_html=True)


def leyenda(items: list[tuple[str, str, str]]) -> None:
    """Convenciones de una gráfica, debajo del título de la tarjeta. items: (nombre, color, "barra" | "linea")."""
    st.markdown('<div class="leyenda">' + "".join(
        f'<span class="leyenda-item"><span class="leyenda-{tipo}" style="background:{color}"></span>'
        f'{html.escape(nombre)}</span>' for nombre, color, tipo in items) + "</div>", unsafe_allow_html=True)


# ============================================================================ tablas con descarga
# Formato de Excel por tipo de columna (el separador de miles y de decimales lo pone Excel según su región)
_EXCEL = {"entero": "#,##0", "decimal": "#,##0.0", "moneda": '"$" #,##0', "total": '"$" #,##0', "pct": "0.00%", "pastilla": "0.00%",
          "fecha": "dd/mm/yyyy"}


def _excel(df: pd.DataFrame, columnas: list[tuple[str, str, str]]) -> bytes:
    """Archivo .xlsx con la tabla completa: valores reales (no texto) y el formato de cada columna."""
    from openpyxl.utils import get_column_letter

    salida = df[[campo for _, campo, _ in columnas]].set_axis([titulo for titulo, _, _ in columnas], axis=1)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for titulo, _, tipo in columnas:
            if tipo == "si_no":
                salida[titulo] = salida[titulo].map({True: "Sí", False: "No"})
        salida.to_excel(writer, index=False, sheet_name="Datos")
        hoja = writer.sheets["Datos"]
        for j, (_, _, tipo) in enumerate(columnas, start=1):
            hoja.column_dimensions[get_column_letter(j)].width = 40 if tipo == "nombre" else 16
            if tipo in _EXCEL:
                for (celda,) in hoja.iter_rows(min_row=2, min_col=j, max_col=j):
                    celda.number_format = _EXCEL[tipo]
    return buffer.getvalue()


def tabla(df: pd.DataFrame, archivo: str, columnas: list[tuple[str, str, str]], umbral: float,
          total: dict | None = None, altura: int | None = None, nota: str = "") -> None:
    """Tabla HTML (encabezado azul fijo, scroll) con su botón "Descargar Excel" y una nota al pie.

    archivo: nombre del Excel. columnas: (título, campo, tipo), con tipo "texto" | "nombre" | "entero" | "decimal" | "moneda" | "total" |
    "pct" | "pastilla" | "fecha" | "si_no". Si la primera columna es "nombre", queda fija al
    desplazarse a la derecha. `total`: valores de la fila Total General (por campo).
    """
    pinta = {"texto": texto, "nombre": texto, "entero": numero, "decimal": lambda v: numero(v, 1), "moneda": moneda, "pct": porcentaje, "fecha": fecha,
             "total": lambda v: f"<b>{moneda(v)}</b>", "pastilla": lambda v: pastilla(v, umbral),
             "si_no": lambda v: "Sí" if v else "No"}
    campos = [campo for _, campo, _ in columnas]

    def fila(valores, clase: str = "") -> str:
        celdas = "".join(f'<td class="{tipo}">{pinta[tipo](v)}</td>' for v, (_, _, tipo) in zip(valores, columnas))
        return f'<tr class="{clase}">{celdas}</tr>'

    filas = [fila(v) for v in df[campos].head(MAX_FILAS).itertuples(index=False, name=None)]
    if total:
        filas.append(fila(["Total General", *[total.get(c) for c in campos[1:]]], "total-row"))
    alto = f"max-height:{altura}px;" if altura else ""
    fija = "fija" if columnas[0][2] == "nombre" else ""
    st.markdown(
        f'<div class="detail-table-outer"><div class="detail-table-wrap" style="{alto}">'
        f'<table class="detail-table {fija}"><thead><tr>'
        + "".join(f"<th>{html.escape(titulo)}</th>" for titulo, _, _ in columnas)
        + f'</tr></thead><tbody>{"".join(filas)}</tbody></table></div></div>', unsafe_allow_html=True)
    st.download_button(  # el archivo se arma solo al pulsarlo y no recarga la página
        "⬇ Descargar Excel", data=lambda: _excel(df, columnas), file_name=f"{_slug(archivo)}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"xls_{_slug(archivo)}",
        on_click="ignore", type="tertiary")
    if len(df) > MAX_FILAS:
        nota += f" Se muestran las primeras {MAX_FILAS} filas de {numero(len(df))}: el Excel las trae todas."
    if nota:
        st.caption(nota.strip())


# ============================================================================ gráficos
def grafico(fig: go.Figure, nombre: str, altura: int = 340) -> None:
    """Estilo común y, de la barra de Plotly, solo el botón de descarga en JPG."""
    fig.update_layout(
        height=altura, margin=dict(l=8, r=8, t=30, b=8), showlegend=False,  # la leyenda va en HTML, sobre la gráfica
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",  # blanco como la tarjeta: el JPG no tiene transparencia
        font=dict(family="Dosis, Nunito, sans-serif", size=12, color=TEXTO), separators=",.",
        hoverlabel=dict(font_size=12), dragmode=False,  # sin zoom: la gráfica no puede quedar "atrapada"
    )
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    st.plotly_chart(fig, width="stretch", key=f"fig_{nombre}", config={
        "displayModeBar": True, "displaylogo": False, "modeBarButtons": [["toImage"]],
        "toImageButtonOptions": {"format": "jpeg", "filename": nombre, "scale": 2}})


def fig_costo_mensual(meses: pd.DataFrame, componentes: list[str]) -> go.Figure:
    """Costo logístico por mes en millones de pesos: una barra por mes, apilada por componente, con el total encima."""
    fig = go.Figure()
    for c in componentes:
        fig.add_bar(
            x=meses["Periodo"], y=meses[c] / 1e6, marker=dict(color=COLOR_COMPONENTE[c], line=dict(color="#FFFFFF", width=2)),
            customdata=[moneda(v) for v in meses[c]],
            hovertemplate=f"<b>%{{x}}</b><br>{COMPONENTES[c]}: %{{customdata}}<extra></extra>")
    fig.add_scatter(
        x=meses["Periodo"], y=meses["COSTO"] / 1e6, mode="text", text=[millones(v) for v in meses["COSTO"]],
        textposition="top center", textfont=dict(color=TEXTO, size=12), hoverinfo="skip", cliponaxis=False)
    fig.update_layout(barmode="stack", bargap=0.45)
    fig.update_xaxes(type="category")
    fig.update_yaxes(range=[0, max(float(meses["COSTO"].max()) / 1e6 * 1.15, 1e-6)], tickformat=",.0f", ticksuffix=" M",
                     gridcolor=REJILLA, zeroline=False)
    return fig


def fig_pct_mensual(meses: pd.DataFrame, umbral: float) -> go.Figure:
    """% de costo logístico por mes (línea) contra el umbral (línea punteada gris)."""
    valores = [None if pd.isna(v) else v for v in meses["pct_costo"]]
    etiquetas = [porcentaje(v) for v in valores]
    fig = go.Figure(go.Scatter(
        x=meses["Periodo"], y=valores, mode="lines+markers+text", line=dict(color=AZUL, width=2.5), marker=dict(size=8),
        text=etiquetas, textposition="top center", textfont=dict(color=TEXTO), cliponaxis=False, connectgaps=False,
        hovertemplate="<b>%{x}</b><br>Costo logístico: %{text}<extra></extra>"))
    fig.add_hline(y=umbral / 100, line=dict(color=GRIS, width=1.5, dash="dash"),
                  annotation_text=f"Umbral {umbral_texto(umbral)}", annotation_position="top left",
                  annotation_font=dict(color=GRIS, size=11))
    fig.update_xaxes(type="category")
    fig.update_yaxes(range=[0, max([v for v in valores if v is not None] + [umbral / 100]) * 1.25], tickformat=".0%",
                     gridcolor=REJILLA, zeroline=False)
    return fig


def fig_clientes(clientes: pd.DataFrame) -> go.Figure:
    """Barras horizontales: costo logístico (millones) por cliente, de mayor a menor, con el valor y su
    porcentaje sobre la venta al final de cada barra."""
    d = clientes.iloc[::-1]  # Plotly dibuja de abajo hacia arriba
    etiquetas = [f"{moneda(c)} · {porcentaje(p)}" for c, p in zip(d["COSTO"], d["pct_costo"])]
    fig = go.Figure(go.Bar(
        x=d["COSTO"] / 1e6, y=[n if len(n) <= 44 else n[:43] + "…" for n in d["CLIENTE"]], orientation="h",
        marker=dict(color=AZUL), text=etiquetas, textposition="outside", textfont=dict(color=TEXTO, size=11),
        cliponaxis=False,
        hovertext=[f"<b>{html.escape(n)}</b><br>Costo logístico: {e}<br>Venta de viajes con gasto: {moneda(v)}"
                   for n, e, v in zip(d["CLIENTE"], etiquetas, d["VENTA_CON_GASTO"])],
        hovertemplate="%{hovertext}<extra></extra>"))
    fig.update_layout(bargap=0.35)
    fig.update_xaxes(range=[0, max(float(d["COSTO"].max()) / 1e6 * 1.45, 1e-6)],  # aire para la etiqueta
                     tickformat=",.1f", ticksuffix=" M", gridcolor=REJILLA, zeroline=False)
    fig.update_yaxes(type="category", automargin=True)
    return fig
