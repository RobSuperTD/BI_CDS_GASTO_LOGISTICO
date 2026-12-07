"""Datos del tablero Costo Logístico por Cliente: consulta a Snowflake, filtros y agregados (sin UI).

La consulta es una sola: app/sql/costo_logistico_por_cliente.sql. Ese archivo tiene las reglas
de venta, gasto y reparto validadas contra SAP (ZSD010 y VI11) y se puede correr tal cual en
Snowflake: da una fila por mes y cliente. El tablero usa las mismas reglas (todo lo que va antes
de POR_CLIENTE) y cambia solo el SELECT final, para traer una fila por transporte y cliente: con
ese detalle los filtros, los conteos y el histórico de un cliente se calculan aquí, en pandas.

  - El gasto de cada transporte se reparte entre sus entregas según las pacas equivalentes
    (todo llevado a pacas: una bolsa pesa su fracción de paca).
  - Venta = lo facturado menos las notas crédito del cliente en el mes.
  - Costo logístico = flete + descargue + standby + adicionales + otros.
  - Porcentaje = costo / venta de los viajes que tienen gasto. Un viaje sin gasto no tiene
    documento en la VI11 (su costo se registra por otro lado): ni su venta ni su costo entran.
  - Un cliente está "sobre el umbral" si su porcentaje supera la meta de Logística (5 %). El
    costo y el umbral son fijos: no se eligen en pantalla.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
from dotenv import dotenv_values

MESES = {1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
         9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"}
COMPONENTES = {"FLETE": "Flete", "DESCARGUE": "Descargue", "STANDBY": "Standby",
               "ADICIONALES": "Adicionales", "OTROS": "Otros"}  # campo -> nombre; todos entran al costo logístico
UMBRAL_DEFECTO = 5.0  # meta de Logística: % sobre la venta a partir del cual se revisa si conviene atender directo
SOBRE, DENTRO, SIN_GASTO = "Sobre el umbral", "Dentro del umbral", "Sin gasto"
ESTADOS = [SOBRE, DENTRO, SIN_GASTO]

# Tope inferior de carga (fecha del documento de transporte): las reglas están validadas contra SAP
# desde junio de 2026. Ajustar aquí si se necesita ampliar la ventana.
FECHA_MINIMA = "2026-06-01"

# ============================================================================ Snowflake
# En local, las variables SF_* se leen del .env de la ruta fija (solo esas cinco); en el servidor
# ese archivo no existe y llegan como variables de entorno del contenedor.
RUTA_ENV = r"C:\Users\fernando.patino\OneDrive - SUPER DE ALIMENTOS S A\Documentos\Proyectos\Snowflake\.env"
if os.path.exists(RUTA_ENV):
    _env = dotenv_values(RUTA_ENV)
    for _variable in ("SF_USER", "SF_ACCOUNT", "SF_PRIVATE_KEY_PATH", "SF_ROLE", "SF_WAREHOUSE"):
        if _env.get(_variable) and not os.getenv(_variable):
            os.environ[_variable] = _env[_variable]

RUTA_SQL = Path(__file__).parent / "sql" / "costo_logistico_por_cliente.sql"
_PERIODO = re.compile(r"TO_DATE\('\d{4}-\d{2}-\d{2}'\) AS FECHA_DESDE, TO_DATE\('\d{4}-\d{2}-\d{2}'\) AS FECHA_HASTA")
_CORTE = "POR_CLIENTE AS ("

# Una fila por transporte y cliente, con la parte del gasto del transporte que le toca.
SELECT_TABLERO = """
SELECT R.FECHA_TRANSPORTE,
       TO_VARCHAR(R.ID_TRANSPORTE)                              AS ID_TRANSPORTE,
       TO_VARCHAR(P.ID_CLIENTE)                                 AS ID_CLIENTE,
       CL.CLIENTE,
       CL.UNIDAD_COMERCIAL,
       CL.POBLACION,
       COUNT(DISTINCT R.ID_ENTREGA)                             AS ENTREGAS,
       SUM(R.PACAS)::FLOAT                                      AS PACAS,
       SUM(R.BOLSAS)::FLOAT                                     AS BOLSAS,
       SUM(R.PACAS_EQUIVALENTES)::FLOAT                         AS PACAS_EQUIVALENTES,
       SUM(R.VENTA)::FLOAT                                      AS VENTA_FACTURADA,
       SUM(R.VENTA * COALESCE(A.FRACCION, 0))::FLOAT            AS NOTAS_CREDITO,
       BOOLOR_AGG(R.LIQUIDADO)                                  AS LIQUIDADO,
       COALESCE(SUM(R.FLETE * R.PARTICIPACION), 0)::FLOAT       AS FLETE,
       COALESCE(SUM(R.DESCARGUE * R.PARTICIPACION), 0)::FLOAT   AS DESCARGUE,
       COALESCE(SUM(R.STANDBY * R.PARTICIPACION), 0)::FLOAT     AS STANDBY,
       COALESCE(SUM(R.ADICIONALES * R.PARTICIPACION), 0)::FLOAT AS ADICIONALES,
       COALESCE(SUM(R.OTROS * R.PARTICIPACION), 0)::FLOAT       AS OTROS,
       P.ID_PEDIDO IS NULL                                      AS SIN_PEDIDO
FROM REPARTO R
LEFT JOIN PEDIDO_UNICO P ON P.ID_PEDIDO = R.ID_PEDIDO
LEFT JOIN CLIENTE CL ON CL.ID_CLIENTE = P.ID_CLIENTE
LEFT JOIN AJUSTE_NOTA A ON A.MES = DATE_TRUNC('MONTH', R.FECHA_TRANSPORTE) AND A.ID_CLIENTE = P.ID_CLIENTE
WHERE P.CLASE_PEDIDO IN ('ZN01', 'ZN11', 'ZN15', 'ZN04', 'ZDGN')
   -- Entregas con venta cuyo pedido no está en la tabla de pedidos. No deberían existir: la
   -- tabla se recarga por tramos y a ratos le faltan pedidos. No entran a los cálculos (no se
   -- sabe de qué cliente son); se traen solo para avisar en pantalla que el periodo está incompleto.
   OR (P.ID_PEDIDO IS NULL AND R.VENTA <> 0)
GROUP BY 1, 2, 3, 4, 5, 6, P.ID_PEDIDO IS NULL
"""


def sql_tablero(desde: str, hasta: str) -> str:
    """La consulta validada, con el periodo pedido y el SELECT final del tablero."""
    sql = RUTA_SQL.read_text(encoding="utf-8-sig")
    if len(_PERIODO.findall(sql)) != 1 or _CORTE not in sql:
        raise ValueError(f"{RUTA_SQL.name}: no se encontró el periodo de PARAMETRO o el CTE POR_CLIENTE.")
    sql = _PERIODO.sub(f"TO_DATE('{desde}') AS FECHA_DESDE, TO_DATE('{hasta}') AS FECHA_HASTA", sql)
    return sql.split(_CORTE, 1)[0].rstrip().rstrip(",") + SELECT_TABLERO


def _consultar(sql: str) -> pd.DataFrame:
    """Conexión por llave privada .p8. Se lee con fetchall(): no depende de Arrow, que en algunos
    equipos Windows está bloqueado."""
    import snowflake.connector

    conexion = snowflake.connector.connect(
        user=os.getenv("SF_USER"), account=os.getenv("SF_ACCOUNT"), authenticator="SNOWFLAKE_JWT",
        private_key_file=os.getenv("SF_PRIVATE_KEY_PATH"), role=os.getenv("SF_ROLE"),
        warehouse=os.getenv("SF_WAREHOUSE"),
    )
    try:
        cursor = conexion.cursor()
        cursor.execute(sql)
        return pd.DataFrame(cursor.fetchall(), columns=[c[0] for c in cursor.description])
    finally:
        conexion.close()


def periodo(anio: int, mes: int) -> str:
    """'Mar-26'."""
    return f"{MESES[mes][:3]}-{str(anio)[2:]}"


def preparar(crudo: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tipos, año y mes del transporte, etiqueta del cliente, venta (facturado menos notas crédito)
    y venta de los viajes con gasto.

    Devuelve (tabla, sin_pedido). `sin_pedido` resume por mes las entregas con venta cuyo pedido
    no está en la tabla de pedidos de Snowflake: no entran a la tabla y sirven solo para avisar
    que el periodo está incompleto.
    """
    t = crudo.copy()
    for col in ["ENTREGAS", "PACAS", "BOLSAS", "PACAS_EQUIVALENTES", "VENTA_FACTURADA", "NOTAS_CREDITO", *COMPONENTES]:
        t[col] = pd.to_numeric(t[col], errors="coerce").fillna(0.0).astype(float)
    t["VENTA"] = t["VENTA_FACTURADA"] + t["NOTAS_CREDITO"]  # las notas crédito vienen en negativo
    t["FECHA_TRANSPORTE"] = pd.to_datetime(t["FECHA_TRANSPORTE"])
    t["Anio"] = t["FECHA_TRANSPORTE"].dt.year.astype(int)
    t["Mes"] = t["FECHA_TRANSPORTE"].dt.month.astype(int)
    t["LIQUIDADO"] = t["LIQUIDADO"].fillna(False).astype(bool)
    t["ID_TRANSPORTE"] = t["ID_TRANSPORTE"].astype(str)
    t["UNIDAD_COMERCIAL"] = t["UNIDAD_COMERCIAL"].fillna("Sin unidad comercial").astype(str)
    t["POBLACION"] = t["POBLACION"].fillna("").astype(str).str.strip().str.title()
    t["CLIENTE"] = (t["ID_CLIENTE"].fillna("").astype(str).str.lstrip("0") + " - "
                    + t["CLIENTE"].fillna("Sin nombre").astype(str).str.strip())
    t["VENTA_CON_GASTO"] = np.where(t["LIQUIDADO"], t["VENTA"], 0.0)
    falta = t["SIN_PEDIDO"].fillna(False).astype(bool)
    sin_pedido = (t[falta].groupby(["Anio", "Mes"], as_index=False)
                  .agg(entregas=("ENTREGAS", "sum"), venta=("VENTA", "sum")).sort_values(["Anio", "Mes"]))
    return t[~falta].drop(columns=["SIN_PEDIDO", "ID_CLIENTE"]).reset_index(drop=True), sin_pedido


@st.cache_data(ttl=3600, show_spinner=False)
def cargar_datos() -> dict:
    """Transportes desde FECHA_MINIMA hasta hoy, ya preparados, con la hora de la carga (caché de 1 hora)."""
    tabla, sin_pedido = preparar(_consultar(sql_tablero(FECHA_MINIMA, date.today().isoformat())))
    return {"tabla": tabla, "sin_pedido": sin_pedido, "actualizado": datetime.now()}


# ============================================================================ filtros y agregados
_SUMAS = ["ENTREGAS", "PACAS", "BOLSAS", "PACAS_EQUIVALENTES", "VENTA_FACTURADA", "NOTAS_CREDITO", "VENTA",
          "VENTA_CON_GASTO", *COMPONENTES]
_PORCENTAJES = [*COMPONENTES, "COSTO"]  # cada uno sobre la venta de los viajes con gasto: pct_flete ... pct_costo
_FILTROS = {"anios": "Anio", "meses": "Mes", "unidades": "UNIDAD_COMERCIAL", "clientes": "CLIENTE",
            "poblaciones": "POBLACION"}


def opciones(tabla: pd.DataFrame, columna: str) -> list:
    return sorted(v for v in tabla[columna].dropna().unique().tolist() if v != "")


def resumir(df: pd.DataFrame, por: list[str]) -> pd.DataFrame:
    """Suma por `por`, con transportes distintos, costo (todos los gastos) y porcentajes sobre la venta con gasto."""
    columnas = [*por, "transportes", "transportes_sin_gasto", *_SUMAS, "COSTO",
                *(f"pct_{c.lower()}" for c in _PORCENTAJES), "pct_venta_con_gasto"]
    if df.empty:
        return pd.DataFrame(columns=columnas)
    r = df.groupby(por, sort=False, dropna=False)[_SUMAS].sum()
    r["transportes"] = df.groupby(por, sort=False, dropna=False)["ID_TRANSPORTE"].nunique()
    sin_gasto = df[~df["LIQUIDADO"]].groupby(por, sort=False, dropna=False)["ID_TRANSPORTE"].nunique()
    r["transportes_sin_gasto"] = sin_gasto.reindex(r.index).fillna(0).astype(int)
    r["COSTO"] = r[list(COMPONENTES)].sum(axis=1)
    base = r["VENTA_CON_GASTO"].where(r["VENTA_CON_GASTO"] > 0)  # sin venta con gasto no hay porcentaje
    for campo in _PORCENTAJES:
        r[f"pct_{campo.lower()}"] = r[campo] / base
    r["pct_venta_con_gasto"] = r["VENTA_CON_GASTO"] / r["VENTA"].where(r["VENTA"] > 0)
    return r.reset_index()[columnas]


def vista(tabla: pd.DataFrame, f: dict) -> dict:
    """Todo lo que pinta la página con los filtros aplicados (vacío = todos).

    El filtro de estado frente al umbral se resuelve por cliente, con los demás filtros ya
    aplicados, y después aplica a todo, igual que el resto de filtros.
    """
    df = tabla
    for clave, columna in _FILTROS.items():
        if f[clave]:
            df = df[df[columna].isin(f[clave])]

    # Un renglón por cliente: mayor porcentaje primero; los clientes sin gasto, al final por venta.
    clientes = resumir(df, ["CLIENTE", "UNIDAD_COMERCIAL", "POBLACION"])
    clientes["estado"] = np.select([clientes["pct_costo"].isna(), clientes["pct_costo"] * 100 > UMBRAL_DEFECTO],
                                   [SIN_GASTO, SOBRE], DENTRO)
    clientes = clientes.sort_values(["pct_costo", "VENTA"], ascending=False, na_position="last")
    if f["estados"]:
        clientes = clientes[clientes["estado"].isin(f["estados"])]
        df = df[df["CLIENTE"].isin(clientes["CLIENTE"])]
    if df.empty:
        return {"hay_datos": False}
    clientes = clientes.reset_index(drop=True)

    conteo = clientes.groupby("UNIDAD_COMERCIAL").agg(
        clientes=("CLIENTE", "size"), sobre_umbral=("estado", lambda s: int((s == SOBRE).sum())))
    unidades = resumir(df, ["UNIDAD_COMERCIAL"]).join(conteo, on="UNIDAD_COMERCIAL")
    meses = resumir(df, ["Anio", "Mes"]).sort_values(["Anio", "Mes"]).reset_index(drop=True)
    meses["Periodo"] = [periodo(a, m) for a, m in zip(meses["Anio"], meses["Mes"])]
    total = resumir(df.assign(_todo=0), ["_todo"]).iloc[0].to_dict()
    total.update(clientes=len(clientes), sobre_umbral=int((clientes["estado"] == SOBRE).sum()),
                 con_gasto=int((clientes["estado"] != SIN_GASTO).sum()))
    return {
        "hay_datos": True, "total": total, "clientes": clientes,
        "unidades": unidades.sort_values("VENTA", ascending=False).reset_index(drop=True), "meses": meses,
        # Detalle por transporte (se muestra cuando queda un solo cliente): del más reciente al más antiguo.
        "transportes": resumir(df, ["FECHA_TRANSPORTE", "ID_TRANSPORTE", "LIQUIDADO"])
                       .sort_values(["FECHA_TRANSPORTE", "ID_TRANSPORTE"], ascending=False).reset_index(drop=True),
        "cliente_unico": clientes["CLIENTE"].iloc[0] if len(clientes) == 1 else None,
    }
