"""Exportación oficial INPC por serie ciudad–genérico, referencia 2Q diciembre2010.

No es la API del Banco de Indicadores ni precios promedio monetarios. El proveedor
reproduce el formulario CSV observado en Estructura.aspx?idEstructura=112.
"""

import csv
import hashlib
import io
import json
import re
from html.parser import HTMLParser

import pandas as pd
import requests

from ..storage import Almacen, Descarga, ErrorFuente
from ..validation import numero_canonico, valor_decimal, valor_numerico

PAGINA = "https://www.inegi.org.mx/app/indicesdeprecios/Estructura.aspx?idEstructura=112"
EXPORTACION = "https://www.inegi.org.mx/app/indicesdeprecios/Exportacion.aspx?INPtipoExporta=CSV"
BASE = "Índice base segunda quincena de diciembre 2010 = 100"
TITULO = (
    "Índice nacional de precios al consumidor. Base segunda quincena de diciembre "
    "2010=100 (mensual), Por ciudad, "
)
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")


def _periodo(texto):
    m = re.fullmatch(r"([A-Za-z]{3}) ([0-9]{4})", texto)
    if not m or m[1] not in MESES or m[2] == "0000":
        raise ErrorFuente("periodicidad")
    return f"{m[2]}-{MESES.index(m[1]) + 1:02d}"


def _parametros(serie, inicio, fin):
    if not isinstance(serie, str) or not re.fullmatch(r"[0-9]+", serie):
        raise ValueError("Se requiere un ID numérico de serie previamente verificado.")
    if any(
        isinstance(y, bool) or not isinstance(y, int) or not 1 <= y <= 9999 for y in (inicio, fin)
    ):
        raise ValueError("inicio y fin son años enteros explícitos.")
    if inicio > fin:
        raise ValueError("Intervalo invertido.")
    return {
        "idEstructura": "112",
        "cvEstructura": "112",
        "cuadro": "112",
        "_series": f"e|{serie},",
        "_formato": "CSV",
        "_anioI": str(inicio),
        "_anioF": str(fin),
        "_meta": "1",
        "_tipo": "Niveles",
        "_info": "Índices",
        "_orient": "vertical",
        "esquema": "0",
        "pf": "inp",
        "st": "",
    }


def clave(serie, inicio, fin):
    """Una consulta anual exacta, sin credenciales ni fecha implícita."""
    _parametros(serie, inicio, fin)
    return f"inpc:2010:csv:{serie}/{inicio}/{fin}/niveles-meta-v1"


def _columnas(contenido):
    try:
        texto = contenido.decode("utf-8-sig" if contenido.startswith(b"\xef\xbb\xbf") else "cp1252")
        filas = [
            r
            for r in csv.reader(io.StringIO(texto, newline=""), strict=True)
            if any(c.strip() for c in r)
        ]
        cabeceras = [r for r in filas if r[0] == "Fecha"]
        if len(cabeceras) != 1 or len(cabeceras[0]) < 2:
            raise ValueError
        ids = cabeceras[0][1:]
        if len(set(ids)) != len(ids) or any(not re.fullmatch(r"[0-9]+", x) for x in ids):
            raise ValueError
        return filas, ids
    except (ValueError, UnicodeError, csv.Error, TypeError, AttributeError):
        raise ErrorFuente("respuesta_invalida") from None


def _leer(contenido, serie=None, generico=None):
    filas_lote, ids = _columnas(contenido)
    if len(ids) > 1:
        if serie is None or serie not in ids:
            raise ErrorFuente("serie")
        columna = ids.index(serie) + 1
        salida = io.StringIO(newline="")
        escritor = csv.writer(salida)
        for fila in filas_lote:
            if fila[0] == "Instituto Nacional de Estadística y Geografía" or fila[0].startswith(
                "Fecha de consulta: "
            ):
                escritor.writerow(fila[:2])
            else:
                if len(fila) != len(ids) + 1:
                    raise ErrorFuente("respuesta_invalida")
                escritor.writerow([fila[0], fila[columna]])
        contenido = salida.getvalue().encode("utf-8-sig")
    elif serie is not None and ids != [serie]:
        raise ErrorFuente("serie")
    try:
        if not isinstance(contenido, bytes):
            raise ValueError
        texto = contenido.decode("utf-8-sig" if contenido.startswith(b"\xef\xbb\xbf") else "cp1252")
        filas = [
            r
            for r in csv.reader(io.StringIO(texto, newline=""), strict=True)
            if any(c.strip() for c in r)
        ]
        if not filas or filas[0][0] != "Instituto Nacional de Estadística y Geografía":
            raise ValueError
        campos = (
            "Título",
            "Periodo disponible",
            "Periodicidad",
            "Cifra",
            "Unidad",
            "Base",
            "Aviso",
            "Tipo de información",
        )
        meta, observaciones, visto, sid, consulta = {}, [], set(), None, None
        for fila in filas[1:]:
            if sid is None:
                if (len(fila) == 1 or len(fila) == 2 and not fila[1]) and fila[0].startswith(
                    "Fecha de consulta: "
                ):
                    if consulta is not None:
                        raise ValueError
                    consulta = fila[0].removeprefix("Fecha de consulta: ")
                elif len(fila) == 2 and fila[0] in campos and fila[0] not in meta:
                    meta[fila[0]] = fila[1]
                elif len(fila) == 2 and fila[0] == "Fecha" and re.fullmatch(r"[0-9]+", fila[1]):
                    sid = fila[1]
                else:
                    raise ValueError
            else:
                if len(fila) != 2:
                    raise ValueError
                periodo = _periodo(fila[0])
                if periodo in visto:
                    raise ValueError
                visto.add(periodo)
                valor = valor_decimal(fila[1], faltantes=("", "N/E", "ND", "N/D", "NA"))
                if valor is not None and valor <= 0:
                    raise ValueError
                observaciones.append({"TIME_PERIOD": periodo, "OBS_VALUE": fila[1]})
        if set(meta) != set(campos) or not sid or not consulta or not observaciones:
            raise ValueError
    except (UnicodeError, csv.Error, ValueError, TypeError, KeyError):
        raise ErrorFuente("respuesta_invalida") from None
    if meta["Periodicidad"] != "Mensual":
        raise ErrorFuente("periodicidad")
    if (
        meta["Cifra"] != "Índices"
        or meta["Tipo de información"] != "Índices"
        or meta["Unidad"] != "Sin Unidad"
    ):
        raise ErrorFuente("respuesta_invalida")
    if meta["Base"] != BASE:
        raise ErrorFuente("referencia")
    if not meta["Título"].startswith(TITULO):
        raise ErrorFuente("geografia")
    ciudad, separador, ruta = meta["Título"][len(TITULO) :].partition(", Por objeto del gasto, ")
    if not ciudad or not separador or ", " not in ruta:
        raise ErrorFuente("geografia")
    # Las comas separan tanto niveles como partes de nombres: no inferir el genérico.
    if generico is not None and (
        not isinstance(generico, str)
        or not generico.strip()
        or generico != generico.strip()
        or not ruta.endswith(", " + generico)
    ):
        raise ErrorFuente("generico")
    cobertura = re.fullmatch(
        r"([A-Za-z]{3} [0-9]{4})-([A-Za-z]{3} [0-9]{4})", meta["Periodo disponible"]
    )
    if not cobertura:
        raise ErrorFuente("respuesta_invalida")
    metadata = {
        "serie": sid,
        "generico": generico,
        "generico_verificado": generico is not None,
        "ciudad": ciudad,
        "frecuencia": "Mensual",
        "unidad": meta["Unidad"],
        "base": meta["Base"],
        "titulo": meta["Título"],
        "ruta": ruta,
        "desde_publicado": _periodo(cobertura[1]),
        "hasta_publicado": _periodo(cobertura[2]),
        "fecha_consulta": consulta,
        "aviso": meta["Aviso"],
    }
    return metadata, sorted(observaciones, key=lambda o: o["TIME_PERIOD"])


def metadatos(contenido, *, serie=None, generico=None):
    """Conserva título/ruta; sin nombre esperado, generico es None y no verificado."""
    return _leer(contenido, serie, generico)[0]


def validar(contenido, *, serie, generico, ciudad, inicio, fin, completo=True):
    """Exige identidad literal y todos los meses de los años solicitados, sin imputar."""
    _parametros(serie, inicio, fin)
    for v in (generico, ciudad):
        if not isinstance(v, str) or not v.strip() or v != v.strip():
            raise ValueError("Genérico y ciudad deben ser nombres oficiales exactos revisados.")
    if not isinstance(completo, bool):
        raise ValueError("completo debe ser booleano.")
    meta, observaciones = _leer(contenido, serie, generico)
    for campo, esperado, codigo in (
        ("serie", serie, "serie"),
        ("generico", generico, "generico"),
        ("ciudad", ciudad, "geografia"),
    ):
        if meta[campo] != esperado:
            raise ErrorFuente(codigo)
    periodos = {f"{y:04d}-{m:02d}" for y in range(inicio, fin + 1) for m in range(1, 13)}
    if (
        {o["TIME_PERIOD"] for o in observaciones} != periodos
        or completo
        and any(
            valor_decimal(o["OBS_VALUE"], faltantes=("", "N/E", "ND", "N/D", "NA")) is None
            for o in observaciones
        )
    ):
        raise ErrorFuente("cobertura")
    if meta["desde_publicado"] > min(periodos) or meta["hasta_publicado"] < max(periodos):
        raise ErrorFuente("cobertura")
    return meta


def _adquirir(serie, inicio, fin, headers):
    try:
        r = requests.post(
            EXPORTACION,
            data=_parametros(serie, inicio, fin),
            headers=headers,
            timeout=(10, 60),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise ErrorFuente("conexion") from None
    if r.status_code not in (200, 304):
        raise ErrorFuente("http", http=r.status_code)
    return Descarga(r.content, r.status_code, r.headers.get("ETag"), r.headers.get("Last-Modified"))


def _describir_serie(contenido, serie=None, generico=None):
    """Firma de datos/metadata; excluye solo fecha de consulta, preservada en bytes."""
    meta, observaciones = _leer(contenido, serie, generico)
    metodologia = {k: v for k, v in meta.items() if k != "fecha_consulta"}
    canonico = {
        "metadatos": metodologia,
        "observaciones": [
            {
                **o,
                "OBS_VALUE": numero_canonico(
                    o["OBS_VALUE"], faltantes=("", "N/E", "ND", "N/D", "NA")
                ),
            }
            for o in observaciones
        ],
    }
    firma = hashlib.sha256(
        json.dumps(canonico, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return {
        "firma_estadistica": firma,
        "firma_algoritmo": "inpc.csv.decimal.v2",
        "metodologia": metodologia,
    }


def describir(contenido, *, genericos=None):
    """Descriptor v2; genericos es un dict ID→nombre completo para todas las columnas.

    Sin contexto conserva la incertidumbre; nunca migra manifiestos existentes.
    """
    ids = _columnas(contenido)[1]
    if genericos is not None and (
        not isinstance(genericos, dict)
        or set(genericos) != set(ids)
        or any(
            not isinstance(n, str) or not n.strip() or n != n.strip() for n in genericos.values()
        )
    ):
        raise ValueError("Se requieren nombres completos para todos los IDs del CSV.")
    nombres = genericos if genericos is not None else dict.fromkeys(ids)
    if len(ids) == 1:
        return _describir_serie(contenido, ids[0], nombres[ids[0]])
    firmas = {sid: _describir_serie(contenido, sid, nombres[sid]) for sid in sorted(ids)}
    return dict(
        firma_estadistica=hashlib.sha256(json.dumps(firmas, sort_keys=True).encode()).hexdigest(),
        firma_algoritmo="inpc.csv.lote.decimal.v2",
        metodologia={sid: f["metodologia"] for sid, f in firmas.items()},
    )


def obtener(serie, *, generico, ciudad, inicio, fin, almacen=None, **opciones):
    """Exporta una serie por años completos; conserva CSV exacto mediante Almacen.

    Los nombres esperados son controles de identidad, no un buscador textual de IDs.
    Las opciones de TTL/actualización/sin_conexion son las del almacén existente.
    """
    consulta = clave(serie, inicio, fin)
    for v in (generico, ciudad):
        if not isinstance(v, str) or not v.strip() or v != v.strip():
            raise ValueError("Genérico y ciudad deben ser nombres oficiales exactos revisados.")

    def comprobar(contenido):
        return validar(
            contenido, serie=serie, generico=generico, ciudad=ciudad, inicio=inicio, fin=fin
        )

    recurso = (almacen or Almacen()).obtener(
        consulta,
        lambda h: _adquirir(serie, inicio, fin, h),
        validar=comprobar,
        describir=lambda b: describir(b, genericos={serie: generico}),
        fuente=EXPORTACION,
        **opciones,
    )
    comprobar(recurso.contenido)
    return recurso


def a_dataframe(contenido, *, numerico=True, serie=None, generico=None):
    """Valor original en OBS_VALUE; valor numérico derivado opcional, sin reexpresar."""
    meta, observaciones = _leer(contenido, serie, generico)
    df = pd.DataFrame([{"indicador": meta["serie"], **o} for o in observaciones])
    df["OBS_VALUE"] = pd.Series([o["OBS_VALUE"] for o in observaciones], dtype=object)
    if numerico:
        df["valor"] = pd.Series(
            [
                valor_numerico(o["OBS_VALUE"], faltantes=("", "N/E", "ND", "N/D", "NA"))
                for o in observaciones
            ],
            dtype="Float64",
        )
    df.attrs["serie"] = meta
    return df


ARBOL = "https://www.inegi.org.mx/app/indicesdeprecios/servicios/ArbolAjaxInteraccion.asmx/ObtieneNodosV2"


class _Nodos(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.filas = []
        self.actual = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr" and "data-id" in a:
            self.actual = dict(
                nodo=a["data-id"],
                nivel=int(a["data-arbolnivel"]),
                nombre=a["data-title"],
                serie=None,
            )
            self.filas.append(self.actual)
        if self.actual is not None:
            if tag == "input" and a.get("id", "").startswith("CBox_Serie_"):
                self.actual["serie"] = a["id"].removeprefix("CBox_Serie_")
            llamada = a.get("onclick", "")
            if "goCalculadora(" in llamada:
                v = re.findall(r"'([^']*)'", llamada)
                if len(v) >= 9:
                    self.actual.update(
                        desde_publicado=_periodo(v[1]),
                        hasta_publicado=_periodo(v[2]),
                        referencia=v[6],
                        frecuencia=v[7],
                    )

    def handle_endtag(self, tag):
        if tag == "tr":
            self.actual = None


def nodos_catalogo(contenido):
    """Lee nodos y series explícitos del árbol oficial; no infiere identificadores."""
    try:
        html = json.loads(contenido)["d"]
        if not isinstance(html, str) or not html.strip():
            raise ValueError
        parser = _Nodos()
        parser.feed(html)
        if not parser.filas or len({r["nodo"] for r in parser.filas}) != len(parser.filas):
            raise ValueError
        ruta = []
        for f in parser.filas:
            if not re.fullmatch(r"[0-9]+", f["nodo"]):
                raise ValueError
            while ruta and ruta[-1]["nivel"] >= f["nivel"]:
                ruta.pop()
            f["padre"] = ruta[-1]["nodo"] if ruta else None
            f["ruta"] = [r["nombre"] for r in ruta] + [f["nombre"]]
            ruta.append(f)
        padres = {f["padre"] for f in parser.filas}
        for f in parser.filas:
            f["hoja"] = f["nodo"] not in padres
        return parser.filas
    except (ValueError, TypeError, KeyError, UnicodeError, IndexError):
        raise ErrorFuente("respuesta_invalida") from None


def catalogo(nodo, *, nivel, expandir=False, almacen=None, **opciones):
    """Consulta un nodo previamente observado; expandir usa el botón Desplegar oficial.

    El nivel es el siguiente nivel mostrado por el árbol. Conserva JSON exacto en
    el mismo almacén que las observaciones. No aprueba equivalencias de productos.
    """
    if (
        not isinstance(nodo, str)
        or not re.fullmatch(r"[0-9]+", nodo)
        or isinstance(nivel, bool)
        or not isinstance(nivel, int)
        or not 0 <= nivel <= 30
        or not isinstance(expandir, bool)
    ):
        raise ValueError("Nodo, nivel o despliegue inválidos.")
    cuerpo = dict(
        sigNivel=nivel,
        idNodo=nodo,
        esquemaBD="",
        paramfuente="0|CargaInicial",
        paramEstructura="112",
        notas=[],
        open=expandir,
    )

    def adquirir(headers):
        try:
            r = requests.post(
                ARBOL, json=cuerpo, headers=headers, timeout=(10, 60), allow_redirects=False
            )
        except requests.RequestException:
            raise ErrorFuente("conexion") from None
        if r.status_code not in (200, 304):
            raise ErrorFuente("http", http=r.status_code)
        return Descarga(
            r.content, r.status_code, r.headers.get("ETag"), r.headers.get("Last-Modified")
        )

    def comprobar(b):
        filas = nodos_catalogo(b)
        if any(not f["nodo"].startswith(nodo) for f in filas):
            raise ErrorFuente("respuesta_invalida")

    clave_catalogo = f"inpc:catalogo:112/{nodo}/{nivel}/{int(expandir)}/v1"
    recurso = (almacen or Almacen()).obtener(
        clave_catalogo, adquirir, validar=comprobar, fuente=ARBOL, **opciones
    )
    comprobar(recurso.contenido)
    return recurso


def clave_lote(series, inicio, fin):
    ids = sorted(series)
    if not 1 <= len(ids) <= 50 or len(set(ids)) != len(ids):
        raise ValueError("Un lote requiere de 1 a 50 identificadores únicos.")
    for sid in ids:
        _parametros(sid, inicio, fin)
    return f"inpc:2010:csv-lote/{','.join(ids)}/{inicio}/{fin}/niveles-meta-v1"


def obtener_lote(fichas, *, inicio, fin, almacen=None, completo=True, **opciones):
    """Exporta hasta50 series observadas en catálogo; guarda un CSV original único.

    Cada ficha exige serie, generico y ciudad oficiales. Se valida la totalidad
    del lote antes de publicarlo; no se omiten columnas o meses problemáticos.
    """
    if not isinstance(completo, bool):
        raise ValueError("completo debe ser booleano.")
    fichas = sorted(list(fichas), key=lambda f: f["serie"])
    ids = [f["serie"] for f in fichas]
    consulta = clave_lote(ids, inicio, fin)
    for f in fichas:
        for campo in ("generico", "ciudad"):
            if (
                not isinstance(f.get(campo), str)
                or not f[campo].strip()
                or f[campo].strip() != f[campo]
            ):
                raise ValueError("Ficha de identidad incompleta.")

    def comprobar(b):
        if set(_columnas(b)[1]) != set(ids):
            raise ErrorFuente("serie")
        for f in fichas:
            validar(
                b,
                **{k: f[k] for k in ("serie", "generico", "ciudad")},
                inicio=inicio,
                fin=fin,
                completo=completo,
            )

    def adquirir(headers):
        cuerpo = _parametros(ids[0], inicio, fin)
        cuerpo["_series"] = "e|" + ",".join(ids) + ","
        try:
            r = requests.post(
                EXPORTACION, data=cuerpo, headers=headers, timeout=(10, 60), allow_redirects=False
            )
        except requests.RequestException:
            raise ErrorFuente("conexion") from None
        if r.status_code not in (200, 304):
            raise ErrorFuente("http", http=r.status_code)
        return Descarga(
            r.content, r.status_code, r.headers.get("ETag"), r.headers.get("Last-Modified")
        )

    r = (almacen or Almacen()).obtener(
        consulta,
        adquirir,
        validar=comprobar,
        describir=lambda b: describir(b, genericos={f["serie"]: f["generico"] for f in fichas}),
        fuente=EXPORTACION,
        **opciones,
    )
    comprobar(r.contenido)
    return r
