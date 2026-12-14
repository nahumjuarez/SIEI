import json
import re
from urllib.parse import urlencode

import pandas as pd

from ..storage import Almacen, solicitar
from ..validation import valor_decimal, valor_numerico

BASE_URL = "https://api.worldbank.org/v2"


def _pagina(contenido: bytes) -> tuple[dict, list[dict]]:
    try:
        respuesta = json.loads(contenido)
        if (
            not isinstance(respuesta, list)
            or len(respuesta) != 2
            or not isinstance(respuesta[0], dict)
        ):
            raise ValueError
        meta, filas = respuesta
        if any(not re.fullmatch(r"[0-9]+", str(meta[k])) for k in ("total", "pages", "page")):
            raise ValueError("Conteos inválidos.")
        total, paginas, pagina = (int(meta[k]) for k in ("total", "pages", "page"))
        if total == 0 and filas is None and paginas in (0, 1) and pagina == 1:
            return meta, []
        if paginas != 1 or pagina != 1 or not isinstance(filas, list) or total != len(filas):
            raise ValueError
        if any(not isinstance(fila, dict) for fila in filas):
            raise ValueError
        return meta, filas
    except (TypeError, KeyError, ValueError):
        raise ValueError(
            "Respuesta Banco Mundial inválida o paginada; no se aceptan páginas parciales."
        ) from None


def _pais_recibido(fila, solicitado, tipo):
    if tipo == "pais":
        campo = "id" if len(solicitado) == 3 else "iso2Code"
        return str(fila.get(campo, "")).upper() == solicitado
    if len(solicitado) == 3:
        return str(fila.get("countryiso3code", "")).upper() == solicitado
    pais = fila.get("country")
    return isinstance(pais, dict) and str(pais.get("id", "")).upper() == solicitado


def _validar(contenido, indicador, paises, inicio, fin, tipo):
    _, filas = _pagina(contenido)
    identidades = set()
    paises_recibidos = set()
    for fila in filas:
        if tipo == "indicador":
            if fila.get("id") != indicador:
                raise ValueError("Metadatos de otro indicador.")
            identidad = indicador
        else:
            coincidencias = [p for p in paises if _pais_recibido(fila, p, tipo)]
            if len(coincidencias) != 1:
                raise ValueError("País recibido distinto o ambiguo.")
            pais = coincidencias[0]
            paises_recibidos.add(pais)
            identidad = pais
            if tipo == "datos":
                if (
                    not isinstance(fila.get("indicator"), dict)
                    or fila["indicator"].get("id") != indicador
                ):
                    raise ValueError("Indicador distinto al solicitado.")
                periodo = fila.get("date")
                if not isinstance(periodo, str) or not re.fullmatch(r"[0-9]{4}", periodo):
                    raise ValueError("Se esperaba un periodo anual.")
                if inicio is not None and not inicio <= int(periodo) <= fin:
                    raise ValueError("Periodo fuera del intervalo solicitado.")
                if "value" not in fila:
                    raise ValueError("Falta el valor publicado.")
                valor_decimal(fila["value"])
                identidad = (pais, periodo)
        if identidad in identidades:
            raise ValueError("Identidad duplicada en la respuesta.")
        identidades.add(identidad)
    if tipo != "indicador" and filas and paises_recibidos != set(paises):
        raise ValueError("No se recibieron todos los países solicitados.")
    if tipo == "datos" and inicio is not None and filas:
        esperadas = {(p, str(anio)) for p in paises for anio in range(inicio, fin + 1)}
        if identidades != esperadas:
            raise ValueError("Intervalo incompleto; faltan observaciones o nulos publicados.")


def obtener(
    indicador, *, pais="MEX", inicio=None, fin=None, tipo="datos", almacen=None, **opciones
):
    if not isinstance(indicador, str) or not re.fullmatch(r"[A-Za-z0-9_.]+", indicador):
        raise ValueError("Indicador inválido.")
    if tipo not in {"datos", "indicador", "pais"}:
        raise ValueError("Tipo inválido.")
    if not isinstance(pais, str) or not re.fullmatch(r"[A-Za-z]{2,3}(?:;[A-Za-z]{2,3})*", pais):
        raise ValueError("Use códigos ISO de país separados por punto y coma.")
    paises = pais.upper().split(";")
    if len(paises) != len(set(paises)):
        raise ValueError("País duplicado.")
    if (inicio is None) != (fin is None):
        raise ValueError("Especifique inicio y fin juntos.")
    if inicio is not None and (
        type(inicio) is not int or type(fin) is not int or not 1800 <= inicio <= fin <= 2100
    ):
        raise ValueError("Intervalo anual inválido.")
    ruta = {
        "datos": f"country/{pais}/indicator/{indicador}",
        "indicador": f"indicator/{indicador}",
        "pais": f"country/{pais}",
    }[tipo]
    parametros = {"format": "json", "per_page": 1000}
    if tipo == "datos" and inicio is not None:
        parametros["date"] = f"{inicio}:{fin}"
    url = BASE_URL + "/" + ruta + "?" + urlencode(parametros)

    def validar(contenido):
        _validar(contenido, indicador, paises, inicio, fin, tipo)

    recurso = (almacen or Almacen()).obtener(
        "worldbank:" + url,
        lambda h: solicitar(url, headers=h),
        validar=validar,
        fuente=url,
        **opciones,
    )
    validar(recurso.contenido)
    return recurso


def a_dataframe(contenido: bytes, *, numerico=True) -> pd.DataFrame:
    meta, filas = _pagina(contenido)
    resultado = pd.json_normalize(filas)
    if "value" in resultado:
        resultado["value"] = pd.Series([fila["value"] for fila in filas], dtype=object)
    if "value" in resultado and numerico:
        resultado["valor"] = pd.Series(
            [valor_numerico(v) for v in [fila["value"] for fila in filas]], dtype="Float64"
        )
    resultado.attrs["pagina"] = meta
    return resultado
