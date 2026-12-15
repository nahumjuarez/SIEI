"""Banxico IQY observado: HTML mensual de una serie, independiente del canal REST.

HTTP 200 y MIME Excel no acreditan una tabla válida. No consulta credenciales ni
infiere geografía, equivalencias o referencias a partir del parámetro version.
"""

import hashlib
import json
import re
from datetime import date
from html.parser import HTMLParser

import pandas as pd

from ..storage import Almacen, ErrorFuente, solicitar
from ..validation import numero_canonico, valor_decimal, valor_numerico

URL = "https://www.banxico.org.mx/SieInternet/consultasieiqy"
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")
_CAMPOS = {
    "Título",
    "Periodo disponible",
    "Periodicidad",
    "Cifra",
    "Unidad",
    "Base",
    "Aviso",
    "Tipo de información",
}


class _Tablas(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila = []
        self.tablas = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.pila.append({"filas": [], "fila": None, "celda": None})
        elif self.pila:
            tabla = self.pila[-1]
            if tag == "tr":
                if tabla["fila"] is not None:
                    raise ValueError
                tabla["fila"] = []
            elif tag in ("td", "th"):
                if tabla["fila"] is None or tabla["celda"] is not None:
                    raise ValueError
                tabla["celda"] = []
            elif tag == "br" and tabla["celda"] is not None:
                tabla["celda"].append(" ")

    def handle_data(self, data):
        if self.pila and self.pila[-1]["celda"] is not None:
            self.pila[-1]["celda"].append(data)

    def handle_endtag(self, tag):
        if not self.pila:
            return
        tabla = self.pila[-1]
        if tag in ("td", "th") and tabla["celda"] is not None:
            tabla["fila"].append("".join(tabla["celda"]).strip())
            tabla["celda"] = None
        elif tag == "tr":
            if tabla["celda"] is not None:
                raise ValueError
            if tabla["fila"] is not None:
                if any(c.strip() for c in tabla["fila"]):
                    tabla["filas"].append(tabla["fila"])
                tabla["fila"] = None
        elif tag == "table":
            if tabla["fila"] is not None or tabla["celda"] is not None:
                raise ValueError
            self.tablas.append(self.pila.pop()["filas"])


def _texto(texto):
    return " ".join(texto.split())


def _parametros(serie, inicio, fin):
    if not isinstance(serie, str) or not re.fullmatch(r"[A-Z]{2}[0-9]+", serie):
        raise ValueError("Se requiere un identificador explícito de serie Banxico.")
    if (
        any(
            isinstance(y, bool) or not isinstance(y, int) or not 1 <= y <= 9999
            for y in (inicio, fin)
        )
        or inicio > fin
    ):
        raise ValueError("Se requieren años enteros ordenados entre 1 y 9999.")
    return dict(
        series=serie,
        tipoInformacionIQY="1",
        locale="es",
        version="2",
        anoInicial=inicio,
        anoFinal=fin,
    )


def clave(serie, inicio, fin):
    _parametros(serie, inicio, fin)
    return f"banxico:iqy:mensual/{serie}/{inicio}/{fin}/tipo-1-es-v2"


def _mes_publicado(texto):
    m = re.fullmatch(r"([A-Za-z]{3}) ([0-9]{4})", texto)
    if not m or m[1] not in MESES or m[2] == "0000":
        raise ValueError
    return f"{m[2]}-{MESES.index(m[1]) + 1:02d}"


def _meses(desde, hasta):
    yi, mi = map(int, desde.split("-"))
    yf, mf = map(int, hasta.split("-"))
    if desde > hasta:
        return set()
    return {
        f"{y:04d}-{m:02d}"
        for y in range(yi, yf + 1)
        for m in range(1, 13)
        if (y, m) >= (yi, mi) and (y, m) <= (yf, mf)
    }


def _leer(contenido):
    try:
        if not isinstance(contenido, bytes):
            raise ValueError
        parser = _Tablas()
        # Declaración observada ISO-8859-1; los cinco originales son ASCII con entidades.
        parser.feed(contenido.decode("iso-8859-1"))
        parser.close()
        if parser.pila:
            raise ValueError
        candidatas = [
            t for t in parser.tablas if any(len(f) == 2 and _texto(f[0]) == "Fecha" for f in t)
        ]
        if len(candidatas) != 1:
            raise ValueError
        originales, observaciones, periodos = {}, [], set()
        serie, consulta = None, None
        institucion = False
        avisos = []
        for fila in candidatas[0]:
            if serie is None:
                if len(fila) == 1 and _texto(fila[0]) == "Banco de México":
                    if institucion:
                        raise ValueError
                    institucion = True
                    continue
                if len(fila) == 1 and _texto(fila[0]).startswith("Aviso importante:"):
                    aviso = _texto(fila[0])
                    if aviso in avisos:
                        raise ValueError
                    avisos.append(aviso)
                    continue
                if len(fila) == 1 and _texto(fila[0]).startswith("Fecha de consulta:"):
                    if consulta is not None:
                        raise ValueError
                    consulta = _texto(fila[0]).removeprefix("Fecha de consulta:").strip()
                elif len(fila) == 2 and _texto(fila[0]) in _CAMPOS:
                    k = _texto(fila[0])
                    if k in originales:
                        raise ValueError
                    originales[k] = fila[1]
                elif (
                    len(fila) == 2
                    and _texto(fila[0]) == "Fecha"
                    and re.fullmatch(r"[A-Z]{2}[0-9]+", _texto(fila[1]))
                ):
                    serie = _texto(fila[1])
                else:
                    raise ValueError
            else:
                if len(fila) != 2 or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-01", fila[0]):
                    raise ValueError
                periodo = date.fromisoformat(fila[0]).isoformat()[:7]
                if periodo in periodos or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", fila[1]):
                    raise ValueError
                valor_decimal(fila[1], faltantes=())
                periodos.add(periodo)
                observaciones.append(
                    dict(TIME_PERIOD=periodo, PERIODO_ORIGINAL=fila[0], OBS_VALUE=fila[1])
                )
        if (
            set(originales) != _CAMPOS
            or not institucion
            or not serie
            or not consulta
            or not observaciones
        ):
            raise ValueError
        campos = {k: _texto(v) for k, v in originales.items()}
        if any(not v for k, v in campos.items() if k != "Aviso"):
            raise ValueError
        if campos["Periodicidad"] != "Mensual":
            raise ErrorFuente("periodicidad")
        rango = re.fullmatch(
            r"([A-Za-z]{3} [0-9]{4})\s*-\s*([A-Za-z]{3} [0-9]{4})", campos["Periodo disponible"]
        )
        if not rango:
            raise ValueError
        desde, hasta = _mes_publicado(rango[1]), _mes_publicado(rango[2])
        if desde > hasta:
            raise ValueError
        if (
            min(periodos) < desde
            or max(periodos) > hasta
            or periodos != _meses(min(periodos), max(periodos))
        ):
            raise ErrorFuente("cobertura")
        meta = dict(
            avisos_generales=avisos,
            proveedor="BANXICO",
            sistema="SIE",
            serie=serie,
            titulo=campos["Título"],
            frecuencia=campos["Periodicidad"],
            unidad=campos["Unidad"],
            referencia=campos["Base"],
            cifra=campos["Cifra"],
            tipo_informacion=campos["Tipo de información"],
            aviso=campos["Aviso"],
            geografia=None,
            version_nativa=None,
            fecha_consulta=consulta,
            metadatos_originales=originales,
            cobertura_anunciada=dict(desde=desde, hasta=hasta, texto=campos["Periodo disponible"]),
            cobertura_entregada=dict(
                desde=min(periodos), hasta=max(periodos), observaciones=len(observaciones)
            ),
        )
        return meta, sorted(observaciones, key=lambda o: o["TIME_PERIOD"])
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ErrorFuente("respuesta_invalida") from None


def metadatos(contenido):
    """Metadata publicada; no deduce ciudad o genérico del título."""
    return _leer(contenido)[0]


def validar(contenido, *, serie, inicio, fin, completo=True):
    parametros = _parametros(serie, inicio, fin)
    if not isinstance(completo, bool):
        raise ValueError("completo debe ser booleano.")
    meta, observaciones = _leer(contenido)
    if meta["serie"] != serie:
        raise ErrorFuente("serie")
    solicitada = dict(desde=f"{inicio:04d}-01", hasta=f"{fin:04d}-12")
    grid = _meses(solicitada["desde"], solicitada["hasta"])
    publicada = meta["cobertura_anunciada"]
    esperada = grid if completo else grid & _meses(publicada["desde"], publicada["hasta"])
    entregados = {o["TIME_PERIOD"] for o in observaciones}
    if not esperada or entregados != esperada:
        raise ErrorFuente("cobertura")
    return dict(
        meta,
        cobertura_solicitada=solicitada,
        cobertura_completa=entregados == grid,
        consulta=dict(canal="IQY", parametros=parametros),
    )


def describir(contenido):
    """Firma v1 sobre metadata relevante y Decimal; conserva originales por separado."""
    meta, observaciones = _leer(contenido)
    metodologia = {
        k: v for k, v in meta.items() if k not in ("fecha_consulta", "metadatos_originales")
    }
    canonico = dict(
        metadatos=metodologia,
        observaciones=[
            dict(
                TIME_PERIOD=o["TIME_PERIOD"],
                OBS_VALUE=numero_canonico(o["OBS_VALUE"], faltantes=()),
            )
            for o in observaciones
        ],
    )
    firma = hashlib.sha256(
        json.dumps(
            canonico, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()
    return dict(
        firma_estadistica=firma,
        firma_algoritmo="banxico.iqy.mensual.decimal.v1",
        metodologia=metodologia,
    )


def obtener(serie, *, inicio, fin, completo=True, almacen=None, **opciones):
    parametros = _parametros(serie, inicio, fin)
    if not isinstance(completo, bool):
        raise ValueError("completo debe ser booleano.")

    def comprobar(raw):
        return validar(raw, serie=serie, inicio=inicio, fin=fin, completo=completo)

    recurso = (almacen or Almacen()).obtener(
        clave(serie, inicio, fin),
        lambda h: solicitar(URL, headers=h, params=parametros),
        validar=comprobar,
        describir=describir,
        fuente=URL,
        **opciones,
    )
    comprobar(recurso.contenido)
    return recurso


def a_dataframe(contenido, *, numerico=False):
    """Texto publicado y periodo original; Float64 es una conversión optativa."""
    meta, observaciones = _leer(contenido)
    df = pd.DataFrame([dict(indicador=meta["serie"], **o) for o in observaciones])
    df["OBS_VALUE"] = pd.Series([o["OBS_VALUE"] for o in observaciones], dtype=object)
    if numerico:
        df["valor"] = pd.Series(
            [valor_numerico(o["OBS_VALUE"], faltantes=()) for o in observaciones], dtype="Float64"
        )
    df.attrs["serie"] = meta
    return df
