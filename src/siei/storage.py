"""Bytes inmutables, referencias exactas y caché operativa en disco local."""

import hashlib
import json
import math
import os
import platform
import re
import tempfile
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import requests


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(obj) -> bytes:
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _atomico(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, nombre = tempfile.mkstemp(prefix=".siei-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(body)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(nombre, path)
    finally:
        Path(nombre).unlink(missing_ok=True)


def _identidad(manifiesto: dict) -> dict:
    return {
        campo: manifiesto.get(campo)
        for campo in ("clave", "sha256", "fuente", "descripcion", "adquirido")
    }


@dataclass(frozen=True)
class Descarga:
    """Respuesta original y validadores del mismo intercambio HTTP."""

    contenido: bytes
    http: int = 200
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True, init=False)
class Recurso:
    """Versión consumida; metadatos devuelve una copia, nunca su identidad interna."""

    contenido: bytes
    estado: str
    _manifiesto: bytes
    _almacen: str | None
    _referencia: str | None

    def __init__(
        self, contenido: bytes, estado: str, metadatos: dict, *, _almacen=None, _referencia=None
    ):
        if not isinstance(contenido, bytes):
            raise TypeError("El contenido debe ser bytes inmutables.")
        object.__setattr__(self, "contenido", contenido)
        object.__setattr__(self, "estado", estado)
        object.__setattr__(self, "_manifiesto", _json(metadatos))
        object.__setattr__(self, "_almacen", _almacen)
        object.__setattr__(self, "_referencia", _referencia)

    @property
    def metadatos(self) -> dict:
        return json.loads(self._manifiesto)

    @property
    def sha256(self) -> str:
        return self.metadatos["sha256"]


class ErrorFuente(RuntimeError):
    """Diagnóstico acotado del proveedor, sin URL, cuerpos ni excepciones originales."""

    def __init__(self, codigo, *, http=None):
        mensajes = {
            "conexion": "Error de conexión con el proveedor.",
            "http": "Error HTTP del proveedor.",
            "respuesta_invalida": "Respuesta del proveedor inválida.",
            "serie": "La identidad de serie no coincide o no es verificable.",
            "generico": "El genérico recibido no coincide con el solicitado.",
            "geografia": "La geografía recibida no coincide con la solicitada.",
            "periodicidad": "Periodicidad incompatible.",
            "referencia": "Referencia estadística incompatible.",
            "cobertura": "Cobertura incompleta, con faltantes o fuera del intervalo.",
        }
        if (
            codigo not in mensajes
            or http is not None
            and (isinstance(http, bool) or not isinstance(http, int) or not 100 <= http <= 599)
        ):
            raise ValueError("Código de diagnóstico inválido.")
        self.codigo = codigo
        self.http = http
        super().__init__(mensajes[codigo] + (f" HTTP {http}." if http is not None else ""))


class ErrorActualizacion(RuntimeError):
    """Falló la actualización; codigo/http son seguros, local() exige elección explícita."""

    codigo = "actualizacion"
    http = None


def solicitar(url: str, *, headers=None, params=None) -> Descarga:
    """GET acotado; no registra URL, cuerpo de error ni credenciales."""
    try:
        respuesta = requests.get(
            url, headers=headers or {}, params=params, timeout=(10, 60), allow_redirects=False
        )
    except requests.RequestException:
        raise ErrorFuente("conexion") from None
    if respuesta.status_code not in (200, 304):
        raise ErrorFuente("http", http=respuesta.status_code)
    return Descarga(
        respuesta.content,
        respuesta.status_code,
        respuesta.headers.get("ETag"),
        respuesta.headers.get("Last-Modified"),
    )


class Almacen:
    """Almacén local con ruta absoluta explícita o SIEI_DATOS; sin HTTP implícito."""

    def __init__(self, ruta=None):
        valor = ruta if ruta is not None else os.environ.get("SIEI_DATOS")
        if not valor or not Path(valor).expanduser().is_absolute():
            raise ValueError("Especifique una ruta absoluta o SIEI_DATOS.")
        self.ruta = Path(valor).expanduser().resolve()

    def _nombre(self, clave: str) -> str:
        if not isinstance(clave, str) or not clave:
            raise ValueError("La clave debe ser texto no vacío, sin credenciales.")
        return _hash(clave.encode())

    def _indice(self, clave: str) -> Path:
        return self.ruta / "cache" / (self._nombre(clave) + ".json")

    @contextmanager
    def _escritor(self):
        self.ruta.mkdir(parents=True, exist_ok=True)
        # El archivo permanece: desvincularlo permitiría bloquear dos archivos distintos.
        with (self.ruta / "writer.lock").open("a+b") as lock:
            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("Almacén ocupado por otro escritor.") from None
            try:
                yield
            finally:
                lock.seek(0)
                if os.name == "nt":
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _bytes(self, sha: str) -> bytes:
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("Hash inválido.")
        contenido = (self.ruta / "objetos" / sha).read_bytes()
        if _hash(contenido) != sha:
            raise ValueError("Objeto corrupto: SHA-256 distinto.")
        return contenido

    def _validar_manifiesto(self, manifiesto: dict) -> None:
        self._nombre(manifiesto["clave"])
        self._bytes(manifiesto["sha256"])
        if datetime.fromisoformat(manifiesto["adquirido"]).utcoffset() is None:
            raise ValueError("Fecha de adquisición sin zona horaria.")
        if not isinstance(manifiesto.get("descripcion", {}), dict):
            raise ValueError("Descripción inválida.")

    def _leer(self, clave: str) -> dict | None:
        indice = self._indice(clave)
        if not indice.exists():
            return None
        try:
            manifiesto = json.loads(indice.read_bytes())
            self._validar_manifiesto(manifiesto)
            if manifiesto["clave"] != clave:
                raise ValueError("Clave distinta.")
            if datetime.fromisoformat(manifiesto["comprobado"]).utcoffset() is None:
                raise ValueError("Fecha de comprobación sin zona horaria.")
            return manifiesto
        except (ValueError, KeyError, TypeError, OSError):
            raise ValueError("Caché dañada; no se usó ni reemplazó.") from None

    def _referencia(self, manifiesto: dict) -> str:
        historial = self.ruta / "historial" / self._nombre(manifiesto["clave"])
        identificador = manifiesto.get("version")
        if identificador is not None and (
            not isinstance(identificador, str) or not re.fullmatch(r"[a-f0-9]{64}", identificador)
        ):
            raise ValueError("Identificador de versión inválido.")
        archivos = (
            [historial / (identificador + ".json")] if identificador else historial.glob("*.json")
        )
        for archivo in archivos:
            registro = json.loads(archivo.read_bytes())
            if _identidad(registro) == _identidad(manifiesto):
                return archivo.name
        raise ValueError("No existe una versión histórica con esa procedencia.")

    def _recurso(self, contenido: bytes, estado: str, manifiesto: dict) -> Recurso:
        return Recurso(
            contenido,
            estado,
            manifiesto,
            _almacen=str(self.ruta),
            _referencia=self._referencia(manifiesto),
        )

    def validar_recurso(self, recurso: Recurso) -> dict:
        """Comprueba almacén, bytes, clave y procedencia contra el historial exacto."""
        if not isinstance(recurso, Recurso) or recurso._almacen != str(self.ruta):
            raise ValueError("Se requiere un recurso adquirido en este almacén.")
        nombre = recurso._referencia
        if not isinstance(nombre, str) or not re.fullmatch(r"[a-f0-9]{32,64}\.json", nombre):
            raise ValueError("Referencia histórica inválida.")
        manifiesto = recurso.metadatos
        self._validar_manifiesto(manifiesto)
        registro = json.loads(
            (self.ruta / "historial" / self._nombre(manifiesto["clave"]) / nombre).read_bytes()
        )
        if _hash(recurso.contenido) != manifiesto["sha256"] or _identidad(registro) != _identidad(
            manifiesto
        ):
            raise ValueError("Los bytes o la procedencia no corresponden a la versión.")
        return registro

    @staticmethod
    def _ttl(ttl):
        if ttl is not None and (
            not isinstance(ttl, (int, float)) or not math.isfinite(ttl) or ttl < 0
        ):
            raise ValueError("TTL debe ser segundos no negativos o None.")

    def local(self, clave: str, *, ttl=86400) -> Recurso:
        """Recupera sin red y señala vencimiento, conservando la referencia exacta."""
        self._ttl(ttl)
        manifiesto = self._leer(clave)
        if manifiesto is None:
            raise FileNotFoundError("Recurso ausente en el almacén.")
        edad = (
            datetime.now(timezone.utc) - datetime.fromisoformat(manifiesto["comprobado"])
        ).total_seconds()
        estado = "desactualizado" if ttl is not None and edad >= ttl else "reutilizado"
        return self._recurso(self._bytes(manifiesto["sha256"]), estado, manifiesto)

    def _guardar_version(self, manifiesto: dict) -> dict:
        base = {campo: manifiesto[campo] for campo in ("clave", "sha256", "fuente", "descripcion")}
        identificador = _hash(_json(base))
        descripcion = base["descripcion"]
        if "firma_estadistica" in descripcion:
            semantica = {
                "clave": base["clave"],
                "fuente": base["fuente"],
                "firma": descripcion["firma_estadistica"],
                "algoritmo": descripcion.get("firma_algoritmo"),
                "metodologia": descripcion.get("metodologia"),
            }
        else:
            semantica = base
        version_estadistica = _hash(_json(semantica))
        archivo = self.ruta / "historial" / self._nombre(base["clave"]) / (identificador + ".json")
        if archivo.exists():
            registro = json.loads(archivo.read_bytes())
            if any(registro.get(k) != v for k, v in base.items()):
                raise ValueError("Colisión de versión histórica.")
        else:
            registro = dict(
                base,
                formato=2,
                version=identificador,
                version_estadistica=version_estadistica,
                version_estadistica_algoritmo="siei.descriptor.v2",
                adquirido=manifiesto["adquirido"],
            )
            _atomico(archivo, _json(registro))
        return {**manifiesto, **registro}

    def obtener(
        self,
        clave: str,
        adquirir: Callable[[dict], Descarga],
        *,
        validar: Callable[[bytes], object],
        ttl=86400,
        actualizar=False,
        sin_conexion=False,
        describir=None,
        fuente=None,
    ) -> Recurso:
        """Valida antes de publicar; las comprobaciones sin cambios solo actualizan caché."""
        self._ttl(ttl)
        if sin_conexion:
            return self.local(clave, ttl=ttl)
        with self._escritor():
            anterior = self._leer(clave)
            if anterior and not actualizar:
                local = self.local(clave, ttl=ttl)
                if local.estado == "reutilizado":
                    return local
            headers = {}
            if anterior and anterior.get("etag"):
                headers["If-None-Match"] = anterior["etag"]
            elif anterior and anterior.get("last_modified"):
                headers["If-Modified-Since"] = anterior["last_modified"]
            try:
                descarga = adquirir(headers)
                ahora = _ahora()
                if descarga.http == 304:
                    if not anterior or not headers or descarga.contenido:
                        raise ValueError("304 sin representación validada o con cuerpo inesperado.")
                    manifiesto = dict(anterior, comprobado=ahora)
                    contenido = self._bytes(manifiesto["sha256"])
                    estado = "sin_cambios"
                    if descarga.etag:
                        manifiesto["etag"] = descarga.etag
                    if descarga.last_modified:
                        manifiesto["last_modified"] = descarga.last_modified
                elif descarga.http == 200:
                    contenido = descarga.contenido
                    if not isinstance(contenido, bytes):
                        raise TypeError("Se requieren bytes.")
                    validar(contenido)
                    descripcion = describir(contenido) if describir else {}
                    if not isinstance(descripcion, dict):
                        raise ValueError("Descripción inválida.")
                    manifiesto = dict(
                        clave=clave,
                        sha256=_hash(contenido),
                        adquirido=ahora,
                        comprobado=ahora,
                        ultima_adquisicion=ahora,
                        etag=descarga.etag,
                        last_modified=descarga.last_modified,
                        fuente=fuente,
                        descripcion=descripcion,
                        cambios={},
                    )
                    iguales = anterior and all(
                        manifiesto[k] == anterior.get(k)
                        for k in ("sha256", "fuente", "descripcion")
                    )
                    estado = "sin_cambios" if iguales else "actualizado"
                    if anterior:
                        previo = anterior.get("descripcion", {})
                        manifiesto["cambios"] = {
                            k: {"antes": previo.get(k), "despues": descripcion.get(k)}
                            for k in previo.keys() | descripcion.keys()
                            if previo.get(k) != descripcion.get(k)
                        }
                        if previo.get("metodologia") != descripcion.get("metodologia"):
                            estado = "cambio_metodologico_potencial"
                    objeto = self.ruta / "objetos" / manifiesto["sha256"]
                    if objeto.exists():
                        self._bytes(manifiesto["sha256"])
                    else:
                        _atomico(objeto, contenido)
                    if iguales:
                        for campo in ("adquirido", "version", "version_estadistica"):
                            if campo in anterior:
                                manifiesto[campo] = anterior[campo]
                    else:
                        manifiesto = self._guardar_version(manifiesto)
                else:
                    raise ValueError("Estado HTTP inesperado.")
                manifiesto["estado"] = estado
                recurso = self._recurso(contenido, estado, manifiesto)
                _atomico(self._indice(clave), _json(manifiesto))
                return recurso
            except (RuntimeError, ValueError, TypeError, KeyError, OSError) as exc:
                error = ErrorActualizacion(
                    "Error de actualización; la versión previa se conserva. Consulte local() explícitamente."
                )
                if isinstance(exc, ErrorFuente):
                    error.codigo = exc.codigo
                    error.http = exc.http
                raise error from None

    def snapshot(self, nombre: str, recursos: Iterable[Recurso]) -> Path:
        """Fija recursos exactos consumidos; rechaza claves sin versión y duplicados."""
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", nombre):
            raise ValueError("Nombre de snapshot inválido.")
        with self._escritor():
            destino = self.ruta / "snapshots" / (nombre + ".json")
            if destino.exists():
                raise FileExistsError("El snapshot ya existe.")
            registros = []
            claves = set()
            for recurso in recursos:
                registro = self.validar_recurso(recurso)
                if registro["clave"] in claves:
                    raise ValueError("Clave duplicada: snapshot ambiguo.")
                claves.add(registro["clave"])
                registros.append(registro)
            if not registros:
                raise ValueError("Snapshot vacío.")
            _atomico(
                destino,
                _json(
                    {
                        "formato": 2,
                        "creado": _ahora(),
                        "recursos": registros,
                        "software": {
                            "python": platform.python_version(),
                            "paquetes": {
                                p: version(p) for p in ["siei", "requests", "pandas", "keyring"]
                            },
                        },
                    }
                ),
            )
            return destino

    def historico(self, snapshot: str, clave: str) -> Recurso:
        """Recupera snapshots de formatos 1 y 2 sin modificar archivos históricos."""
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", snapshot):
            raise ValueError("Nombre inválido.")
        documento = json.loads((self.ruta / "snapshots" / (snapshot + ".json")).read_bytes())
        if documento.get("formato") not in (1, 2):
            raise ValueError("Formato de snapshot desconocido.")
        registros = documento["recursos"]
        claves = [m["clave"] for m in registros]
        if len(claves) != len(set(claves)):
            raise ValueError("Snapshot ambiguo: claves duplicadas.")
        for manifiesto in registros:
            self._validar_manifiesto(manifiesto)
            self._referencia(manifiesto)
        for manifiesto in registros:
            if manifiesto["clave"] == clave:
                return self._recurso(self._bytes(manifiesto["sha256"]), "snapshot", manifiesto)
        raise KeyError("Clave ausente en el snapshot.")

    def afectados(self, clave: str, sha256: str) -> list[str]:
        """Enumera snapshots registrados que fijan la versión indicada."""
        return [
            p.stem
            for p in (self.ruta / "snapshots").glob("*.json")
            if any(
                m["clave"] == clave and m["sha256"] == sha256
                for m in json.loads(p.read_bytes())["recursos"]
            )
        ]

    def auditar_objetos(self) -> dict:
        """Diagnóstico de referencias e integridad, exclusivamente de solo lectura."""
        referencias = {"vigentes": set(), "historicos": set(), "protegidos": set()}
        errores = []
        for carpeta, grupo in [
            ("cache", "vigentes"),
            ("historial", "historicos"),
            ("snapshots", "protegidos"),
        ]:
            for archivo in (self.ruta / carpeta).rglob("*.json"):
                try:
                    documento = json.loads(archivo.read_bytes())
                    registros = documento["recursos"] if carpeta == "snapshots" else [documento]
                    for registro in registros:
                        # Se conserva la referencia incluso si los bytes están corruptos.
                        sha = registro["sha256"]
                        if not re.fullmatch(r"[a-f0-9]{64}", sha):
                            raise ValueError("Hash inválido.")
                        referencias[grupo].add(sha)
                        self._validar_manifiesto(registro)
                except (OSError, ValueError, KeyError, TypeError):
                    errores.append(str(archivo.relative_to(self.ruta)))
        objetos = (
            {p.name for p in (self.ruta / "objetos").iterdir()}
            if (self.ruta / "objetos").exists()
            else set()
        )
        referenciados = set().union(*referencias.values())
        for sha in objetos:
            try:
                self._bytes(sha)
            except (ValueError, OSError):
                errores.append("objetos/" + sha)
        return {
            "simulacion": True,
            **{k: sorted(v) for k, v in referencias.items()},
            "no_referenciados": sorted(objetos - referenciados),
            "faltantes": sorted(referenciados - objetos),
            "errores": sorted(set(errores)),
            "limpieza_permitida": False,
        }
