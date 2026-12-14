"""Integración local: importación, CLI, CSV y Excel; sin red."""

import contextlib
import importlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from siei import Almacen, inegi
from siei.__main__ import main
from siei.storage import Descarga
from tests.test_inegi import contenido


class IntegrationTests(unittest.TestCase):
    def test_importacion_no_http(self):
        with patch("requests.get", side_effect=AssertionError("Importar no debe descargar")):
            import siei

            importlib.reload(siei)
            for m in [siei.inegi, siei.banxico, siei.worldbank]:
                importlib.reload(m)

    def test_cli_exportacion_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Almacen(tmp)
            with patch("siei.providers.inegi._solicitar", return_value=Descarga(contenido())):
                inegi.obtener("1", almacen=a)
            csv = Path(tmp) / "serie.csv"
            salida = io.StringIO()
            with (
                contextlib.redirect_stdout(salida),
                patch("requests.get", side_effect=AssertionError("Sin red")),
            ):
                code = main(["--almacen", tmp, "inegi", "1", "--sin-conexion", "--csv", str(csv)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(salida.getvalue())["estado"], "reutilizado")
            self.assertEqual(len(pd.read_csv(csv)), 1)

    def test_excel_opcional(self):
        if importlib.util.find_spec("openpyxl") is None:
            self.skipTest("Instalar siei[excel]")
        with tempfile.TemporaryDirectory() as tmp:
            df = inegi.a_dataframe(contenido())
            path = Path(tmp) / "serie.xlsx"
            df.to_excel(path, index=False)
            self.assertEqual(len(pd.read_excel(path)), 1)

    def test_cli_error_ausente(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["--almacen", tmp, "inegi", "1", "--sin-conexion"]), 1)
            self.assertEqual(json.loads(err.getvalue())["estado"], "error")
