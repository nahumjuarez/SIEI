import argparse
import hashlib
import io
import json
from pathlib import Path

import pandas as pd

from siei import Almacen, construir_catalogo, inegi
from siei.catalog import VERSION_TRANSFORMACION, auditar
from siei.storage import Descarga


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bise", required=True, type=Path)
    p.add_argument("--bie-bise", required=True, type=Path)
    p.add_argument("--equivalencias", required=True, type=Path)
    p.add_argument("--almacen", required=True, type=Path)
    args = p.parse_args()
    fuentes = [args.bise, args.bie_bise, args.equivalencias]
    hashes = {str(f.resolve()): hashlib.sha256(f.read_bytes()).hexdigest() for f in fuentes}
    for f in fuentes[:2]:
        if f.stem.rsplit("_", 1)[-1] != hashes[str(f.resolve())]:
            raise ValueError("El hash del nombre no coincide con los bytes del catálogo.")
    catalogos = {"BISE": args.bise.read_bytes(), "BIE-BISE": args.bie_bise.read_bytes()}
    eq = pd.read_excel(args.equivalencias, sheet_name="TR_EQUIVALENCIAS_BIE_BISE", dtype=str)
    informe = auditar(catalogos, eq)
    df = construir_catalogo(catalogos, eq)
    a = Almacen(args.almacen)
    fuentes_claves = []
    for f in fuentes:
        sha = hashes[str(f.resolve())]
        clave = "archivo:" + sha
        validar = (
            inegi.catalogo_a_dataframe
            if f.suffix == ".json"
            else lambda b: pd.read_excel(io.BytesIO(b))
        )
        a.obtener(
            clave,
            lambda h, f=f: Descarga(f.read_bytes()),
            validar=validar,
            ttl=None,
            fuente=str(f.resolve()),
            describir=lambda b: {"origen": "archivo previo", "adquisicion_original": "desconocida"},
        )
        fuentes_claves.append(clave)
    body = df.to_json(orient="records", force_ascii=False).encode("utf-8")
    r = a.obtener(
        "inegi:catalogo_maestro",
        lambda h: Descarga(body),
        validar=json.loads,
        describir=lambda b: {
            "fuentes_sha256": hashes,
            "fuentes_claves": fuentes_claves,
            "transformacion": VERSION_TRANSFORMACION,
            "adquisicion_original": "desconocida; importación de archivos previos",
        },
        fuente="derivado local de catálogos y tabla oficiales",
        actualizar=True,
    )
    informe["fuentes_sha256"] = hashes
    informe["maestro"] = {"filas": len(df), "sha256": r.sha256, "estado": r.estado}
    diagnostico = a.ruta / "diagnosticos"
    diagnostico.mkdir(exist_ok=True)
    destino = diagnostico / ("catalogo-" + r.sha256 + ".json")
    destino.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(informe, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
