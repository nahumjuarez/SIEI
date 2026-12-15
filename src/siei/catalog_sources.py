"""Normalizadores puros y acotados de fuentes de descubrimiento archivadas.

No adquieren datos ni certifican exhaustividad histórica. Una procedencia declarada
se contrasta con los bytes; normalizar_recurso añade verificación en el almacén.
"""

import copy
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser

from .providers import inegi, inpc

VERSION_NORMALIZADOR = "catalogo.fuentes.v1"
CAMPOS = ("frecuencia", "unidad", "base", "geografia", "estado_publicacion")


def _procedencia(contenido, procedencia):
    if not isinstance(contenido, bytes) or not isinstance(procedencia, dict):
        raise ValueError("Se requieren bytes y procedencia explícita.")
    p = copy.deepcopy(procedencia)
    if (
        not isinstance(p.get("clave"), str)
        or not p["clave"]
        or not isinstance(p.get("version"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", p["version"])
        or p.get("sha256") != hashlib.sha256(contenido).hexdigest()
    ):
        raise ValueError("Procedencia incompatible con el original.")
    try:
        fecha = datetime.fromisoformat(p["adquirido"])
        if fecha.utcoffset() is None:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("Fecha de procedencia inválida.") from None
    # Este normalizador solo comprueba consistencia; el wrapper verifica el historial.
    p["verificada_en_almacen"] = False
    return p


def _registro(
    proveedor,
    sistema,
    sid,
    descripcion,
    original,
    p,
    *,
    banco=None,
    contextos=None,
    campos=None,
    cobertura=None,
    localizador=None,
):
    if (
        not isinstance(sid, str)
        or not sid
        or not isinstance(descripcion, str)
        or not descripcion.strip()
    ):
        raise ValueError("Identidad o descripción ausente.")
    valores = dict.fromkeys(CAMPOS)
    valores.update(campos or {})
    evidencia = {
        k: {"estado": "desconocido"}
        if v is None
        else {
            "estado": "verificado",
            "procedencia": copy.deepcopy(p),
            "localizador": (localizador or {}).get(k, k),
        }
        for k, v in {"descripcion": descripcion, **valores}.items()
    }
    evidencia["id"] = {
        "estado": "verificado",
        "procedencia": copy.deepcopy(p),
        "localizador": (localizador or {}).get("id", "id"),
    }
    evidencia["metadatos_originales"] = {
        "estado": "documentado",
        "fuentes": [
            {
                "original_sha256": hashlib.sha256(
                    json.dumps(
                        original, sort_keys=True, ensure_ascii=False, allow_nan=False
                    ).encode()
                ).hexdigest(),
                "procedencia": copy.deepcopy(p),
            }
        ],
    }
    evidencia["cobertura_anunciada"] = (
        {"estado": "desconocido"}
        if cobertura is None
        else {
            "estado": "verificado",
            "procedencia": copy.deepcopy(p),
            "localizador": "desde_publicado/hasta_publicado",
        }
    )
    return {
        "proveedor": proveedor,
        "sistema": sistema,
        "id": sid,
        "banco": banco,
        "descripcion": descripcion,
        "contextos": copy.deepcopy(contextos or []),
        "metadatos_originales": [copy.deepcopy(original)],
        "normalizados": copy.deepcopy(valores),
        **valores,
        "cobertura": {"anunciada": copy.deepcopy(cobertura), "efectiva": None},
        "evidencia": evidencia,
        "procedencia": [copy.deepcopy(p)],
        "normalizador": VERSION_NORMALIZADOR,
        "verificacion": "documental",
        "vigencia_documentada": None,
        "version_nativa": None,
        "observado_en": None,
    }


def normalizar_inegi(contenido, *, banco, procedencia):
    """Catálogo CL_INDICATOR; banco conserva su semántica y espacio de IDs."""
    p = _procedencia(contenido, procedencia)
    inegi._banco(banco)
    tabla = inegi.catalogo_a_dataframe(contenido)
    documento = json.loads(contenido)
    if documento["id"] != "CL_INDICATOR":
        raise ValueError("Se requiere el catálogo de indicadores, no códigos auxiliares.")
    original = documento["CODE"]
    return [
        _registro(
            "INEGI",
            banco,
            str(f["id"]),
            f["descripcion"],
            original[i],
            p,
            banco=banco,
            localizador={"id": f"CODE[{i}].value", "descripcion": f"CODE[{i}].Description"},
        )
        for i, f in enumerate(tabla.to_dict("records"))
    ]


def normalizar_inpc(contenido, *, procedencia):
    """Nodos explícitos de estructura112; una hoja sin ID no se vuelve una serie."""
    p = _procedencia(contenido, procedencia)
    salida = []
    for fila in inpc.nodos_catalogo(contenido):
        sid = fila.get("serie")
        if sid is None:
            continue
        if not re.fullmatch(r"[0-9]+", sid):
            raise ValueError("ID INPC inválido.")
        cobertura = None
        if fila.get("desde_publicado") and fila.get("hasta_publicado"):
            cobertura = {"desde": fila["desde_publicado"], "hasta": fila["hasta_publicado"]}
        salida.append(
            _registro(
                "INEGI",
                "INPC:112",
                sid,
                fila["nombre"],
                fila,
                p,
                contextos=[
                    {"nodo": fila["nodo"], "ruta": " > ".join(fila["ruta"]), "geografia": None}
                ],
                campos={"frecuencia": fila.get("frecuencia"), "base": fila.get("referencia")},
                cobertura=cobertura,
                localizador={
                    "id": "input.CBox_Serie_",
                    "descripcion": "data-title",
                    "frecuencia": "goCalculadora:frecuencia",
                    "base": "goCalculadora:referencia",
                },
            )
        )
    return salida


def normalizar_banxico_rest(contenido, *, procedencia):
    """Lista REST de IDs/títulos; no atribuye metadata individual no acreditada."""
    p = _procedencia(contenido, procedencia)
    try:
        filas = json.loads(contenido)["bmx"]["series"]
        if not isinstance(filas, list) or not filas:
            raise ValueError
        salida = []
        for i, f in enumerate(filas):
            if not re.fullmatch(r"[A-Z]{2}[0-9]+", f["idSerie"]):
                raise ValueError
            salida.append(
                _registro(
                    "BANXICO",
                    "SIE",
                    f["idSerie"],
                    f["titulo"],
                    f,
                    p,
                    localizador={
                        "id": f"bmx.series[{i}].idSerie",
                        "descripcion": f"bmx.series[{i}].titulo",
                    },
                )
            )
        return salida
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError("Catálogo REST Banxico incompatible.") from None


class _Directorio(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels = {}
        self.actual = None
        self.inputs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "label" and a.get("for"):
            self.actual = a["for"]
            self.labels.setdefault(self.actual, [])
        if tag == "input" and a.get("name") == "series":
            self.inputs.append(a)

    def handle_data(self, data):
        if self.actual is not None:
            self.labels[self.actual].append(data)

    def handle_endtag(self, tag):
        if tag == "label":
            self.actual = None


def normalizar_banxico_directorio(contenido, *, procedencia, cuadro=None):
    """Controles input/label archivados: conserva nodos sin heredar encabezados.

    El ID, nombre y contexto se leen de campos explícitos. Metadata global del
    cuadro no acredita frecuencia, geografía o referencia de cada serie.
    """
    p = _procedencia(contenido, procedencia)
    if cuadro is not None and (
        not isinstance(cuadro, str) or not re.fullmatch(r"[A-Z]+[0-9]+", cuadro)
    ):
        raise ValueError("Cuadro inválido.")
    parser = _Directorio()
    parser.feed(contenido.decode("iso-8859-1"))
    salida = []
    for a in parser.inputs:
        sid, nodo = a.get("value"), a.get("id")
        if not isinstance(sid, str) or not re.fullmatch(r"[A-Z]{2}[0-9]+", sid) or not nodo:
            raise ValueError("ID o nodo Banxico inválido.")
        etiqueta = " ".join(" ".join(parser.labels.get(nodo, [])).split())
        if not etiqueta.startswith("Seleccionar serie "):
            raise ValueError("Etiqueta de serie no verificable.")
        nombre = etiqueta.removeprefix("Seleccionar serie ")
        salida.append(
            _registro(
                "BANXICO",
                "SIE",
                sid,
                nombre,
                {"input": a, "label": etiqueta},
                p,
                contextos=[{"nodo": nodo, "cuadro": cuadro, "ruta": None, "geografia": None}],
                localizador={"id": f"input[id={nodo}].value", "descripcion": f"label[for={nodo}]"},
            )
        )
    if not salida:
        raise ValueError("Directorio sin identificadores explícitos.")
    return salida


def normalizar_recurso(recurso, *, almacen, fuente, **contexto):
    """Verifica la referencia en Almacen antes de aplicar un normalizador puro."""
    funciones = {
        "inegi": normalizar_inegi,
        "inpc": normalizar_inpc,
        "banxico_rest": normalizar_banxico_rest,
        "banxico_directorio": normalizar_banxico_directorio,
    }
    if fuente not in funciones:
        raise ValueError("Normalizador desconocido.")
    registro = almacen.validar_recurso(recurso)
    p = {k: registro.get(k) for k in ("clave", "sha256", "version", "adquirido")}
    filas = funciones[fuente](recurso.contenido, procedencia=p, **contexto)
    for fila in filas:
        for procedencia in fila["procedencia"]:
            procedencia["verificada_en_almacen"] = True

        def marcar(valor):
            if isinstance(valor, dict):
                if "verificada_en_almacen" in valor:
                    valor["verificada_en_almacen"] = True
                for hijo in valor.values():
                    marcar(hijo)
            elif isinstance(valor, list):
                for hijo in valor:
                    marcar(hijo)

        marcar(fila["evidencia"])
    return filas
