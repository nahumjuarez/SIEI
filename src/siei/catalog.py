"""Descubrimiento local; claves (proveedor, banco, id) y relaciones sin resolver."""

import copy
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
    sistema=None,
    intervalo=None,
    modo_temporal="interseccion",
):
    """Palabras completas (AND), frases entre comillas, sin acentos/mayúsculas.

    ruta y geografia deben coincidir en el mismo contexto candidato. Filtros de
    frecuencia/base/periodo requieren columnas verificadas; no se infieren del nombre.
    intervalo=(YYYY-MM, YYYY-MM) filtra cobertura anunciada con extremos inclusivos;
    modo_temporal es interseccion, exacta o completa. No redefine periodo.
    """
    if not isinstance(texto, str):
        raise TypeError("Texto debe ser str.")
    df = catalogo
    if intervalo is not None:
        desde, hasta = _intervalo(intervalo)
        if modo_temporal not in ("interseccion", "exacta", "completa"):
            raise ValueError("Modo temporal desconocido.")
        if "cobertura" not in df:
            raise ValueError("No hay cobertura documentada para filtrar.")
        df = df[df["cobertura"].map(lambda c: _coincide_intervalo(c, desde, hasta, modo_temporal))]
    elif modo_temporal != "interseccion":
        raise ValueError("El modo temporal requiere un intervalo explícito.")
    # Las columnas opcionales deben proceder de metadatos comprobados.
    for campo, valor in [
        ("id", identificador),
        ("banco", banco),
        ("proveedor", proveedor),
        ("sistema", sistema),
        ("frecuencia", frecuencia),
        ("base", base),
        ("periodo", periodo),
    ]:
        if valor is not None:
            if campo not in df:
                raise ValueError(f"No hay metadatos verificados para filtrar {campo}.")
            df = df[df[campo].notna() & (df[campo].map(normalizar) == normalizar(valor))]
    if not texto.strip() and ruta is None and geografia is None:
        return df.copy()
    terminos = [normalizar(a or b) for a, b in re.findall(r'"([^"]+)"|(\S+)', texto)]
    patrones = [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)") for t in terminos]

    def coincide(fila):
        if texto.strip() == fila["id"] and ruta is None and geografia is None:
            return True
        contextos = fila.get("contextos", []) or [{}]
        for c in contextos:
            ruta_contexto = _contexto(c, "ruta", "RUTA_BIE")
            geografia_contexto = _contexto(c, "geografia", "DESCRIPCIÓN ÁREA")
            if ruta is not None and normalizar(ruta) not in normalizar(ruta_contexto or ""):
                continue
            if geografia is not None and normalizar(geografia) not in normalizar(
                geografia_contexto or ""
            ):
                continue
            campos = [fila["descripcion"], ruta_contexto or "", geografia_contexto or ""]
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


def _contexto(contexto, comun, legado):
    a, b = contexto.get(comun), contexto.get(legado)
    if a is not None and not isinstance(a, str) or b is not None and not isinstance(b, str):
        raise ValueError("Contexto no textual.")
    if a is not None and b is not None and normalizar(a) != normalizar(b):
        raise ValueError("Contextos común y legado contradictorios.")
    return a if a is not None else b


def _intervalo(intervalo):
    if not isinstance(intervalo, (tuple, list)) or len(intervalo) != 2:
        raise ValueError("Se requiere un intervalo mensual explícito.")
    for mes in intervalo:
        if (
            not isinstance(mes, str)
            or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", mes)
            or mes.startswith("0000")
        ):
            raise ValueError("Mes inválido; use YYYY-MM.")
    if intervalo[0] > intervalo[1]:
        raise ValueError("Intervalo invertido.")
    return intervalo


def _coincide_intervalo(cobertura, desde, hasta, modo):
    if not isinstance(cobertura, dict) or cobertura.get("anunciada") is None:
        return False
    anunciada = cobertura["anunciada"]
    if not isinstance(anunciada, dict):
        raise ValueError("Cobertura anunciada inválida.")
    a, b = _intervalo((anunciada.get("desde"), anunciada.get("hasta")))
    if modo == "exacta":
        return a == desde and b == hasta
    if modo == "completa":
        return a <= desde and b >= hasta
    return a <= hasta and b >= desde


def _canonico(valor):
    return json.dumps(
        valor, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


def _unicos(valores):
    return [json.loads(k) for k in sorted({_canonico(v) for v in valores})]


def construir_historico(registros):
    """Combina fichas normalizadas por proveedor/sistema/ID, sin perder discrepancias.

    No adquiere, certifica equivalencias ni reescribe fuentes. Las coberturas son
    anunciadas por cada fuente; no se fabrican observaciones o vigencia histórica.
    """
    grupos = {}
    for registro in registros:
        fila = copy.deepcopy(registro)
        clave = tuple(fila.get(k) for k in ("proveedor", "sistema", "id"))
        if any(not isinstance(k, str) or not k.strip() or k != k.strip() for k in clave):
            raise ValueError("Identidad común inválida.")
        if not isinstance(fila.get("descripcion"), str) or not fila["descripcion"].strip():
            raise ValueError("Descripción ausente.")
        if not isinstance(fila.get("contextos"), list):
            raise ValueError("Contextos inválidos.")
        if (
            not isinstance(fila.get("normalizador"), str)
            or not fila["normalizador"].strip()
            or not isinstance(fila.get("evidencia"), dict)
            or not isinstance(fila.get("cobertura"), dict)
            or any(
                not isinstance(fila.get(k), list) for k in ("metadatos_originales", "procedencia")
            )
        ):
            raise ValueError("Ficha normalizada incompleta o inválida.")
        for contexto in fila["contextos"]:
            if not isinstance(contexto, dict):
                raise ValueError("Contexto inválido.")
            contexto["ruta"] = _contexto(contexto, "ruta", "RUTA_BIE")
            contexto["geografia"] = _contexto(contexto, "geografia", "DESCRIPCIÓN ÁREA")
        grupos.setdefault(clave, []).append(fila)
    if not grupos:
        raise ValueError("Se requiere al menos una ficha normalizada.")
    salida = []
    for clave in sorted(grupos):
        filas = grupos[clave]
        base = copy.deepcopy(min(filas, key=_canonico))
        base["contextos"] = _unicos(c for f in filas for c in f["contextos"])
        for campo in ("metadatos_originales", "procedencia"):
            base[campo] = _unicos(v for f in filas for v in f.get(campo, []))
        base["descripciones"] = sorted({f["descripcion"] for f in filas})
        base["descripcion"] = " | ".join(base["descripciones"])
        base["evidencia"] = {
            "id": {
                "estado": "verificado"
                if all(
                    f.get("evidencia", {}).get("id", {}).get("estado") == "verificado"
                    for f in filas
                )
                else "candidato",
                "fuentes": _unicos(
                    f["evidencia"].get("id", {"estado": "desconocido"}) for f in filas
                ),
            },
            "metadatos_originales": {
                "estado": "documentado",
                "fuentes": _unicos(
                    v
                    for f in filas
                    for v in f["evidencia"].get("metadatos_originales", {}).get("fuentes", [])
                ),
            },
        }
        normalizados = {}
        for campo in ("frecuencia", "unidad", "base", "geografia", "estado_publicacion", "banco"):
            valores = _unicos(f.get(campo) for f in filas if f.get(campo) is not None)
            base[campo] = valores[0] if len(valores) == 1 else None
            normalizados[campo] = base[campo]
            pruebas = _unicos(
                f.get("evidencia", {}).get(campo, {"estado": "desconocido"})
                for f in filas
                if f.get(campo) is not None
            )
            if len(valores) > 1:
                base["evidencia"][campo] = {
                    "estado": "conflicto",
                    "valores": valores,
                    "fuentes": pruebas,
                }
            elif valores:
                estado = (
                    "verificado"
                    if all(p.get("estado") == "verificado" for p in pruebas)
                    else "candidato"
                )
                base["evidencia"][campo] = {"estado": estado, "fuentes": pruebas}
            else:
                base["evidencia"][campo] = {"estado": "desconocido"}
        base["normalizados"] = normalizados
        base["cobertura"] = {}
        for tipo in ("anunciada", "efectiva"):
            valores = _unicos(
                f.get("cobertura", {}).get(tipo)
                for f in filas
                if f.get("cobertura", {}).get(tipo) is not None
            )
            for valor in valores:
                _intervalo((valor.get("desde"), valor.get("hasta")))
            base["cobertura"][tipo] = valores[0] if len(valores) == 1 else None
            base["evidencia"]["cobertura_" + tipo] = {
                "estado": "conflicto"
                if len(valores) > 1
                else "documentado"
                if valores
                else "desconocido",
                "valores": valores,
                "fuentes": _unicos(
                    f["evidencia"].get("cobertura_" + tipo, {"estado": "desconocido"})
                    for f in filas
                    if f["cobertura"].get(tipo) is not None
                ),
            }
        base["evidencia"]["descripcion"] = {
            "estado": "conflicto" if len(base["descripciones"]) > 1 else "documentado",
            "valores": base["descripciones"],
            "fuentes": _unicos(f.get("evidencia", {}).get("descripcion", {}) for f in filas),
        }
        base["normalizadores"] = sorted({f["normalizador"] for f in filas})
        base["normalizador"] = (
            base["normalizadores"][0] if len(base["normalizadores"]) == 1 else None
        )
        salida.append(base)
    return pd.DataFrame(salida)
