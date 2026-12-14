"""Contratos de identidad y completitud; respuestas sintéticas, sin API real."""

import json
import tempfile
import unittest
from unittest.mock import patch

from siei import Almacen, ErrorActualizacion, banxico, inegi, worldbank
from siei.storage import Descarga
from siei.validation import valor_numerico
from tests.test_inegi import contenido
from tests.test_providers import bmx, wb


class ProviderContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)

    def test_inegi_geografia(self):
        b = contenido([{"TIME_PERIOD": "2020", "OBS_VALUE": "1", "COBER_GEO": "21"}])
        with patch("siei.providers.inegi._solicitar_json", return_value=b):
            with self.assertRaises(ValueError):
                inegi.descargar("1", area="00")
            self.assertEqual(inegi.descargar("1", area="21"), b)

    def test_inegi_geografia_no_verificable(self):
        b = contenido([{"TIME_PERIOD": "2020", "OBS_VALUE": "1"}])
        with (
            patch("siei.providers.inegi._solicitar_json", return_value=b),
            self.assertRaises(ValueError),
        ):
            inegi.descargar("1")

    def test_inegi_catalogo_especifico(self):
        b = json.dumps({"id": "CL_UNIT", "CODE": [{"value": "2", "Description": "Otro"}]}).encode()
        with patch("siei.providers.inegi._solicitar_json", return_value=b):
            with self.assertRaises(ValueError):
                inegi.descargar_catalogo("CL_UNIT", "151")
            self.assertEqual(inegi.descargar_catalogo("CL_UNIT", "2"), b)

    def test_inegi_catalogo_duplicado(self):
        b = json.dumps(
            {"id": "CL_UNIT", "CODE": [{"value": "2", "Description": "Otro"}] * 2}
        ).encode()
        with self.assertRaises(ValueError):
            inegi.catalogo_a_dataframe(b)

    def test_inegi_periodos_duplicados(self):
        b = contenido([{"TIME_PERIOD": "2020", "OBS_VALUE": "1", "COBER_GEO": "0"}] * 2)
        with (
            patch("siei.providers.inegi._solicitar_json", return_value=b),
            self.assertRaises(ValueError),
        ):
            inegi.descargar("1")

    def test_inegi_serie_vacia_valida_es_distinta_de_sin_series(self):
        b = contenido([])
        with patch("siei.providers.inegi._solicitar_json", return_value=b):
            self.assertEqual(inegi.descargar("1"), b)
            self.assertTrue(inegi.a_dataframe(b).empty)

    def test_banxico_intervalo_fuera_de_solicitud(self):
        with patch("siei.providers.banxico._adquirir", return_value=Descarga(bmx())):
            with self.assertRaises(ErrorActualizacion):
                banxico.obtener("SF1", inicio="2021-01-01", fin="2021-01-02", almacen=self.a)

    def test_banxico_fechas_duplicadas_invalidas(self):
        for observaciones in [
            [{"fecha": "31/02/2020", "dato": 1}],
            [{"fecha": "01/01/2020", "dato": 1}] * 2,
        ]:
            with self.subTest(observaciones=observaciones), self.assertRaises(ValueError):
                banxico.a_dataframe(bmx(observaciones))

    def test_conversion_rechaza_datos_no_numericos_o_precision(self):
        for valor in [True, "ND", "NaN", float("inf"), "9007199254740993", "1,23", {}, []]:
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                valor_numerico(valor, miles=True)
        self.assertEqual(valor_numerico(0), 0)
        self.assertEqual(valor_numerico("1,000.50", miles=True), 1000.5)
        self.assertIsNone(valor_numerico(None))

    def test_banxico_errores_no_se_coercionan_a_nulos(self):
        with self.assertRaises(ValueError):
            banxico.a_dataframe(bmx([{"fecha": "01/01/2020", "dato": "error"}]))

    def fila(self, **cambios):
        return {
            "indicator": {"id": "SP.POP.TOTL"},
            "country": {"id": "MX"},
            "countryiso3code": "MEX",
            "date": "2020",
            "value": 1,
            **cambios,
        }

    def obtener_wb(self, filas, **opciones):
        with patch("siei.providers.worldbank.solicitar", return_value=Descarga(wb(filas))):
            return worldbank.obtener(
                "SP.POP.TOTL", inicio=2020, fin=2020, almacen=self.a, actualizar=True, **opciones
            )

    def test_worldbank_pais_incorrecto(self):
        with self.assertRaises(ErrorActualizacion):
            self.obtener_wb([self.fila(countryiso3code="USA", country={"id": "US"})])

    def test_worldbank_indicador_incorrecto(self):
        with self.assertRaises(ErrorActualizacion):
            self.obtener_wb([self.fila(indicator={"id": "OTRO"})])

    def test_worldbank_periodo_incorrecto(self):
        with self.assertRaises(ErrorActualizacion):
            self.obtener_wb([self.fila(date="2019")])

    def test_worldbank_periodos_duplicados(self):
        with self.assertRaises(ErrorActualizacion):
            self.obtener_wb([self.fila(), self.fila()])

    def test_worldbank_pais_iso2(self):
        r = self.obtener_wb([self.fila()], pais="MX")
        self.assertEqual(len(worldbank.a_dataframe(r.contenido)), 1)

    def test_worldbank_no_adivina_iso3(self):
        f = self.fila()
        del f["countryiso3code"]
        with self.assertRaises(ErrorActualizacion):
            self.obtener_wb([f])

    def test_worldbank_intervalo_incompleto(self):
        with patch("siei.providers.worldbank.solicitar", return_value=Descarga(wb([self.fila()]))):
            with self.assertRaises(ErrorActualizacion):
                worldbank.obtener("SP.POP.TOTL", inicio=2020, fin=2021, almacen=self.a)

    def test_worldbank_total_inconsistente(self):
        b = json.loads(wb([self.fila()]))
        b[0]["total"] = 2
        with self.assertRaises(ValueError):
            worldbank.a_dataframe(json.dumps(b).encode())

    def test_worldbank_vacio_documentado(self):
        b = json.dumps([{"page": 1, "pages": 0, "total": 0}, None]).encode()
        with patch("siei.providers.worldbank.solicitar", return_value=Descarga(b)):
            r = worldbank.obtener("SP.POP.TOTL", almacen=self.a)
            self.assertTrue(worldbank.a_dataframe(r.contenido).empty)

    def test_worldbank_meta_identidad(self):
        with patch(
            "siei.providers.worldbank.solicitar", return_value=Descarga(wb([{"id": "OTRO"}]))
        ):
            with self.assertRaises(ErrorActualizacion):
                worldbank.obtener("SP.POP.TOTL", tipo="indicador", almacen=self.a)

    def test_cache_antigua_se_revalida(self):
        ruta = inegi.clave("1")
        b = contenido([{"TIME_PERIOD": "2020", "OBS_VALUE": "1", "COBER_GEO": "21"}])
        self.a.obtener(ruta, lambda h: Descarga(b), validar=lambda b: None)
        with (
            patch("requests.get", side_effect=AssertionError("Sin red")),
            self.assertRaises(ValueError),
        ):
            inegi.obtener("1", almacen=self.a, sin_conexion=True)

    def test_firma_inegi_normaliza_representacion_y_orden(self):
        a = contenido(
            [
                {"TIME_PERIOD": "2020/01", "OBS_VALUE": "12.5000", "COBER_GEO": "0"},
                {"TIME_PERIOD": "2020/02", "OBS_VALUE": "13", "COBER_GEO": "0"},
            ]
        )
        b = contenido(
            [
                {"TIME_PERIOD": "2020/02", "OBS_VALUE": "13.0", "COBER_GEO": "0"},
                {"TIME_PERIOD": "2020/01", "OBS_VALUE": "12.5", "COBER_GEO": "0"},
            ]
        )
        self.assertNotEqual(a, b)
        self.assertEqual(
            inegi.describir(a)["firma_estadistica"], inegi.describir(b)["firma_estadistica"]
        )

    def test_worldbank_preserva_entero_grande_original(self):
        b = wb([self.fila(value=9007199254740993), self.fila(date="2021", value=None)])
        df = worldbank.a_dataframe(b, numerico=False)
        self.assertEqual(df.iloc[0]["value"], 9007199254740993)
        self.assertIsInstance(df.iloc[0]["value"], int)
        with self.assertRaises(ValueError):
            worldbank.a_dataframe(b)

    def test_banxico_preserva_entero_grande_original(self):
        b = bmx([{"fecha": "01/01/2020", "dato": 9007199254740993}])
        self.assertEqual(banxico.a_dataframe(b, numerico=False).iloc[0]["dato"], 9007199254740993)
        with self.assertRaises(ValueError):
            banxico.a_dataframe(b)
