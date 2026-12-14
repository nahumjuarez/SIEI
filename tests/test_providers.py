"""Conectores nuevos: contratos sintéticos, sin acceso de red."""

import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from siei import Almacen, ErrorActualizacion, banxico, worldbank
from siei.storage import Descarga, solicitar


def wb(rows, pages=1):
    return json.dumps([{"page": 1, "pages": pages, "total": len(rows)}, rows]).encode()


def bmx(datos=None):
    return json.dumps(
        {
            "bmx": {
                "series": [
                    {
                        "idSerie": "SF1",
                        "titulo": "Sintética",
                        "datos": datos
                        if datos is not None
                        else [
                            {"fecha": "01/01/2020", "dato": "1,234.5"},
                            {"fecha": "02/01/2020", "dato": "N/E"},
                        ],
                    }
                ]
            }
        }
    ).encode()


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)

    @patch("siei.providers.banxico.keyring.get_password", return_value="SECRETO_SINTETICO")
    @patch("siei.providers.banxico.solicitar")
    def test_banxico(self, get, key):
        get.return_value = Descarga(bmx())
        r = banxico.obtener("SF1", almacen=self.a, inicio="2020-01-01", fin="2020-01-02")
        d = banxico.a_dataframe(r.contenido)
        self.assertEqual(d.iloc[0].valor, 1234.5)
        self.assertTrue(d.valor.isna().iloc[1])
        self.assertEqual(d.iloc[1].dato, "N/E")
        self.assertNotIn("SECRETO_SINTETICO", json.dumps(r.metadatos))
        self.assertIn("Bmx-Token", get.call_args.kwargs["headers"])
        self.assertNotIn("SECRETO_SINTETICO", get.call_args.args[0])

    @patch("siei.providers.banxico.keyring.get_password", return_value=None)
    def test_banxico_sin_token(self, key):
        with self.assertRaises(ErrorActualizacion):
            banxico.obtener("SF1", almacen=self.a)

    def test_banxico_metadatos(self):
        b = json.dumps({"bmx": {"series": [{"idSerie": "SF1", "titulo": "Sintética"}]}}).encode()
        with patch("siei.providers.banxico._adquirir", return_value=Descarga(b)):
            self.assertEqual(banxico.obtener("SF1", metadatos=True, almacen=self.a).contenido, b)
        with self.assertRaises(ValueError):
            banxico.a_dataframe(b)

    def test_banxico_vacio(self):
        self.assertTrue(banxico.a_dataframe(bmx([])).empty)

    def test_validacion_parametros(self):
        for kwargs in [
            {"serie": "SF1/otro"},
            {"serie": "SF1", "inicio": "2020-01-01"},
            {"serie": "SF1", "inicio": "2021-01-01", "fin": "2020-01-01"},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                banxico.obtener(**kwargs, almacen=self.a)
        for kwargs in [
            {"indicador": "../a"},
            {"indicador": "SP.POP.TOTL", "inicio": 2020},
            {"indicador": "x", "pais": "all" + "/"},
            {"indicador": "x", "tipo": "invalido"},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                worldbank.obtener(**kwargs, almacen=self.a)

    @patch("siei.providers.worldbank.solicitar")
    def test_worldbank_y_offline(self, get):
        body = wb(
            [
                {
                    "indicator": {"id": "SP.POP.TOTL"},
                    "country": {"id": "MX"},
                    "countryiso3code": "MEX",
                    "date": "2020",
                    "value": None,
                }
            ]
        )
        get.return_value = Descarga(body)
        r = worldbank.obtener("SP.POP.TOTL", inicio=2020, fin=2020, almacen=self.a)
        self.assertTrue(worldbank.a_dataframe(r.contenido)["value"].isna().all())
        worldbank.obtener("SP.POP.TOTL", inicio=2020, fin=2020, almacen=self.a, sin_conexion=True)
        get.assert_called_once()

    def test_worldbank_metadatos(self):
        with patch(
            "siei.providers.worldbank.solicitar",
            return_value=Descarga(wb([{"id": "MEX", "name": "Mexico"}])),
        ):
            r = worldbank.obtener("SP.POP.TOTL", tipo="pais", almacen=self.a)
            self.assertEqual(worldbank.a_dataframe(r.contenido).iloc[0]["id"], "MEX")

    def test_no_trunca_paginacion(self):
        with patch("siei.providers.worldbank.solicitar", return_value=Descarga(wb([], 2))):
            with self.assertRaises(ErrorActualizacion):
                worldbank.obtener("x", almacen=self.a)
        for body in [b"<html>", b'[{"message":[]}]', b"[{},null]"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                worldbank.a_dataframe(body)

    @patch("siei.storage.requests.get")
    def test_transporte_sanitizado(self, get):
        get.side_effect = requests.Timeout("SECRETO_SINTETICO")
        with self.assertRaises(RuntimeError) as cm:
            solicitar("https://ejemplo.invalid")
        self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))
        get.side_effect = None
        for status in [401, 429, 500, 302]:
            get.return_value = Mock(status_code=status)
            with self.subTest(status=status), self.assertRaises(RuntimeError):
                solicitar("https://ejemplo.invalid")
