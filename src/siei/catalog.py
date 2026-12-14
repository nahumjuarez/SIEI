"""Descubrimiento local; claves (proveedor, banco, id) y relaciones sin resolver."""

import hashlib
import json
import re
import unicodedata

import pandas as pd

from .providers import inegi

CAMPOS_EQ = [
    "ID BIE",
    "ID NUEVO BIE",
    "ENTIDAD",
    "MUNICIPIO",
    "CIUDAD",
    "PAÍS",
    "DESCRIPCIÓN ÁREA",
    "RUTA_BIE",
]


def normalizar(texto):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", str(texto).casefold())
        if not unicodedata.combining(c)
    )


def auditar(catalogos, equivalencias):
    """No elimina descripciones repetidas. Estadísticas sobre tablas originales."""
    e = equivalencias
    if not set(CAMPOS_EQ) <= set(e.columns):
        raise ValueError("Columnas de equivalencias inesperadas.")
    informe = {
        "equivalencias": {
            "filas": len(e),
            "duplicadas": int(e.duplicated().sum()),
            "nulos": {k: int(v) for k, v in e.isna().sum().items()},
            "unicos": {k: int(v) for k, v in e.nunique().items()},
            "antiguos_con_varios_nuevos": int(
                (e.groupby("ID BIE")["ID NUEVO BIE"].nunique() > 1).sum()
            ),
            "nuevos_con_varios_antiguos": int(
                (e.groupby("ID NUEVO BIE")["ID BIE"].nunique() > 1).sum()
            ),
        },
        "bancos": {},
    }
    for banco, contenido in catalogos.items():
        c = inegi.catalogo_a_dataframe(contenido)
        ids = set(c["id"].astype(str))
        informe["bancos"][banco] = {
            "filas": len(c),
            "ids_unicos": len(ids),
            "descripciones_unicas": int(c["descripcion"].nunique()),
            "ids_duplicados": int(c["id"].duplicated().sum()),
            "nulos": {k: int(v) for k, v in c.isna().sum().items()},
            "ids_sin_contexto": len(ids - set(e["ID BIE"]) - set(e["ID NUEVO BIE"])),
            "antiguos_en_catalogo": len(set(e["ID BIE"]) & ids),
            "nuevos_en_catalogo": len(set(e["ID NUEVO BIE"]) & ids),
        }
    return informe


def construir(catalogos, equivalencias=None):
    """Una fila por banco/ID, contextos candidatos agrupados, sin uniones explosivas.

    No atribuye a un ID nuevo una geografía o ruta única: conserva cada fila y
    el campo del Excel que produjo la coincidencia. Ninguna relación se certifica.
    """
    contextos = {}
    if equivalencias is not None:
        if not set(CAMPOS_EQ) <= set(equivalencias.columns):
            raise ValueError("Columnas de equivalencias inesperadas.")
        for fila in equivalencias[CAMPOS_EQ].fillna("").to_dict("records"):
            for campo in ["ID BIE", "ID NUEVO BIE"]:
                identificador = str(fila[campo])
                if identificador:
                    contextos.setdefault(identificador, []).append({**fila, "coincidencia": campo})
    for filas in contextos.values():
        filas.sort(key=lambda fila: json.dumps(fila, sort_keys=True, ensure_ascii=False))
    partes = []
    for banco, contenido in catalogos.items():
        inegi._banco(banco)
        c = inegi.catalogo_a_dataframe(contenido)
        if c["id"].isna().any() or c["id"].duplicated().any():
            raise ValueError("IDs duplicados o ausentes en un mismo banco; revisar fuente.")
        c["id"] = c["id"].astype(str)
        c["banco"] = banco
        c["proveedor"] = "INEGI"
        c["contextos"] = c["id"].map(lambda i: contextos.get(i, []))
        c["verificacion"] = "candidato"
        partes.append(c)
    if not partes:
        raise ValueError("Se requiere al menos un catálogo.")
    return (
        pd.concat(partes, ignore_index=True)
        .sort_values(["proveedor", "banco", "id"], kind="stable")
        .reset_index(drop=True)
    )


def buscar(
    catalogo,
    texto="",
    *,
    identificador=None,
    banco=None,
    proveedor=None,
    ruta=None,
    geografia=None,
    frecuencia=None,
    base=None,
    periodo=None,
):
    """Palabras completas (AND), frases entre comillas, sin acentos/mayúsculas.

    ruta y geografia deben coincidir en el mismo contexto candidato. Filtros de
    frecuencia/base/periodo requieren columnas verificadas; no se infieren del nombre.
    """
    if not isinstance(texto, str):
        raise TypeError("Texto debe ser str.")
    df = catalogo
    # Las columnas opcionales deben proceder de metadatos comprobados.
    for campo, valor in [
        ("id", identificador),
        ("banco", banco),
        ("proveedor", proveedor),
        ("frecuencia", frecuencia),
        ("base", base),
        ("periodo", periodo),
    ]:
        if valor is not None:
            if campo not in df:
                raise ValueError(f"No hay metadatos verificados para filtrar {campo}.")
            df = df[df[campo].map(normalizar) == normalizar(valor)]
    if not texto.strip() and ruta is None and geografia is None:
        return df.copy()
    terminos = [normalizar(a or b) for a, b in re.findall(r'"([^"]+)"|(\S+)', texto)]
    patrones = [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)") for t in terminos]

    def coincide(fila):
        if texto.strip() == fila["id"] and ruta is None and geografia is None:
            return True
        contextos = fila.get("contextos", []) or [{}]
        for c in contextos:
            if ruta is not None and normalizar(ruta) not in normalizar(c.get("RUTA_BIE", "")):
                continue
            if geografia is not None and normalizar(geografia) not in normalizar(
                c.get("DESCRIPCIÓN ÁREA", "")
            ):
                continue
            campos = [fila["descripcion"], c.get("RUTA_BIE", ""), c.get("DESCRIPCIÓN ÁREA", "")]
            campos = [normalizar(s) for s in campos]
            if all(any(p.search(s) for s in campos) for p in patrones):
                return True
        return False

    mascara = df.apply(coincide, axis=1) if len(df) else pd.Series([], dtype=bool, index=df.index)
    return df.loc[mascara].copy()


VERSION_TRANSFORMACION = "catalogo.construir.v3"
URL_EQUIVALENCIAS = "https://www.inegi.org.mx/app/indicadores/BIE_tabla_equivalencias.xlsx"


def _equivalencias(contenido: bytes) -> pd.DataFrame:
    import io
    import zipfile
    from pathlib import PurePosixPath

    if len(contenido) > 10 * 1024 * 1024:
        raise ValueError("El XLSX supera el límite de 10 MiB de este catálogo.")
    if not zipfile.is_zipfile(io.BytesIO(contenido)):
        raise ValueError("El archivo recibido no es un XLSX/ZIP válido.")
    with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
        entradas = archivo.infolist()
        if len(entradas) > 10000 or sum(e.file_size for e in entradas) > 100 * 1024 * 1024:
            raise ValueError("El XLSX descomprimido supera los límites del catálogo.")
        for entrada in entradas:
            ruta = PurePosixPath(entrada.filename.replace("\\", "/"))
            if ruta.is_absolute() or ".." in ruta.parts:
                raise ValueError("Ruta insegura en XLSX.")
    tabla = pd.read_excel(io.BytesIO(contenido), sheet_name="TR_EQUIVALENCIAS_BIE_BISE", dtype=str)
    if not set(CAMPOS_EQ) <= set(tabla.columns) or tabla.empty:
        raise ValueError("Tabla de equivalencias inválida.")
    for campo in ["ID BIE", "ID NUEVO BIE"]:
        if tabla[campo].isna().any() or not tabla[campo].str.fullmatch(r"[0-9]+").all():
            raise ValueError("IDs inválidos en equivalencias.")
    return tabla


def _validar_maestro(contenido: bytes) -> None:

    filas = json.loads(contenido)
    if not isinstance(filas, list) or not filas:
        raise ValueError("Catálogo maestro vacío o inválido.")
    claves = set()
    for fila in filas:
        if (
            not isinstance(fila, dict)
            or not {"proveedor", "banco", "id", "descripcion", "contextos"} <= fila.keys()
        ):
            raise ValueError("Esquema del maestro inesperado.")
        clave = (fila["proveedor"], fila["banco"], fila["id"])
        if clave in claves:
            raise ValueError("Clave duplicada en el maestro.")
        claves.add(clave)


def actualizar_catalogo(*, almacen=None, actualizar_fuentes=False, ttl=86400, sin_conexion=False):
    """Comprueba fuentes y reconstruye solo si cambian insumos o transformación.

    Cada insumo conserva su referencia exacta. Un fallo no sustituye el último
    maestro válido; las correspondencias históricas siguen siendo candidatas.
    """
    from .storage import Almacen, Descarga, solicitar

    almacen = almacen or Almacen()
    if sin_conexion:
        recurso = almacen.local("inegi:catalogo_maestro", ttl=None)
        _validar_maestro(recurso.contenido)
        return recurso
    opciones = {"almacen": almacen, "actualizar": actualizar_fuentes, "ttl": ttl}
    bise = inegi.obtener_catalogo(banco="BISE", **opciones)
    bie = inegi.obtener_catalogo(banco="BIE-BISE", **opciones)
    equivalencias = almacen.obtener(
        "inegi:equivalencias",
        lambda h: solicitar(URL_EQUIVALENCIAS, headers=h),
        validar=_equivalencias,
        actualizar=actualizar_fuentes,
        ttl=ttl,
        fuente=URL_EQUIVALENCIAS,
    )
    insumos = []
    for recurso in [bise, bie, equivalencias]:
        registro = almacen.validar_recurso(recurso)
        insumos.append({k: registro.get(k) for k in ["clave", "sha256", "version", "adquirido"]})
    descripcion = {"insumos": insumos, "transformacion": VERSION_TRANSFORMACION}
    try:
        previo = almacen.local("inegi:catalogo_maestro", ttl=None)
    except FileNotFoundError:
        previo = None
    if previo is not None and all(
        previo.metadatos.get("descripcion", {}).get(k) == v for k, v in descripcion.items()
    ):
        _validar_maestro(previo.contenido)
        return previo
    tabla = _equivalencias(equivalencias.contenido)
    maestro = construir({"BISE": bise.contenido, "BIE-BISE": bie.contenido}, tabla)
    contenido = maestro.to_json(orient="records", force_ascii=False).encode("utf-8")
    descripcion["firma_estadistica"] = hashlib.sha256(contenido).hexdigest()
    descripcion["firma_algoritmo"] = "catalogo.ordenado.v1"
    descripcion["metodologia"] = {"transformacion": VERSION_TRANSFORMACION}
    return almacen.obtener(
        "inegi:catalogo_maestro",
        lambda h: Descarga(contenido),
        validar=_validar_maestro,
        describir=lambda b: descripcion,
        fuente="derivado local de catálogos y tabla oficiales",
        actualizar=True,
    )
