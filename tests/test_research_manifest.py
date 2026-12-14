"""Exportaciones sintéticas con referencias exactas; no declara estándares externos."""

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from examples.manifiesto_investigacion import demostrar
from siei import Almacen


@unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Requiere siei[excel]")
class ResearchManifestTests(unittest.TestCase):
    def test_demo_preserva_a_despues_de_b(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            p = demostrar(root)
            manifiesto = json.loads(p.read_bytes())
            self.assertTrue(manifiesto["datos_sinteticos"])
            almacen = Almacen(root / "almacen_compartido")
            usado = almacen.historico(manifiesto["snapshot"]["nombre"], "sintetico:indice")
            self.assertEqual(usado.sha256, manifiesto["insumos"][0]["sha256"])
            self.assertIn(b"102", usado.contenido)
            self.assertIn(b"103", almacen.local("sintetico:indice").contenido)
            for recurso in manifiesto["exportaciones"]:
                archivo = p.parent / recurso["archivo"]
                self.assertEqual(
                    hashlib.sha256(archivo.read_bytes()).hexdigest(), recurso["sha256"]
                )
            with pd.ExcelFile(p.parent / "observaciones.xlsx") as libro:
                self.assertEqual(libro.sheet_names, ["observaciones", "metadatos", "procedencia"])

    def test_demo_no_sobrescribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                demostrar(Path(tmp))
