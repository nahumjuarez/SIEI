"""Relaciones documentales y linaje técnico; no certifica comparabilidad ni empalma.

Las identidades provienen del catálogo. El estado verificado es una declaración de
revisión humana con evidencia, no una conclusión inferida por este módulo.
"""

import hashlib
import json
import re
from datetime import date, datetime
from itertools import combinations

from .storage import Descarga

TIPOS = {
    "reexpresion",
    "sucesion",
    "division",
    "fusion",
    "cambio_metodologico",
    "equivalencia_candidata",
}
ESTADOS = {"candidato", "desconocido", "verificado", "rechazado"}
_CAMPOS_RELACION = {
    "formato",
    "id",
    "tipo",
    "origen",
    "destino",
    "direccion",
    "cardinalidad",
    "alcance",
    "evidencia",
    "revision",
    "estado",
    "observaciones",
    "parametros",
}


def _json(valor):
    def claves(obj):
        if isinstance(obj, dict):
            if any(not isinstance(k, str) for k in obj):
                raise ValueError("Las claves JSON deben ser texto, sin coerción.")
            for v in obj.values():
                claves(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                claves(v)

    try:
        claves(valor)
    except RecursionError:
        raise ValueError("Contenedor JSON cíclico o demasiado profundo.") from None
    try:
        return json.dumps(
            valor, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (ValueError, TypeError):
        raise ValueError("Se requieren datos JSON finitos con claves de texto.") from None


def _leer_json(contenido):
    def objeto(pares):
        resultado = {}
        for clave, valor in pares:
            if clave in resultado:
                raise ValueError("Clave JSON duplicada.")
            resultado[clave] = valor
        return resultado

    return json.loads(contenido, object_pairs_hook=objeto)


def _copia(valor):
    return json.loads(_json(valor))


def _hash(valor):
    return hashlib.sha256(_json(valor)).hexdigest()


def _texto(valor):
    return isinstance(valor, str) and bool(valor.strip()) and valor == valor.strip()


def _identidad(valor):
    if (
        not isinstance(valor, dict)
        or set(valor) != {"proveedor", "sistema", "id"}
        or any(not _texto(v) for v in valor.values())
    ):
        raise ValueError("Identidad compuesta inválida.")
    return _copia(valor)


def _extremos(valores):
    if not isinstance(valores, (list, tuple)) or not valores:
        raise ValueError("Se requieren extremos identificados en el catálogo.")
    filas = [_identidad(v) for v in valores]
    canonicas = [_json(v) for v in filas]
    if len(set(canonicas)) != len(canonicas):
        raise ValueError("Identidad duplicada dentro del extremo.")
    return sorted(filas, key=_json)


def _periodo(valor):
    if not isinstance(valor, str):
        raise ValueError("Límite temporal no textual.")
    if re.fullmatch(r"[0-9]{4}", valor):
        if valor == "0000":
            raise ValueError("Año inválido.")
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}", valor):
        date.fromisoformat(valor + "-01")
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", valor):
        date.fromisoformat(valor)
    else:
        raise ValueError("Límite temporal inválido.")
    return valor


def _alcance(valor):
    if valor is None:
        return None
    if (
        not isinstance(valor, dict)
        or not {"desde", "hasta", "frecuencia"} <= set(valor)
        or set(valor) - {"desde", "hasta", "frecuencia", "convencion"}
        or not _texto(valor["frecuencia"])
        or valor.get("convencion", "inclusiva") != "inclusiva"
    ):
        raise ValueError("Alcance temporal incompleto.")
    a, b = _periodo(valor["desde"]), _periodo(valor["hasta"])
    if len(a) != len(b) or a > b:
        raise ValueError("Extremos temporales incompatibles o invertidos.")
    return {**_copia(valor), "convencion": "inclusiva"}


def _referencia(valor):
    if (
        not isinstance(valor, dict)
        or "version" not in valor
        or not _texto(valor.get("clave"))
        or not isinstance(valor.get("sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", valor["sha256"])
    ):
        raise ValueError("Referencia de recurso inválida.")
    version = valor.get("version")
    if version is not None and (
        not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{32,64}", version)
    ):
        raise ValueError("Versión de recurso inválida.")
    return _copia(valor)


def _evidencia(valores):
    if not isinstance(valores, (tuple, list)):
        raise ValueError("La evidencia debe ser una secuencia explícita.")
    filas = []
    for valor in valores:
        if not isinstance(valor, dict) or set(valor) != {"documento", "localizador", "recurso"}:
            raise ValueError("Esquema de evidencia inválido.")
        if any(valor[k] is not None and not _texto(valor[k]) for k in ("documento", "localizador")):
            raise ValueError("Documento o localizador inválido.")
        filas.append(
            {
                **_copia(valor),
                "recurso": None if valor["recurso"] is None else _referencia(valor["recurso"]),
            }
        )
    return [json.loads(v) for v in sorted({_json(f) for f in filas})]


def crear_relacion(
    tipo,
    origen,
    destino,
    *,
    estado="candidato",
    alcance=None,
    evidencia=(),
    revision=None,
    observaciones="",
    parametros=None,
):
    """Crea una afirmación dirigida; no infiere equivalencias ni ejecuta fórmulas.

    Los límites del alcance son inclusivos, ISO anual/mensual/diario y de igual
    precisión. frecuencia documenta la frecuencia declarada, no calcula una malla.
    Sin alcance o referencia documental suficiente la incertidumbre permanece.
    """
    if (
        not isinstance(tipo, str)
        or tipo not in TIPOS
        or not isinstance(estado, str)
        or estado not in ESTADOS
    ):
        raise ValueError("Tipo o estado de relación inválido.")
    origen, destino = _extremos(origen), _extremos(destino)
    cardinalidad = (len(origen), len(destino))
    if (
        (tipo == "division" and not (cardinalidad[0] == 1 and cardinalidad[1] >= 2))
        or (tipo == "fusion" and not (cardinalidad[0] >= 2 and cardinalidad[1] == 1))
        or (tipo not in {"division", "fusion"} and cardinalidad != (1, 1))
    ):
        raise ValueError("Cardinalidad incompatible con el tipo de relación.")
    if (
        not isinstance(observaciones, str)
        or parametros is not None
        and not isinstance(parametros, dict)
    ):
        raise ValueError("Observaciones o parámetros inválidos.")
    if tipo == "reexpresion" and (
        not parametros
        or not _texto(parametros.get("formula"))
        or not _texto(parametros.get("referencia"))
    ):
        raise ValueError("Reexpresión requiere fórmula y referencia explícitas.")
    if revision is not None:
        if (
            not isinstance(revision, dict)
            or set(revision) != {"responsable", "fecha"}
            or not _texto(revision["responsable"])
        ):
            raise ValueError("Revisión inválida.")
        try:
            if datetime.fromisoformat(revision["fecha"]).utcoffset() is None:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("La revisión requiere fecha ISO con zona horaria.") from None
    pruebas = _evidencia(evidencia)
    if estado == "verificado" and (
        tipo == "equivalencia_candidata"
        or revision is None
        or not pruebas
        or any(not p["documento"] or not p["localizador"] for p in pruebas)
    ):
        raise ValueError("Verificación exige revisión y evidencia documental completas.")
    registro = dict(
        formato="siei.relacion.v1",
        tipo=tipo,
        origen=origen,
        destino=destino,
        direccion="origen_a_destino",
        cardinalidad={"origen": len(origen), "destino": len(destino)},
        alcance=_alcance(alcance),
        evidencia=pruebas,
        revision=_copia(revision),
        estado=estado,
        observaciones=observaciones,
        parametros=_copia(parametros),
    )
    return {"id": _hash(registro), **registro}


def _validar_relacion(registro):
    if not isinstance(registro, dict) or set(registro) != _CAMPOS_RELACION:
        raise ValueError("Registro de relación inválido.")

    cardinalidad = registro["cardinalidad"]
    if (
        not isinstance(cardinalidad, dict)
        or set(cardinalidad) != {"origen", "destino"}
        or any(type(valor) is not int for valor in cardinalidad.values())
    ):
        raise ValueError("Cardinalidad de relación inválida.")

    esperado = crear_relacion(
        **{
            k: registro[k]
            for k in (
                "tipo",
                "origen",
                "destino",
                "estado",
                "alcance",
                "evidencia",
                "revision",
                "observaciones",
                "parametros",
            )
        }
    )
    if registro != esperado:
        raise ValueError("Identidad o interpretación de la relación discrepante.")
    return esperado


def _catalogo(valores):
    if hasattr(valores, "to_dict"):
        valores = valores.to_dict("records")
    if not isinstance(valores, (list, tuple)):
        raise ValueError("Se requiere el catálogo de identidades.")
    try:
        return {
            _json(_identidad({k: f[k] for k in ("proveedor", "sistema", "id")})) for f in valores
        }
    except (KeyError, TypeError):
        raise ValueError("El catálogo requiere identidades compuestas completas.") from None


def _opuestas(a, b):
    if (
        a["tipo"] != "sucesion"
        or b["tipo"] != "sucesion"
        or a["origen"] != b["destino"]
        or a["destino"] != b["origen"]
        or a["origen"] == a["destino"]
    ):
        return False
    x, y = a["alcance"], b["alcance"]
    return bool(
        x
        and y
        and x["frecuencia"] == y["frecuencia"]
        and len(x["desde"]) == len(y["desde"])
        and x["desde"] <= y["hasta"]
        and y["desde"] <= x["hasta"]
    )


def construir_relaciones(registros, *, catalogo):
    """Deduplica afirmaciones exactas y conserva conflictos sin elegir ganadores.

    No obliga a que toda relación forme un DAG: cambios temporales, reexpresión
    y equivalencias candidatas pueden formar ciclos. La oposición contemporánea
    de sucesiones se señala para revisión, sin eliminar los registros.
    """
    if not isinstance(registros, (tuple, list)):
        raise ValueError("Se requiere una secuencia de relaciones.")
    conocidos = _catalogo(catalogo)
    unicos = {}
    usados = set()
    for registro in registros:
        fila = _validar_relacion(registro)
        for extremo in fila["origen"] + fila["destino"]:
            clave = _json(extremo)
            if clave not in conocidos:
                raise ValueError("Identidad de relación ausente en el catálogo.")
            usados.add(clave)
        unicos[fila["id"]] = fila
    filas = [unicos[k] for k in sorted(unicos)]
    conflictos = []
    for a, b in combinations(filas, 2):
        afirmacion = ("tipo", "origen", "destino", "alcance", "parametros")
        mismo = all(a[k] == b[k] for k in afirmacion)
        estados = {a["estado"], b["estado"]}
        if mismo and "rechazado" in estados and estados & {"candidato", "verificado"}:
            conflictos.append(
                {"tipo": "estados_contradictorios", "relaciones": sorted([a["id"], b["id"]])}
            )
        elif _opuestas(a, b):
            conflictos.append(
                {
                    "tipo": "sucesiones_opuestas_contemporaneas",
                    "relaciones": sorted([a["id"], b["id"]]),
                }
            )
    return {
        "formato": "siei.relaciones.v1",
        "relaciones": filas,
        "conflictos": sorted(conflictos, key=_json),
        "identidades_catalogo": [json.loads(x) for x in sorted(usados)],
    }


def leer_relaciones(contenido):
    """Valida el derivado almacenado sin red ni consulta a catálogos móviles."""
    try:
        d = _leer_json(contenido)
        if not isinstance(d, dict) or set(d) != {
            "formato",
            "relaciones",
            "conflictos",
            "identidades_catalogo",
        }:
            raise ValueError
        esperado = construir_relaciones(d["relaciones"], catalogo=d["identidades_catalogo"])
        if d != esperado:
            raise ValueError
        return esperado
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError("Documento de relaciones inválido.") from None


def _registros(recursos, almacen):
    registros = [almacen.validar_recurso(r) for r in recursos]
    for registro in registros:
        registro.setdefault("version", None)  # Históricos sin identificador de versión explícito.
    return [json.loads(x) for x in sorted({_json(m) for m in registros})]


def _guardar(clave, documento, almacen, validar, algoritmo, recursos):
    contenido = _json(documento)
    return almacen.obtener(
        clave,
        lambda h: Descarga(contenido),
        validar=validar,
        describir=lambda b: {
            "firma_estadistica": hashlib.sha256(b).hexdigest(),
            "firma_algoritmo": algoritmo,
            "metodologia": {"formato": documento["formato"], "algoritmo": algoritmo},
            "recursos_evidencia": recursos,
        },
        fuente="derivado local SIEI",
        actualizar=True,
    )


def guardar_relaciones(clave, documento, *, almacen, recursos=()):
    """Publica un nuevo derivado local; no reutiliza TTL ignorando su argumento.

    recursos permite aportar evidencia física del mismo almacén. Las referencias
    declaradas dentro del documento no se promueven a verificación en el almacén.
    Este registro no crea automáticamente snapshots de todos sus insumos.
    """
    d = leer_relaciones(_json(documento))
    registros = _registros(recursos, almacen)
    declaradas = [
        _referencia(e["recurso"])
        for r in d["relaciones"]
        for e in r["evidencia"]
        if e["recurso"] is not None
    ]
    for registro in registros:
        ref = {k: registro.get(k) for k in ("clave", "sha256", "version")}
        if ref not in declaradas:
            raise ValueError("El recurso aportado no coincide con la evidencia declarada.")
    return _guardar(clave, d, almacen, leer_relaciones, "siei.relaciones.json.v1", registros)


def leer_linaje(contenido):
    """Lee linaje técnico exacto; no lo interpreta como relación estadística."""
    try:
        d = _leer_json(contenido)
        if (
            not isinstance(d, dict)
            or set(d) != {"formato", "insumos", "resultado", "transformacion"}
            or d["formato"] != "siei.linaje.v1"
            or not isinstance(d["insumos"], list)
            or not d["insumos"]
        ):
            raise ValueError
        insumos = [_referencia(r) for r in d["insumos"]]
        if insumos != [json.loads(x) for x in sorted({_json(i) for i in insumos})]:
            raise ValueError
        resultado = _referencia(d["resultado"])
        if resultado in insumos:
            raise ValueError
        transformacion = d["transformacion"]
        if (
            not isinstance(transformacion, dict)
            or set(transformacion) != {"nombre", "version", "parametros"}
            or not _texto(transformacion["nombre"])
            or not _texto(transformacion["version"])
            or not isinstance(transformacion["parametros"], dict)
        ):
            raise ValueError
        _json(transformacion)
        return d
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError("Documento de linaje inválido.") from None


def registrar_linaje(clave, *, insumos, resultado, transformacion, almacen):
    """Fija registros exactos de recursos y transformación declarada, sin ejecutarla.

    Dos versiones de la misma clave se conservan. La autorreferencia exacta se
    rechaza; no se impone una política de ciclos a las relaciones estadísticas.
    """
    registros = _registros(insumos, almacen)
    salida = _registros([resultado], almacen)[0]
    d = {
        "formato": "siei.linaje.v1",
        "insumos": registros,
        "resultado": salida,
        "transformacion": _copia(transformacion),
    }
    leer_linaje(_json(d))
    return _guardar(clave, d, almacen, leer_linaje, "siei.linaje.json.v1", registros + [salida])
