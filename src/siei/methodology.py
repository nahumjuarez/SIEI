"""Transformaciones explícitas. No empalma series ni supone una base universal."""

import pandas as pd


def reexpresar(datos, referencia, *, comparable, periodo="TIME_PERIOD", valor="valor"):
    """100 * I_t / I_b; `comparable=True` es una declaración del investigador.

    Aplicar a UNA serie y UNA geografía. No cambia canasta ni ponderadores.
    Los metadatos originales permanecen separados de la transformación derivada.
    """
    if comparable is not True:
        raise ValueError("Debe verificarse la comparabilidad de la serie.")
    for campo in ["indicador", "COBER_GEO"]:
        if campo in datos and datos[campo].nunique(dropna=False) > 1:
            raise ValueError("Se requiere una sola serie y geografía.")
    if datos[periodo].duplicated().any():
        raise ValueError("Periodos duplicados.")
    valores = pd.to_numeric(datos[valor], errors="raise")
    if not valores.dropna().map(lambda v: float("-inf") < v < float("inf")).all():
        raise ValueError("Valores no finitos.")
    b = valores[datos[periodo] == referencia]
    if len(b) != 1 or pd.isna(b.iloc[0]) or b.iloc[0] == 0:
        raise ValueError("Referencia ausente, ambigua, nula o cero.")
    salida = datos.copy(deep=True)
    salida["indice_reexpresado"] = 100 * valores / b.iloc[0]
    salida.attrs = {
        **datos.attrs,
        "transformacion": {
            "operacion": "100 * I_t / I_b",
            "referencia": referencia,
            "valor_referencia": 100,
            "comparabilidad_declarada_por_usuario": True,
        },
    }
    return salida
