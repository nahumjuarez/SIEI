import hashlib
import json
import re

import keyring
import pandas as pd
import requests

from ..storage import Almacen, Descarga
from ..validation import numero_canonico, valor_numerico

BASE_URL = "https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml"
BANCOS = {"BISE", "BIE-BISE"}
CATALOGOS = {
    "CL_INDICATOR",
    "CL_FREQ",
    "CL_UNIT",
    "CL_UNIT_MULT",
    "CL_NOTE",
    "CL_SOURCE",
    "CL_TOPIC",
    "CL_STATUS",
    "CL_GEO_AREA",
}


def _codigo(valor, nombre, patron=r"[0-9]+"):
    valor = str(valor)
    if not re.fullmatch(patron, valor):
        raise ValueError(f"{nombre} inválido.")
    return valor


def _banco(banco):
    if banco not in BANCOS:
        raise ValueError("Banco debe ser BISE o BIE-BISE.")
    return banco


def _datos(contenido):
    try:
        datos = json.loads(contenido)
    except (ValueError, TypeError, UnicodeError):
        raise ValueError("La respuesta no es JSON válido.") from None
    if not isinstance(datos, dict):
        raise ValueError("Se esperaba un objeto JSON.")
    return datos


def _series(contenido):
    series = _datos(contenido).get("Series")
    if not isinstance(series, list) or not series:
        raise ValueError("La respuesta no contiene series estadísticas.")
    for s in series:
        if (
            not isinstance(s, dict)
            or not s.get("INDICADOR")
            or not isinstance(s.get("OBSERVATIONS"), list)
        ):
            raise ValueError("Esquema de serie inesperado.")
        for o in s["OBSERVATIONS"]:
            if not isinstance(o, dict) or not {"TIME_PERIOD", "OBS_VALUE"} <= o.keys():
                raise ValueError("Esquema de observación inesperado.")
    return series


def a_dataframe(contenido, *, numerico=False):
    series = _series(contenido)
    filas = [{"indicador": s["INDICADOR"], **o} for s in series for o in s["OBSERVATIONS"]]
    df = (
        pd.DataFrame(filas)
        if filas
        else pd.DataFrame(columns=["indicador", "TIME_PERIOD", "OBS_VALUE"])
    )
    df["OBS_VALUE"] = pd.Series([fila["OBS_VALUE"] for fila in filas], index=df.index, dtype=object)
    if numerico:
        df["valor"] = pd.Series(
            [valor_numerico(fila["OBS_VALUE"]) for fila in filas], index=df.index, dtype="Float64"
        )
    df.attrs["series"] = [{k: v for k, v in s.items() if k != "OBSERVATIONS"} for s in series]
    return df


def metadatos(contenido):
    return [{k: v for k, v in s.items() if k != "OBSERVATIONS"} for s in _series(contenido)]


def describir(contenido):
    series = _series(contenido)
    estable = []
    for serie in series:
        normalizada = {k: v for k, v in serie.items() if k not in {"LASTUPDATE", "OBSERVATIONS"}}
        observaciones = []
        for observacion in serie["OBSERVATIONS"]:
            copia = dict(observacion)
            try:
                copia["OBS_VALUE"] = numero_canonico(copia["OBS_VALUE"])
            except ValueError:
                pass
            observaciones.append(copia)
        normalizada["OBSERVATIONS"] = sorted(
            observaciones, key=lambda o: json.dumps(o, sort_keys=True)
        )
        estable.append(normalizada)
    estable.sort(key=lambda s: str(s["INDICADOR"]))
    firma = hashlib.sha256(
        json.dumps(estable, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    metodologia = [
        {k: v for k, v in s.items() if k not in {"OBSERVATIONS", "LASTUPDATE"}} for s in series
    ]
    return {
        "firma_estadistica": firma,
        "firma_algoritmo": "inegi.decimal.v2",
        "metodologia": metodologia,
        "actualizacion_publicada": [s.get("LASTUPDATE") for s in series],
    }


def _solicitar(ruta, headers=None):
    try:
        token = keyring.get_password("SIEI", "INEGI")
    except keyring.errors.KeyringError:
        raise RuntimeError("No fue posible acceder al almacén de credenciales.") from None
    if not token:
        raise RuntimeError("No se encontró el token del INEGI.")
    try:
        r = requests.get(
            f"{BASE_URL}/{ruta}/{token}",
            params={"type": "json"},
            headers=headers or {},
            timeout=(10, 30),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise RuntimeError("Error de conexión con INEGI.") from None
    if r.status_code not in (200, 304):
        raise RuntimeError(f"INEGI respondió HTTP {r.status_code}.")
    return Descarga(r.content, r.status_code, r.headers.get("ETag"), r.headers.get("Last-Modified"))


def _solicitar_json(ruta):
    return _solicitar(ruta).contenido


def _ruta(indicador, area, banco):
    return f"INDICATOR/{_codigo(indicador, 'Indicador')}/es/{_codigo(area, 'Área', r'[0-9]{2,10}')}/false/{_banco(banco)}/2.0"


def descargar(indicador, area="00", banco="BISE"):
    contenido = _solicitar_json(_ruta(indicador, area, banco))
    _validar_indicador(contenido, str(indicador), area)
    return contenido


def _validar_indicador(contenido, indicador, area="00"):
    series = _series(contenido)
    if len(series) != 1 or {str(s["INDICADOR"]) for s in series} != {indicador}:
        raise ValueError("El indicador recibido no es el solicitado.")
    for serie in _series(contenido):
        periodos = set()
        for observacion in serie["OBSERVATIONS"]:
            geografia = str(observacion.get("COBER_GEO", ""))
            if not geografia.isascii() or not geografia.isdigit() or int(geografia) != int(area):
                raise ValueError("Geografía recibida distinta de la solicitada o no verificable.")
            periodo = observacion["TIME_PERIOD"]
            if not isinstance(periodo, str) or not periodo or periodo in periodos:
                raise ValueError("Periodo inválido o duplicado.")
            periodos.add(periodo)


def clave(indicador, area="00", banco="BISE"):
    return "inegi:" + _ruta(indicador, area, banco)


def obtener(indicador, area="00", banco="BISE", *, almacen=None, **opciones):
    ruta = _ruta(indicador, area, banco)
    recurso = (almacen or Almacen()).obtener(
        "inegi:" + ruta,
        lambda h: _solicitar(ruta, h),
        validar=lambda b: _validar_indicador(b, str(indicador), area),
        describir=describir,
        fuente=BASE_URL + "/" + ruta,
        **opciones,
    )
    _validar_indicador(recurso.contenido, str(indicador), area)
    return recurso


def _validar_catalogo(contenido, catalogo, identificador="null"):
    d = _datos(contenido)
    if catalogo not in CATALOGOS:
        raise ValueError("Falta un identificador de catálogo documentado.")
    if d.get("id") != catalogo or not isinstance(d.get("CODE"), list) or not d["CODE"]:
        raise ValueError("La respuesta no contiene el catálogo solicitado.")
    if any(not isinstance(r, dict) or not {"value", "Description"} <= r.keys() for r in d["CODE"]):
        raise ValueError("Esquema de catálogo inesperado.")
    ids = [str(r["value"]) for r in d["CODE"]]
    if len(ids) != len(set(ids)) or any(not i.isascii() or not i.isdigit() for i in ids):
        raise ValueError("Identificadores de catálogo inválidos o duplicados.")
    if str(identificador) != "null" and set(ids) != set(str(identificador).split(",")):
        raise ValueError("El catálogo específico no corresponde a los IDs solicitados.")


def _ruta_catalogo(catalogo, identificador, banco):
    if catalogo not in CATALOGOS:
        raise ValueError("Catálogo no documentado.")
    identificador = _codigo(identificador, "Identificador", r"(?:null|[0-9]+(?:,[0-9]+)*)")
    return f"{catalogo}/{identificador}/es/{_banco(banco)}/2.0"


def descargar_catalogo(catalogo="CL_INDICATOR", identificador="null", banco="BISE"):
    contenido = _solicitar_json(_ruta_catalogo(catalogo, identificador, banco))
    _validar_catalogo(contenido, catalogo, identificador)
    return contenido


def obtener_catalogo(
    catalogo="CL_INDICATOR", identificador="null", banco="BISE", *, almacen=None, **opciones
):
    ruta = _ruta_catalogo(catalogo, identificador, banco)
    recurso = (almacen or Almacen()).obtener(
        "inegi:" + ruta,
        lambda h: _solicitar(ruta, h),
        validar=lambda b: _validar_catalogo(b, catalogo, identificador),
        fuente=BASE_URL + "/" + ruta,
        **opciones,
    )
    _validar_catalogo(recurso.contenido, catalogo, identificador)
    return recurso


def catalogo_a_dataframe(contenido):
    d = _datos(contenido)
    _validar_catalogo(contenido, d.get("id"))
    return pd.DataFrame(d["CODE"]).rename(columns={"value": "id", "Description": "descripcion"})


def buscar(texto, *, catalogo, **filtros):
    from ..catalog import buscar

    return buscar(catalogo, texto, proveedor="INEGI", **filtros)
