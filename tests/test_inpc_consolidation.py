"""Regresiones CON-001 con originales sintéticos y almacenes temporales."""

import csv
import io
import tempfile
import unittest
from unittest.mock import Mock, patch

from siei import Almacen, inpc
from siei.storage import Descarga
from tests.test_inpc import csv_sintetico


def lote_sintetico(nombres):
    columnas = [
        list(csv.reader(io.StringIO(csv_sintetico(serie=sid, generico=n).decode("cp1252"))))
        for sid, n in nombres.items()
    ]
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida)
    for filas in zip(*columnas, strict=True):
        primera = filas[0]
        if (
            len(primera) == 2
            and primera[0] != "Instituto Nacional de Estadística y Geografía"
            and not primera[0].startswith("Fecha de consulta:")
        ):
            escritor.writerow([primera[0], *(f[1] for f in filas)])
        else:
            escritor.writerow(primera)
    return salida.getvalue().encode("cp1252")


def archivos(almacen):
    return {str(p): p.read_bytes() for p in almacen.ruta.rglob("*") if p.is_file()}


class DescriptorContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)

    def test_sin_contexto_no_inventa_generico(self):
        for nombre in ("Tortilla de maíz", "Pasteles, pastelillos, pan dulce"):
            with self.subTest(nombre=nombre):
                raw = csv_sintetico(generico=nombre)
                meta = inpc.metadatos(raw)
                self.assertIsNone(meta["generico"])
                self.assertFalse(meta["generico_verificado"])
                self.assertIn(nombre, meta["titulo"])
                self.assertTrue(meta["ruta"].endswith(nombre))
                self.assertIsNone(inpc.a_dataframe(raw).attrs["serie"]["generico"])
                d = inpc.describir(raw)
                self.assertIsNone(d["metodologia"]["generico"])
                self.assertEqual(d["firma_algoritmo"], "inpc.csv.decimal.v2")

    def test_contexto_completo_y_descriptor_determinista(self):
        for nombre in ("Tortilla de maíz", "Pasteles, pastelillos, pan dulce"):
            with self.subTest(nombre=nombre):
                raw = csv_sintetico(generico=nombre)
                meta = inpc.metadatos(raw, generico=nombre)
                self.assertEqual(meta["generico"], nombre)
                self.assertTrue(meta["generico_verificado"])
                d = inpc.describir(raw, genericos={"123": nombre})
                self.assertEqual(d["metodologia"]["generico"], nombre)
                self.assertEqual(d, inpc.describir(raw, genericos={"123": nombre}))
                otra_fecha = raw.replace(b"01/01/2026", b"02/01/2026")
                self.assertEqual(d, inpc.describir(otra_fecha, genericos={"123": nombre}))
                self.assertNotEqual(
                    d["firma_estadistica"], inpc.describir(raw)["firma_estadistica"]
                )
                otra_cifra = raw.replace(b"100.000000000000", b"101.000000000000")
                self.assertNotEqual(
                    d["firma_estadistica"],
                    inpc.describir(otra_cifra, genericos={"123": nombre})["firma_estadistica"],
                )

    def test_individual_propaga_contexto_y_offline_no_reescribe(self):
        nombre = "Pasteles, pastelillos, pan dulce"
        raw = csv_sintetico(generico=nombre)
        opciones = dict(
            generico=nombre, ciudad="Puebla, Pue.", inicio=2001, fin=2001, almacen=self.a
        )
        with patch("requests.post", return_value=Mock(status_code=200, content=raw, headers={})):
            r = inpc.obtener("123", **opciones)
        self.assertEqual(r.metadatos["descripcion"]["metodologia"]["generico"], nombre)
        self.assertEqual(r.contenido, raw)
        antes = archivos(self.a)
        with patch("requests.post", side_effect=AssertionError("Sin HTTP")):
            offline = inpc.obtener("123", sin_conexion=True, **opciones)
        self.assertEqual(offline.metadatos, r.metadatos)
        self.assertEqual(antes, archivos(self.a))

    def test_lote_propaga_cada_nombre_y_ordena_contextos(self):
        nombres = {"123": "Pasteles, pastelillos, pan dulce", "456": "Tortilla de maíz"}
        raw = lote_sintetico(nombres)
        fichas = [dict(serie=sid, generico=n, ciudad="Puebla, Pue.") for sid, n in nombres.items()]
        with patch("requests.post", return_value=Mock(status_code=200, content=raw, headers={})):
            r = inpc.obtener_lote(fichas, inicio=2001, fin=2001, almacen=self.a)
        d = r.metadatos["descripcion"]
        self.assertEqual(d["firma_algoritmo"], "inpc.csv.lote.decimal.v2")
        for sid, nombre in nombres.items():
            self.assertEqual(d["metodologia"][sid]["generico"], nombre)
            self.assertTrue(d["metodologia"][sid]["generico_verificado"])
        self.assertEqual(d, inpc.describir(raw, genericos=dict(reversed(list(nombres.items())))))
        self.assertEqual(r.contenido, raw)
        with patch("requests.post", side_effect=AssertionError("Sin HTTP")):
            self.assertEqual(
                inpc.obtener_lote(
                    fichas, inicio=2001, fin=2001, almacen=self.a, sin_conexion=True
                ).metadatos,
                r.metadatos,
            )

    def test_contexto_incompleto_o_invalido_se_rechaza(self):
        raw = lote_sintetico({"123": "A", "456": "B"})
        for contexto in (
            {"123": "A"},
            {"123": "A", "456": "B", "789": "C"},
            [],
            {"123": "", "456": "B"},
            {"123": None, "456": "B"},
        ):
            with self.subTest(contexto=contexto), self.assertRaises(ValueError):
                inpc.describir(raw, genericos=contexto)

    def test_recurso_legacy_offline_no_migra_descriptor_ni_snapshot(self):
        nombre = "Pasteles, pastelillos, pan dulce"
        raw = csv_sintetico(generico=nombre)
        clave = inpc.clave("123", 2001, 2001)
        previo = self.a.obtener(
            clave,
            lambda h: Descarga(raw),
            validar=lambda b: None,
            describir=lambda b: {
                "firma_algoritmo": "inpc.csv.decimal.v1",
                "metodologia": {"generico": "pan dulce"},
            },
        )
        self.a.snapshot("anterior", [previo])
        antes = archivos(self.a)
        with patch("requests.post", side_effect=AssertionError("Sin HTTP")):
            r = inpc.obtener(
                "123",
                generico=nombre,
                ciudad="Puebla, Pue.",
                inicio=2001,
                fin=2001,
                almacen=self.a,
                sin_conexion=True,
            )
        self.assertEqual(r.metadatos["descripcion"], previo.metadatos["descripcion"])
        self.assertEqual(
            self.a.historico("anterior", clave).metadatos["descripcion"],
            previo.metadatos["descripcion"],
        )
        self.assertEqual(antes, archivos(self.a))
