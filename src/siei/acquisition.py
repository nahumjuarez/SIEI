"""Adquisición secuencial reanudable sobre Almacen, sin conocer proveedores.

El plan fija consultas y contratos de validación; los callbacks no se serializan.
Los checkpoints internos protegen referencias exactas y no son el snapshot científico.
Este módulo no hace peticiones HTTP, no infiere reintentos ni repara recursos.
"""

import hashlib
import json
import math
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .storage import ErrorActualizacion, ErrorFuente

_CAMPOS = {"clave", "consulta", "validacion"}
_ESTADOS = {"pendiente", "en_curso", "completada", "espera_reintento", "bloqueada", "fallida"}
_SECRETOS = {"token", "password", "authorization", "bmx-token", "secret", "credenciales"}


def _json(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _sin_secretos(obj):
    if isinstance(obj, dict):
        if any(not isinstance(k, str) or k.casefold() in _SECRETOS for k in obj):
            raise ValueError("El plan solo admite claves de texto sin credenciales.")
        for v in obj.values():
            _sin_secretos(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _sin_secretos(v)


def crear_plan(tareas):
    """Fija tareas JSON únicas: clave, consulta y validacion (con versión explícita).

    consulta contiene proveedor, sistema, canal y parametros. El orden de tareas
    es parte del plan; reordenar claves de los objetos no altera sus identidades.
    Nunca incluir credenciales, URLs autenticadas o funciones en los argumentos.
    """
    if not isinstance(tareas, (list, tuple)) or not tareas:
        raise ValueError("Se requiere una secuencia no vacía de tareas.")
    filas, ids, claves = [], set(), set()
    for tarea in tareas:
        if not isinstance(tarea, dict) or set(tarea) != _CAMPOS:
            raise ValueError("Cada tarea requiere clave, consulta y validacion.")
        clave, consulta, validacion = (tarea[c] for c in ("clave", "consulta", "validacion"))
        if not isinstance(clave, str) or not clave.strip() or clave != clave.strip():
            raise ValueError("Clave de recurso inválida.")
        if not isinstance(consulta, dict) or set(consulta) != {
            "proveedor",
            "sistema",
            "canal",
            "parametros",
        }:
            raise ValueError("Consulta sin identidad explícita.")
        if any(
            not isinstance(consulta[k], str) or not consulta[k].strip()
            for k in ("proveedor", "sistema", "canal")
        ) or not isinstance(consulta["parametros"], dict):
            raise ValueError("Consulta inválida.")
        if (
            not isinstance(validacion, dict)
            or not isinstance(validacion.get("version"), str)
            or not validacion["version"].strip()
        ):
            raise ValueError("Se requiere una versión del contrato de validación.")
        _sin_secretos(tarea)
        try:
            original = _json(tarea)
        except (ValueError, TypeError):
            raise ValueError("La tarea debe contener JSON finito.") from None
        identidad = hashlib.sha256(original).hexdigest()
        if identidad in ids or clave in claves:
            raise ValueError("Tarea o clave de recurso duplicada.")
        ids.add(identidad)
        claves.add(clave)
        filas.append({"id": identidad, **json.loads(original)})
    plan = {"formato": "siei.adquisicion.plan.v1", "tareas": filas}
    return {"id": hashlib.sha256(_json(plan)).hexdigest(), **plan}


def _guardar(path, documento):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, nombre = tempfile.mkstemp(prefix=".progreso-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as archivo:
            archivo.write(_json(documento))
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(nombre, path)
    finally:
        Path(nombre).unlink(missing_ok=True)


@contextmanager
def _bloqueo(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as archivo:
        archivo.seek(0, os.SEEK_END)
        if archivo.tell() == 0:
            archivo.write(b"0")
            archivo.flush()
        archivo.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(archivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Trabajo ocupado por otro ejecutor.") from None
        try:
            yield
        finally:
            archivo.seek(0)
            if os.name == "nt":
                msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(archivo.fileno(), fcntl.LOCK_UN)


def _cargar(path, plan, maximo, politica):
    if not path.exists():
        return {
            "formato": "siei.adquisicion.progreso.v1",
            "plan": plan,
            "max_intentos": maximo,
            "politica": politica,
            "estado": "incompleta",
            "tareas": {
                t["id"]: {
                    "estado": "pendiente",
                    "intentos": 0,
                    "recurso": None,
                    "diagnostico": None,
                    "reanudar_desde": None,
                }
                for t in plan["tareas"]
            },
            "snapshot": None,
        }
    try:
        d = json.loads(path.read_bytes())
        if not isinstance(d, dict) or set(d) != {
            "formato",
            "plan",
            "max_intentos",
            "politica",
            "estado",
            "tareas",
            "snapshot",
        }:
            raise ValueError
        if (
            d["formato"] != "siei.adquisicion.progreso.v1"
            or _json(d["plan"]) != _json(plan)
            or type(d["max_intentos"]) is not int
            or d["max_intentos"] != maximo
            or d["politica"] != politica
        ):
            raise ValueError
        if not isinstance(d["tareas"], dict) or set(d["tareas"]) != {
            t["id"] for t in plan["tareas"]
        }:
            raise ValueError
        for tarea in plan["tareas"]:
            estado = d["tareas"][tarea["id"]]
            if not isinstance(estado, dict) or set(estado) != {
                "estado",
                "intentos",
                "recurso",
                "diagnostico",
                "reanudar_desde",
            }:
                raise ValueError
            if (
                estado["estado"] not in _ESTADOS
                or type(estado["intentos"]) is not int
                or not 0 <= estado["intentos"] <= maximo
            ):
                raise ValueError
            referencia = estado["recurso"]
            if estado["estado"] == "completada":
                if not isinstance(referencia, dict) or set(referencia) != {
                    "checkpoint",
                    "clave",
                    "sha256",
                    "version",
                }:
                    raise ValueError
                if (
                    referencia["checkpoint"] != _checkpoint(plan, tarea)
                    or referencia["clave"] != tarea["clave"]
                ):
                    raise ValueError
                if not isinstance(referencia["sha256"], str) or not re.fullmatch(
                    r"[a-f0-9]{64}", referencia["sha256"]
                ):
                    raise ValueError
                if referencia["version"] is not None and (
                    not isinstance(referencia["version"], str)
                    or not re.fullmatch(r"[a-f0-9]{64}", referencia["version"])
                ):
                    raise ValueError
            elif referencia is not None:
                raise ValueError
            if estado["estado"] == "espera_reintento":
                if (
                    isinstance(estado["reanudar_desde"], bool)
                    or not isinstance(estado["reanudar_desde"], (int, float))
                    or not math.isfinite(estado["reanudar_desde"])
                ):
                    raise ValueError
            elif estado["reanudar_desde"] is not None:
                raise ValueError
            diagnostico = estado["diagnostico"]
            if diagnostico is not None:
                if (
                    not isinstance(diagnostico, dict)
                    or set(diagnostico) != {"codigo", "http"}
                    or diagnostico["codigo"]
                    not in {
                        "conexion",
                        "http",
                        "respuesta_invalida",
                        "serie",
                        "generico",
                        "geografia",
                        "periodicidad",
                        "referencia",
                        "cobertura",
                        "actualizacion",
                        "desconocido",
                        "validacion",
                        "presupuesto",
                    }
                ):
                    raise ValueError
                if diagnostico["http"] is not None and (
                    type(diagnostico["http"]) is not int or not 100 <= diagnostico["http"] <= 599
                ):
                    raise ValueError
        completa = all(t["estado"] == "completada" for t in d["tareas"].values())
        if d["estado"] != ("completa" if completa else "incompleta"):
            raise ValueError
        snapshot = d["snapshot"]
        if snapshot is not None:
            if not isinstance(snapshot, dict) or set(snapshot) != {
                "nombre",
                "parcial",
                "tareas",
                "archivo",
                "sha256",
            }:
                raise ValueError
            if (
                not isinstance(snapshot["nombre"], str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", snapshot["nombre"])
                or type(snapshot["parcial"]) is not bool
            ):
                raise ValueError
            completadas = [
                t["id"] for t in plan["tareas"] if d["tareas"][t["id"]]["estado"] == "completada"
            ]
            seleccion = snapshot["tareas"]
            if (
                not isinstance(seleccion, list)
                or not seleccion
                or len(set(seleccion)) != len(seleccion)
                or seleccion != [t for t in completadas if t in seleccion]
            ):
                raise ValueError
            if snapshot["parcial"]:
                if len(seleccion) == len(plan["tareas"]):
                    raise ValueError
            elif not completa or seleccion != completadas:
                raise ValueError
            if (
                not isinstance(snapshot["archivo"], str)
                or not snapshot["archivo"]
                or Path(snapshot["archivo"]).is_absolute()
                or ".." in Path(snapshot["archivo"]).parts
            ):
                raise ValueError
            if not isinstance(snapshot["sha256"], str) or not re.fullmatch(
                r"[a-f0-9]{64}", snapshot["sha256"]
            ):
                raise ValueError
        return d
    except (ValueError, KeyError, TypeError):
        raise ValueError("Progreso inválido o incompatible; no se reemplazó.") from None


def _diagnostico(error):
    permitidos = {
        "conexion",
        "http",
        "respuesta_invalida",
        "serie",
        "generico",
        "geografia",
        "periodicidad",
        "referencia",
        "cobertura",
        "actualizacion",
    }
    if isinstance(error, (ErrorFuente, ErrorActualizacion)):
        codigo = error.codigo if error.codigo in permitidos else "desconocido"
        http = (
            error.http
            if isinstance(error.http, int)
            and not isinstance(error.http, bool)
            and 100 <= error.http <= 599
            else None
        )
        return {"codigo": codigo, "http": http}
    return {"codigo": "desconocido", "http": None}


def _checkpoint(plan, tarea):
    return "trabajo_" + plan["id"] + "_" + tarea["id"]


def _referencia(recurso, checkpoint):
    m = recurso.metadatos
    return {
        "checkpoint": checkpoint,
        "clave": m["clave"],
        "sha256": m["sha256"],
        "version": m.get("version"),
    }


def _validar(tarea, recurso, almacen, validar):
    almacen.validar_recurso(recurso)
    if recurso.metadatos["clave"] != tarea["clave"]:
        raise ValueError("El recurso pertenece a otra consulta.")
    validar(tarea, recurso)


def _recuperar(plan, tarea, estado, almacen, validar):
    nombre = _checkpoint(plan, tarea)
    try:
        recurso = almacen.historico(nombre, tarea["clave"])
    except FileNotFoundError as exc:
        # Solo la ausencia del checkpoint permite reconciliar caché. Un objeto
        # o registro histórico ausente es corrupción y nunca permite sustitución.
        if estado["recurso"] is not None or Path(exc.filename or "").name != nombre + ".json":
            raise
        try:
            recurso = almacen.local(tarea["clave"], ttl=None)
        except FileNotFoundError as local_exc:
            if Path(local_exc.filename or "").name:
                raise
            return None
        _validar(tarea, recurso, almacen, validar)
        almacen.snapshot(nombre, [recurso])
    _validar(tarea, recurso, almacen, validar)
    referencia = _referencia(recurso, nombre)
    if estado["recurso"] is not None and referencia != estado["recurso"]:
        raise ValueError("Referencia exacta discrepante; no se sustituyó.")
    return recurso


def _verificar_snapshot(documento, almacen):
    registro = documento["snapshot"]
    if registro is None:
        return
    path = (almacen.ruta / registro["archivo"]).resolve()
    if (
        not path.is_relative_to(almacen.ruta)
        or hashlib.sha256(path.read_bytes()).hexdigest() != registro["sha256"]
    ):
        raise ValueError("Snapshot registrado alterado; no se sustituyó.")
    for tarea in documento["plan"]["tareas"]:
        if tarea["id"] in registro["tareas"]:
            recurso = almacen.historico(registro["nombre"], tarea["clave"])
            esperado = documento["tareas"][tarea["id"]]["recurso"]
            if _referencia(recurso, esperado["checkpoint"]) != esperado:
                raise ValueError("Snapshot registrado con referencia discrepante.")


def _finalizar_snapshot(nombre, recursos, almacen, documento, parcial):
    registro = documento["snapshot"]
    if registro is not None and registro["nombre"] == nombre:
        actuales = [
            t["id"]
            for t in documento["plan"]["tareas"]
            if documento["tareas"][t["id"]]["estado"] == "completada"
        ]
        if registro["tareas"] != actuales or registro["parcial"] != parcial:
            raise ValueError("El alcance cambió; se requiere otro nombre de snapshot.")
        _verificar_snapshot(documento, almacen)
        return registro
    try:
        path = almacen.snapshot(nombre, recursos)
    except FileExistsError:
        # No se adopta un snapshot ajeno, ni uno creado antes de interrumpirse
        # la escritura de su recibo. Ese caso requiere revisión explícita.
        raise ValueError("Snapshot existente sin recibo compatible; no se adoptó.") from None
    return {
        "nombre": nombre,
        "parcial": parcial,
        "tareas": [
            t["id"]
            for t in documento["plan"]["tareas"]
            if documento["tareas"][t["id"]]["estado"] == "completada"
        ],
        "archivo": path.relative_to(almacen.ruta).as_posix(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def ejecutar(
    plan,
    *,
    almacen,
    progreso,
    adquirir,
    validar,
    max_intentos=1,
    reintentar=None,
    esperar=time.sleep,
    reloj=time.time,
    politica="detener.v1",
    snapshot=None,
    permitir_parcial=False,
):
    """Ejecuta o reconcilia un plan, una tarea cada vez, con callbacks explícitos.

    adquirir(tarea, almacen) -> Recurso; validar(tarea, recurso) rechaza errores.
    reintentar(tarea, diagnostico, intento) -> segundos o None solo se consulta
    para errores tipificados de conexión/HTTP. No existe política HTTP implícita.
    max_intentos cuenta intentos iniciados, incluso interrumpidos. Cambiar el plan,
    presupuesto o versión de política exige otro manifiesto. El manifiesto no se
    comparte con snapshots científicos; checkpoints trabajo_* son operativos.
    El primer fallo terminal o bloqueo detiene nuevas adquisiciones del trabajo,
    también al reanudar. Se permite recuperar/revalidar recursos ya disponibles.
    Los estados fallida/bloqueada requieren revisión y no se reintentan al reanudar.
    Si se interrumpe después de crear el snapshot final pero antes de persistir su
    recibo, se rechaza su adopción automática: requiere revisión explícita.

    """
    try:
        reconstruido = crear_plan([{k: t[k] for k in _CAMPOS} for t in plan["tareas"]])
        if reconstruido != plan:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ValueError("Plan inválido o modificado.") from None
    path = Path(progreso).expanduser()
    if (
        not path.is_absolute()
        or isinstance(max_intentos, bool)
        or not isinstance(max_intentos, int)
        or max_intentos < 1
    ):
        raise ValueError("Se requiere progreso absoluto y presupuesto entero positivo.")
    if (
        not isinstance(politica, str)
        or not politica.strip()
        or not isinstance(permitir_parcial, bool)
    ):
        raise ValueError("Política de ejecución inválida.")
    if snapshot is not None and (
        not isinstance(snapshot, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", snapshot)
    ):
        raise ValueError("Nombre de snapshot inválido.")
    with _bloqueo(path):
        d = _cargar(path, plan, max_intentos, politica)
        _verificar_snapshot(d, almacen)
        recursos = []
        detenida = any(t["estado"] in ("fallida", "bloqueada") for t in d["tareas"].values())
        for tarea in plan["tareas"]:
            estado = d["tareas"][tarea["id"]]
            if estado["estado"] in ("fallida", "bloqueada"):
                continue
            recurso = _recuperar(plan, tarea, estado, almacen, validar)
            if recurso is None and detenida:
                continue
            if recurso is None:
                while estado["intentos"] < max_intentos:
                    if estado["estado"] == "espera_reintento":
                        restante = max(0, estado["reanudar_desde"] - reloj())
                        if restante:
                            esperar(restante)
                    estado.update(
                        estado="en_curso", intentos=estado["intentos"] + 1, reanudar_desde=None
                    )
                    _guardar(path, d)
                    try:
                        recurso = adquirir(tarea, almacen)
                    except Exception as exc:
                        diagnostico = _diagnostico(exc)
                        estado.update(estado="fallida", diagnostico=diagnostico)
                        if (
                            reintentar is not None
                            and diagnostico["codigo"] in ("conexion", "http")
                            and estado["intentos"] < max_intentos
                        ):
                            demora = reintentar(tarea, diagnostico.copy(), estado["intentos"])
                            if demora is not None:
                                if (
                                    isinstance(demora, bool)
                                    or not isinstance(demora, (int, float))
                                    or not math.isfinite(demora)
                                    or demora < 0
                                ):
                                    raise ValueError("Espera de reintento inválida.") from None
                                estado.update(
                                    estado="espera_reintento", reanudar_desde=reloj() + demora
                                )
                        _guardar(path, d)
                        if estado["estado"] == "espera_reintento":
                            continue
                        break
                    try:
                        _validar(tarea, recurso, almacen, validar)
                    except (RuntimeError, ValueError, TypeError, KeyError):
                        estado.update(
                            estado="bloqueada", diagnostico={"codigo": "validacion", "http": None}
                        )
                        recurso = None
                        _guardar(path, d)
                        break
                    almacen.snapshot(_checkpoint(plan, tarea), [recurso])
                    break
            if recurso is not None:
                estado.update(
                    estado="completada",
                    recurso=_referencia(recurso, _checkpoint(plan, tarea)),
                    diagnostico=None,
                    reanudar_desde=None,
                )
                recursos.append(recurso)
            elif estado["estado"] == "en_curso":
                estado.update(estado="fallida", diagnostico={"codigo": "presupuesto", "http": None})
            if estado["estado"] in ("fallida", "bloqueada"):
                detenida = True
            d["estado"] = (
                "completa"
                if all(t["estado"] == "completada" for t in d["tareas"].values())
                else "incompleta"
            )
            _guardar(path, d)
        if snapshot is not None:
            parcial = d["estado"] != "completa"
            if parcial and not permitir_parcial or not recursos:
                raise ValueError("No se crea un snapshot completo de una ejecución incompleta.")
            nombre = "parcial_" + snapshot if parcial else snapshot
            d["snapshot"] = _finalizar_snapshot(nombre, recursos, almacen, d, parcial)
            _guardar(path, d)
        return json.loads(_json(d))
