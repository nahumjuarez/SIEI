"""Piloto oficial acotado. No importa ni modifica el proyecto IPPCN.

Los cuatro IDs se verificaron en Estructura112, base2Qdiciembre2010, rama mensual.
La adquisición inicial requiere red; --sin-conexion lee únicamente el snapshot.
"""

import argparse
import hashlib
import json
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from siei import Almacen, inpc

PILOTO = (
    ("252758", "Tortilla de maíz", "Puebla, Pue."),
    ("248127", "Tortilla de maíz", "Iguala, Gro"),
    ("252815", "Huevo", "Puebla, Pue."),
    ("248184", "Huevo", "Iguala, Gro"),
)


def ejecutar(almacen_ruta, destino, snapshot, *, sin_conexion=False):
    """Guarda una demostración de cuatro series con hashes y metadatos verificados."""
    destino = Path(destino).resolve()
    destino.mkdir(parents=True, exist_ok=False)
    almacen = Almacen(str(Path(almacen_ruta).resolve()))
    recursos, metadata, tablas, controles = [], [], [], []
    for sid, generico, ciudad in PILOTO:
        k = inpc.clave(sid, 2001, 2012)
        if sin_conexion:
            r = almacen.historico(snapshot, k)
        else:
            r = inpc.obtener(
                sid, generico=generico, ciudad=ciudad, inicio=2001, fin=2012, almacen=almacen
            )
        m = inpc.validar(
            r.contenido, serie=sid, generico=generico, ciudad=ciudad, inicio=2001, fin=2012
        )
        df = inpc.a_dataframe(r.contenido)
        df["ciudad"] = m["ciudad"]
        df["generico"] = m["generico"]
        df["base"] = m["base"]
        df["sha256_recurso"] = r.sha256
        df["version_recurso"] = r.metadatos["version"]
        # attrs describe UNA serie. La tabla conjunta conserva metadata por separado.
        df.attrs = {}
        tablas.append(df)
        controles.append(
            dict(
                serie=sid,
                generico=generico,
                ciudad=ciudad,
                observaciones=len(df),
                desde=df.TIME_PERIOD.min(),
                hasta=df.TIME_PERIOD.max(),
                valores_clave=df[df.TIME_PERIOD.isin(["2001-02", "2012-05"])][
                    ["TIME_PERIOD", "OBS_VALUE"]
                ].to_dict("records"),
            )
        )
        metadata.append(m)
        recursos.append(r)
    if not sin_conexion:
        almacen.snapshot(snapshot, recursos)
    tabla = pd.concat(tablas, ignore_index=True).sort_values(["indicador", "TIME_PERIOD"])
    csv = destino / "observaciones.csv"
    tabla.to_csv(csv, index=False, encoding="utf-8", lineterminator="\n")
    (destino / "metadatos.json").write_text(
        json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    raiz = Path(__file__).resolve().parents[1]
    estado = subprocess.run(
        ["git", "status", "--short"], cwd=raiz, capture_output=True, text=True, check=True
    ).stdout
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=raiz, capture_output=True, text=True, check=True
    ).stdout.strip()
    manifiesto = dict(
        snapshot=snapshot,
        almacen=str(almacen.ruta),
        fuente=inpc.EXPORTACION,
        referencia=inpc.BASE,
        intervalo_solicitado=[2001, 2012],
        control=controles,
        recursos=[almacen.validar_recurso(r) for r in recursos],
        software={
            "python": platform.python_version(),
            "siei": version("siei"),
            "requests": version("requests"),
            "pandas": version("pandas"),
        },
        codigo={
            p: hashlib.sha256((raiz / p).read_bytes()).hexdigest()
            for p in (
                "src/siei/providers/inpc.py",
                "src/siei/storage.py",
                "examples/inpc_piloto.py",
            )
        },
        git={"head": head, "estado": estado},
        salidas_sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (csv, destino / "metadatos.json")
        },
    )
    (destino / "manifiesto.json").write_text(
        json.dumps(manifiesto, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
    )
    return manifiesto


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--almacen", type=Path, required=True)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--sin-conexion", action="store_true")
    a = p.parse_args()
    m = ejecutar(a.almacen, a.salida, a.snapshot, sin_conexion=a.sin_conexion)
    print(
        json.dumps(
            {
                "snapshot": m["snapshot"],
                "series": len(m["control"]),
                "observaciones": sum(f["observaciones"] for f in m["control"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
