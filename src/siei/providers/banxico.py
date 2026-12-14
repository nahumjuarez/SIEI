import json
import re
from datetime import date, datetime

import keyring
import pandas as pd

from ..storage import Almacen, solicitar
from ..validation import valor_decimal, valor_numerico

BASE_URL = "https://www.banxico.org.mx/SieAPIRest/service/v1/series"


def _series(contenido: bytes) -> list[dict]:
    try:
        series = json.loads(contenido)["bmx"]["series"]
        if not isinstance(series, list) or not series:
            raise ValueError
        if any(not isinstance(s, dict) or not s.get("idSerie") for s in series):
            raise ValueError
        ids = [s["idSerie"] for s in series]
        if len(ids) != len(set(ids)):
            raise ValueError
        return series
    except (ValueError, TypeError, KeyError):
        raise ValueError("Respuesta Banxico inesperada.") from None


def _ruta(serie, inicio, fin, metadata):
    if not isinstance(serie, str) or not re.fullmatch(r"[A-Z]{2}[0-9]+", serie):
        raise ValueError("ID de serie inválido.")
    if (inicio is None) != (fin is None):
        raise ValueError("Especifique inicio y fin juntos.")
    if inicio is not None:
        if date.fromisoformat(inicio) > date.fromisoformat(fin):
            raise ValueError("Intervalo invertido.")
        if metadata:
            raise ValueError("Los metadatos no admiten intervalo.")
    return (
        serie if metadata else serie + "/datos" + (f"/{inicio}/{fin}" if inicio is not None else "")
    )


def _adquirir(ruta, headers):
    try:
        token = keyring.get_password("SIEI", "BANXICO")
    except keyring.errors.KeyringError:
        raise RuntimeError("No fue posible acceder a credenciales.") from None
    if not token:
        raise RuntimeError("No se encontró el token de Banxico.")
    return solicitar(
        BASE_URL + "/" + ruta, headers={**headers, "Bmx-Token": token, "Accept": "application/json"}
    )


def _observaciones(serie: dict, inicio=None, fin=None) -> list[dict]:
    observaciones = serie.get("datos")
    if not isinstance(observaciones, list):
        raise ValueError("Faltan datos de Banxico.")
    fechas = set()
    for observacion in observaciones:
        if not isinstance(observacion, dict) or not {"fecha", "dato"} <= observacion.keys():
            raise ValueError("Observaciones inesperadas.")
        try:
            fecha = datetime.strptime(observacion["fecha"], "%d/%m/%Y").date()
        except (ValueError, TypeError):
            raise ValueError("Fecha Banxico inválida.") from None
        if fecha in fechas:
            raise ValueError("Fecha duplicada.")
        if inicio is not None and not date.fromisoformat(inicio) <= fecha <= date.fromisoformat(
            fin
        ):
            raise ValueError("Observación fuera del intervalo solicitado.")
        fechas.add(fecha)
        valor_decimal(observacion["dato"], faltantes=(None, "", "N/E"), miles=True)
    return observaciones


def _validar(contenido, serie, metadata, inicio=None, fin=None):
    series = _series(contenido)
    if {s["idSerie"] for s in series} != {serie}:
        raise ValueError("Serie distinta a la solicitada.")
    if not metadata:
        for s in series:
            _observaciones(s, inicio, fin)


def obtener(serie, *, inicio=None, fin=None, metadatos=False, almacen=None, **opciones):
    ruta = _ruta(serie, inicio, fin, metadatos)

    def validar(contenido):
        _validar(contenido, serie, metadatos, inicio, fin)

    recurso = (almacen or Almacen()).obtener(
        "banxico:" + ruta,
        lambda h: _adquirir(ruta, h),
        validar=validar,
        fuente=BASE_URL + "/" + ruta,
        **opciones,
    )
    validar(recurso.contenido)
    return recurso


def a_dataframe(contenido: bytes, *, numerico=True) -> pd.DataFrame:
    series = _series(contenido)
    filas = [{"indicador": s["idSerie"], **o} for s in series for o in _observaciones(s)]
    resultado = pd.DataFrame(filas, columns=["indicador", "fecha", "dato"])
    resultado["dato"] = pd.Series([fila["dato"] for fila in filas], dtype=object)
    if numerico:
        resultado["valor"] = pd.Series(
            [
                valor_numerico(v, faltantes=(None, "", "N/E"), miles=True)
                for v in [fila["dato"] for fila in filas]
            ],
            dtype="Float64",
        )
    resultado.attrs["series"] = [{k: v for k, v in s.items() if k != "datos"} for s in series]
    return resultado
