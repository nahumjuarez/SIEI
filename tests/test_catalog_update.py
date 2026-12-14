"""Actualización incremental del maestro con respuestas y XLSX sintéticos."""

import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import pandas as pd

from siei import Almacen, catalog
from siei.storage import Descarga, ErrorActualizacion
from tests.test_catalog_methodology import catalogo


@unittest.skipUnless(
    importlib.util.find_spec("openpyxl"), "Instalar siei[excel] para el catálogo XLSX"
)
class CatalogUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)
        self.bancos = {
            "BISE": catalogo([("1", "Alimento sintético")]),
            "BIE-BISE": catalogo([("2", "Otro alimento")]),
        }
        tabla = pd.DataFrame(
            [["1", "2", "", "", "", "", "Ciudad sintética", "Precios > Alimentos"]],
            columns=catalog.CAMPOS_EQ,
        )
        salida = io.BytesIO()
        tabla.to_excel(salida, sheet_name="TR_EQUIVALENCIAS_BIE_BISE", index=False)
        self.xlsx = salida.getvalue()

    def respuesta(self, body, headers):
        etag = hashlib.sha256(body).hexdigest()
        return (
            Descarga(b"", 304, etag=etag)
            if headers.get("If-None-Match") == etag
            else Descarga(body, etag=etag)
        )

    def inegi(self, ruta, headers):
        banco = ruta.split("/")[-2]
        return self.respuesta(self.bancos[banco], headers)

    def tabla(self, url, *, headers):
        self.assertEqual(url, catalog.URL_EQUIVALENCIAS)
        return self.respuesta(self.xlsx, headers)

    def actualizar(self, **opciones):
        with (
            patch("siei.providers.inegi._solicitar", side_effect=self.inegi),
            patch("siei.storage.solicitar", side_effect=self.tabla),
        ):
            return catalog.actualizar_catalogo(almacen=self.a, **opciones)

    def test_construccion_y_reutilizacion_sin_http(self):
        inicial = self.actualizar()
        with patch("requests.get", side_effect=AssertionError("No debe descargar")):
            segundo = catalog.actualizar_catalogo(almacen=self.a, ttl=None)
        self.assertEqual(inicial.sha256, segundo.sha256)
        self.assertEqual(segundo.estado, "reutilizado")
        self.assertEqual(len(segundo.metadatos["descripcion"]["insumos"]), 3)
        self.assertTrue(
            all(f["verificacion"] == "candidato" for f in json.loads(segundo.contenido))
        )

    def test_304_no_reconstruye_ni_acumula_historia(self):
        r = self.actualizar()
        cantidad = len(list((self.a.ruta / "historial").rglob("*.json")))
        with patch("siei.catalog.construir", side_effect=AssertionError("Sin reconstrucción")):
            segundo = self.actualizar(actualizar_fuentes=True)
        self.assertEqual(segundo.sha256, r.sha256)
        self.assertEqual(len(list((self.a.ruta / "historial").rglob("*.json"))), cantidad)

    def test_cambio_insumo_reconstruye(self):
        r = self.actualizar()
        self.bancos["BISE"] = catalogo([("1", "Alimento sintético"), ("3", "Nuevo alimento")])
        s = self.actualizar(actualizar_fuentes=True)
        self.assertNotEqual(r.sha256, s.sha256)
        self.assertEqual(len(json.loads(s.contenido)), 3)

    def test_cambio_transformacion_reconstruye_con_mismos_bytes(self):
        r = self.actualizar()
        with patch("siei.catalog.VERSION_TRANSFORMACION", "version-sintetica-nueva"):
            s = self.actualizar(ttl=None)
        self.assertEqual(r.sha256, s.sha256)
        self.assertNotEqual(r.metadatos["version"], s.metadatos["version"])

    def test_error_fuente_conserva_maestro(self):
        r = self.actualizar()
        self.bancos["BISE"] = b"error"
        with self.assertRaises(ErrorActualizacion):
            self.actualizar(actualizar_fuentes=True)
        self.assertEqual(self.a.local("inegi:catalogo_maestro").contenido, r.contenido)

    def test_error_xlsx_conserva_maestro(self):
        r = self.actualizar()
        self.xlsx = b"no es XLSX"
        with self.assertRaises(ErrorActualizacion):
            self.actualizar(actualizar_fuentes=True)
        self.assertEqual(self.a.local("inegi:catalogo_maestro").contenido, r.contenido)

    def test_offline_no_consulta_fuentes(self):
        r = self.actualizar()
        with patch("requests.get", side_effect=AssertionError("Sin red")):
            s = catalog.actualizar_catalogo(almacen=self.a, sin_conexion=True)
        self.assertEqual(r.sha256, s.sha256)

    def test_rutas_inseguras_zip_no_se_aceptan(self):
        salida = io.BytesIO()
        with zipfile.ZipFile(salida, "w") as archivo:
            archivo.writestr("../fuera.xml", "sintetico")
        with self.assertRaises(ValueError):
            catalog._equivalencias(salida.getvalue())

    def test_cli_catalogo_sin_conexion(self):
        import contextlib

        from siei.__main__ import main

        self.actualizar()
        with (
            contextlib.redirect_stdout(io.StringIO()) as salida,
            patch("requests.get", side_effect=AssertionError("Sin HTTP")),
        ):
            codigo = main(["--almacen", self.tmp.name, "catalogo", "--sin-conexion"])
        self.assertEqual(codigo, 0)
        self.assertEqual(json.loads(salida.getvalue())["estado"], "reutilizado")

    def test_cambio_de_orden_conserva_contenido_canonico(self):
        self.bancos["BISE"] = catalogo([("3", "Tres"), ("1", "Uno")])
        original = self.actualizar()
        self.bancos["BISE"] = catalogo([("1", "Uno"), ("3", "Tres")])
        reordenado = self.actualizar(actualizar_fuentes=True)
        self.assertEqual(original.sha256, reordenado.sha256)
        self.assertNotEqual(original.metadatos["version"], reordenado.metadatos["version"])
        self.assertEqual(
            original.metadatos["version_estadistica"], reordenado.metadatos["version_estadistica"]
        )

    def test_xlsx_expansion_declarada_excesiva_se_rechaza(self):
        import struct

        salida = io.BytesIO()
        with zipfile.ZipFile(salida, "w") as archivo:
            archivo.writestr("documento.xml", "sintetico")
        datos = bytearray(salida.getvalue())
        cabecera = datos.index(b"PK\x01\x02")
        struct.pack_into("<I", datos, cabecera + 24, 100 * 1024 * 1024 + 1)
        with self.assertRaises(ValueError):
            catalog._equivalencias(bytes(datos))
