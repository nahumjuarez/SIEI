"""Pruebas sintéticas de catálogo y metodología."""

import json
import tempfile
import unittest

import pandas as pd

from siei import inegi
from siei.catalog import CAMPOS_EQ, auditar, buscar, construir
from siei.methodology import reexpresar
from siei.storage import Almacen, Descarga
from tests.test_inegi import contenido


def catalogo(filas):
    return json.dumps(
        {"id": "CL_INDICATOR", "CODE": [{"value": i, "Description": n} for i, n in filas]}
    ).encode()


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.cats = {
            "BISE": catalogo(
                [
                    ("1", "Tortilla de maíz"),
                    ("2", "Metales preciosos"),
                    ("3", "Precios medios"),
                    ("4", "Precios medios"),
                ]
            ),
            "BIE-BISE": catalogo([("1", "Otro indicador")]),
        }
        self.eq = pd.DataFrame(
            [
                ["10", "1", "", "", "", "", "Puebla", "Precios > Alimentos"],
                ["11", "1", "", "", "", "", "Oaxaca", "Manufacturas > Tortilla"],
                ["10", "2", "", "", "", "", "Nacional", "Otra ruta"],
            ],
            columns=CAMPOS_EQ,
        )
        self.c = construir(self.cats, self.eq)

    def test_no_multiplica_ni_elimina_descripciones(self):
        self.assertEqual(len(self.c), 5)
        self.assertEqual(len(self.c.iloc[0].contextos), 2)
        self.assertEqual(len(buscar(self.c, "precios medios")), 2)

    def test_unicode_frase_palabras(self):
        self.assertEqual(len(buscar(self.c, '"TORTILLA DE MAIZ"')), 1)
        self.assertEqual(len(buscar(self.c, "precios", banco="BISE")), 2 + 1)
        self.assertEqual(len(buscar(self.c, "maiz")), 1)
        self.assertEqual(len(buscar(self.c, "ma")), 0)

    def test_filtros_mismo_contexto(self):
        self.assertEqual(len(buscar(self.c, ruta="Alimentos", geografia="Puebla")), 2)
        self.assertEqual(len(buscar(self.c, ruta="Alimentos", geografia="Oaxaca")), 0)

    def test_id_exacto_bancos_distintos(self):
        self.assertEqual(len(buscar(self.c, "1")), 2)
        self.assertEqual(len(buscar(self.c, identificador="1", banco="BISE")), 1)
        self.assertTrue(buscar(self.c, "1").verificacion.eq("candidato").all())

    def test_no_inventa_metadata(self):
        with self.assertRaises(ValueError):
            buscar(self.c, frecuencia="Mensual")
        self.assertEqual(len(buscar(self.c, "ausente")), 0)
        self.assertEqual(len(buscar(self.c, "", identificador="3")), 1)

    def test_rechaza_duplicado_en_banco(self):
        with self.assertRaises(ValueError):
            construir({"BISE": catalogo([("1", "A"), ("1", "B")])})

    def test_auditoria(self):
        a = auditar(self.cats, self.eq)
        self.assertEqual(a["equivalencias"]["antiguos_con_varios_nuevos"], 1)
        self.assertEqual(a["equivalencias"]["nuevos_con_varios_antiguos"], 1)
        self.assertEqual(a["bancos"]["BISE"]["ids_sin_contexto"], 2)


class TransformTests(unittest.TestCase):
    def test_vacios_codigos_y_metadata(self):
        b = contenido(
            [
                {"TIME_PERIOD": "2020", "OBS_VALUE": None, "OBS_EXCEPTION": "ND"},
                {"TIME_PERIOD": "2021", "OBS_VALUE": "", "OBS_EXCEPTION": "NE"},
            ],
            UNIT="151",
        )
        d = inegi.a_dataframe(b, numerico=True)
        self.assertEqual(len(d), 2)
        self.assertTrue(d.valor.isna().all())
        self.assertEqual(list(d.OBS_EXCEPTION), ["ND", "NE"])
        self.assertEqual(d.attrs["series"][0]["UNIT"], "151")

    def test_no_coercion_silenciosa(self):
        with self.assertRaises(ValueError):
            inegi.a_dataframe(contenido([{"TIME_PERIOD": "1", "OBS_VALUE": "ND"}]), numerico=True)

    def test_esquema(self):
        for b in [
            b"no json",
            b"[]",
            b'{"Series":[]}',
            b'{"Series":[{}]}',
            b'{"Series":[{"INDICADOR":"1","OBSERVATIONS":[{}]}]}',
        ]:
            with self.subTest(b=b), self.assertRaises(ValueError):
                inegi.a_dataframe(b)
        self.assertTrue(inegi.a_dataframe(contenido([])).empty)

    def test_parametros(self):
        for kw in [
            {"indicador": "../a"},
            {"indicador": "1", "area": "00/token"},
            {"indicador": "1", "banco": "BIE"},
        ]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                inegi.descargar(**kw)
        with self.assertRaises(ValueError):
            inegi.descargar_catalogo("no_documentado")

    def test_firma_ignora_fecha_no_observaciones(self):
        a = inegi.describir(contenido(LASTUPDATE="ayer"))
        b = inegi.describir(contenido(LASTUPDATE="hoy"))
        self.assertEqual(a["firma_estadistica"], b["firma_estadistica"])
        self.assertEqual(a["metodologia"], b["metodologia"])
        c = inegi.describir(contenido([{"TIME_PERIOD": "2020/01", "OBS_VALUE": "13"}]))
        self.assertNotEqual(a["firma_estadistica"], c["firma_estadistica"])

    def test_reexpresion_sintetica(self):
        d = pd.DataFrame(
            {"TIME_PERIOD": ["a", "b"], "valor": [50.0, 100.0], "indicador": ["1", "1"]}
        )
        r = reexpresar(d, "a", comparable=True)
        self.assertEqual(list(r.indice_reexpresado), [100.0, 200.0])
        self.assertNotIn("indice_reexpresado", d)
        for ref in ["ausente"]:
            with self.assertRaises(ValueError):
                reexpresar(d, ref, comparable=True)
        with self.assertRaises(ValueError):
            reexpresar(d, "a", comparable=False)
        with self.assertRaises(ValueError):
            reexpresar(d.assign(valor=[0, 100]), "a", comparable=True)
        with self.assertRaises(ValueError):
            reexpresar(d.assign(indicador=["1", "2"]), "a", comparable=True)

    def test_cambios_metodologicos_sinteticos(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Almacen(tmp)
            b = contenido(BASE="2018", PONDERADORES="2022", LASTUPDATE="ayer")

            def get(body):
                return a.obtener(
                    "sintetico",
                    lambda h: Descarga(body),
                    validar=inegi.metadatos,
                    describir=inegi.describir,
                    actualizar=True,
                )

            get(b)
            a.snapshot("antes", [a.local("sintetico")])
            r = get(contenido(BASE="2018", PONDERADORES="2024"))
            self.assertEqual(r.estado, "cambio_metodologico_potencial")
            r = get(contenido(BASE="2030", PONDERADORES="2024"))
            self.assertEqual(r.estado, "cambio_metodologico_potencial")
            r = get(contenido(BASE="2030", PONDERADORES="2024", INDICADOR_NUEVO="2"))
            self.assertEqual(r.estado, "cambio_metodologico_potencial")
            self.assertEqual(a.historico("antes", "sintetico").contenido, b)
