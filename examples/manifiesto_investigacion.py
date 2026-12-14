"""Demostración aislada con datos sintéticos; no utiliza APIs ni investigaciones reales."""

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from siei import Almacen, inegi
from siei.storage import Descarga


def demostrar(destino: Path) -> Path:
    """Crea un directorio nuevo con almacén compartido y una investigación simulada."""
    destino = destino.resolve()
    destino.mkdir(parents=True, exist_ok=False)
    almacen = Almacen(destino / "almacen_compartido")
    investigacion = destino / "investigacion_sintetica"
    investigacion.mkdir()
    publicado = {
        "Series": [
            {
                "INDICADOR": "1",
                "FREQ": "8",
                "UNIT": "indice_sintetico",
                "OBSERVATIONS": [
                    {"TIME_PERIOD": "2020/01", "OBS_VALUE": "100", "COBER_GEO": "0"},
                    {"TIME_PERIOD": "2020/02", "OBS_VALUE": "102", "COBER_GEO": "0"},
                ],
            }
        ]
    }
    original = json.dumps(publicado).encode()
    recurso = almacen.obtener(
        "sintetico:indice",
        lambda h: Descarga(original),
        validar=inegi.metadatos,
        describir=inegi.describir,
        fuente="datos sintéticos de demostración",
    )
    datos = inegi.a_dataframe(recurso.contenido, numerico=True)
    almacen.obtener(
        "sintetico:indice",
        lambda h: Descarga(original.replace(b"102", b"103")),
        validar=inegi.metadatos,
        describir=inegi.describir,
        fuente="datos sintéticos de demostración",
        actualizar=True,
    )
    snapshot = almacen.snapshot("insumos_usados", [recurso])
    registro = almacen.validar_recurso(recurso)
    documento_snapshot = json.loads(snapshot.read_bytes())
    csv = investigacion / "observaciones.csv"
    datos.to_csv(csv, index=False, encoding="utf-8-sig", mode="x")
    metadatos = pd.DataFrame(inegi.metadatos(recurso.contenido))
    procedencia = pd.DataFrame(
        [{k: registro.get(k) for k in ["clave", "sha256", "version", "fuente", "adquirido"]}]
    )
    excel = investigacion / "observaciones.xlsx"
    with pd.ExcelWriter(excel, engine="openpyxl") as libro:
        datos.to_excel(libro, sheet_name="observaciones", index=False)
        metadatos.to_excel(libro, sheet_name="metadatos", index=False)
        procedencia.to_excel(libro, sheet_name="procedencia", index=False)
        for hoja in libro.book.worksheets:
            for fila in hoja:
                for celda in fila:
                    if isinstance(celda.value, str):
                        celda.data_type = "s"
    manifiesto = {
        "formato": "siei.investigacion.v1",
        "datos_sinteticos": True,
        "insumos": [registro],
        "snapshot": {
            "nombre": snapshot.stem,
            "sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
        },
        "periodos": list(datos["TIME_PERIOD"]),
        "software": documento_snapshot["software"],
        "referencias_metodologicas": [],
        "exportaciones": [
            {"archivo": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in [csv, excel]
        ],
        "alcance": "Fija insumos. Reproducir la investigación requiere también código, entorno y metodología.",
    }
    destino_manifiesto = investigacion / "manifiesto.json"
    with destino_manifiesto.open("x", encoding="utf-8") as archivo:
        json.dump(manifiesto, archivo, ensure_ascii=False, indent=2)
    return destino_manifiesto


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "destino", type=Path, help="Directorio nuevo para la demostración sintética"
    )
    print(demostrar(parser.parse_args().destino))


if __name__ == "__main__":
    main()
