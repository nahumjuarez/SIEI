"""Punto de entrada explícito; no instala tareas programadas."""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import Almacen, actualizar_catalogo, buscar, inegi


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--almacen", required=True, type=Path)
    sub = p.add_subparsers(dest="comando", required=True)
    obtener = sub.add_parser("inegi", help="Adquirir o recuperar una serie INEGI")
    obtener.add_argument("indicador")
    obtener.add_argument("--banco", choices=sorted(inegi.BANCOS), default="BISE")
    obtener.add_argument("--area", default="00")
    mode = obtener.add_mutually_exclusive_group()
    mode.add_argument("--actualizar", action="store_true")
    mode.add_argument("--sin-conexion", action="store_true")
    obtener.add_argument("--ttl", type=float, default=86400)
    obtener.add_argument("--csv", type=Path)
    consulta = sub.add_parser("buscar", help="Buscar en el catálogo maestro previamente construido")
    consulta.add_argument("texto")
    consulta.add_argument("--banco", choices=sorted(inegi.BANCOS))
    consulta.add_argument("--ruta")
    consulta.add_argument("--geografia")
    catalogo = sub.add_parser("catalogo", help="Comprobar fuentes y reconstruir el maestro")
    modo_catalogo = catalogo.add_mutually_exclusive_group()
    modo_catalogo.add_argument("--actualizar", action="store_true")
    modo_catalogo.add_argument("--sin-conexion", action="store_true")
    args = p.parse_args(argv)
    try:
        a = Almacen(args.almacen)
        if args.comando == "inegi":
            r = inegi.obtener(
                args.indicador,
                args.area,
                args.banco,
                almacen=a,
                ttl=args.ttl,
                actualizar=args.actualizar,
                sin_conexion=args.sin_conexion,
            )
            if args.csv:
                if args.csv.exists():
                    raise FileExistsError("El destino CSV ya existe.")
                inegi.a_dataframe(r.contenido).to_csv(
                    args.csv, index=False, encoding="utf-8-sig", mode="x"
                )
            print(
                json.dumps(
                    {"estado": r.estado, "sha256": r.sha256, "clave": r.metadatos["clave"]},
                    ensure_ascii=False,
                )
            )
        elif args.comando == "catalogo":
            r = actualizar_catalogo(
                almacen=a, actualizar_fuentes=args.actualizar, sin_conexion=args.sin_conexion
            )
            print(json.dumps({"estado": r.estado, "sha256": r.sha256}, ensure_ascii=False))
        else:
            r = a.local("inegi:catalogo_maestro", ttl=None)
            c = pd.DataFrame(json.loads(r.contenido))
            df = buscar(c, args.texto, banco=args.banco, ruta=args.ruta, geografia=args.geografia)
            print(
                df[["proveedor", "banco", "id", "descripcion", "verificacion"]].to_json(
                    orient="records", force_ascii=False
                )
            )
        return 0
    except (RuntimeError, ValueError, OSError, KeyError):
        print(
            json.dumps(
                {
                    "estado": "error",
                    "detalle": "Revise parámetros, credenciales, almacén y disponibilidad; no se usó caché antigua silenciosamente.",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
