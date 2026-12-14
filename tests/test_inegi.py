"""Regresión: respuestas sintéticas, sin red."""

import json
import unittest
from unittest.mock import Mock, patch

import requests

from siei import inegi


def contenido(observaciones=None, **meta):
    return json.dumps(
        {
            "Series": [
                {
                    "INDICADOR": "1",
                    "FREQ": "8",
                    **meta,
                    "OBSERVATIONS": observaciones
                    if observaciones is not None
                    else [
                        {
                            "TIME_PERIOD": "2020/01",
                            "OBS_VALUE": "12.5",
                            "OBS_EXCEPTION": None,
                            "COBER_GEO": "0",
                        }
                    ],
                }
            ]
        }
    ).encode()


class InegiTests(unittest.TestCase):
    def test_dataframe(self):
        df = inegi.a_dataframe(contenido())
        self.assertEqual(len(df), 1)
        self.assertEqual(df.iloc[0]["indicador"], "1")
        self.assertEqual(df.iloc[0]["TIME_PERIOD"], "2020/01")
        self.assertEqual(df.iloc[0]["OBS_VALUE"], "12.5")

    @patch("siei.providers.inegi.keyring.get_password", return_value=None)
    def test_sin_credencial(self, _):
        with self.assertRaises(RuntimeError):
            inegi.descargar("1")

    @patch("siei.providers.inegi.keyring.get_password", return_value="SECRETO_SINTETICO")
    @patch("siei.providers.inegi.requests.get")
    def test_descarga_y_catalogo(self, get, _):
        get.return_value = Mock(status_code=200, content=contenido(), headers={})
        self.assertEqual(inegi.descargar("1"), contenido())
        cat = json.dumps(
            {"id": "CL_INDICATOR", "CODE": [{"value": "1", "Description": "Uno"}]}
        ).encode()
        get.return_value.content = cat
        self.assertEqual(inegi.descargar_catalogo(), cat)
        self.assertEqual(inegi.catalogo_a_dataframe(cat).iloc[0]["id"], "1")

    @patch("siei.providers.inegi.keyring.get_password", return_value="SECRETO_SINTETICO")
    @patch("siei.providers.inegi.requests.get")
    def test_errores_sanitizados(self, get, _):
        for status in [401, 403, 429, 500, 302]:
            get.return_value = Mock(status_code=status, headers={})
            with self.subTest(status=status), self.assertRaises(RuntimeError) as cm:
                inegi.descargar("1")
            self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))
        get.side_effect = requests.Timeout("URL/SECRETO_SINTETICO")
        with self.assertRaises(RuntimeError) as cm:
            inegi.descargar("1")
        self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))

    @patch("siei.providers.inegi._solicitar_json", return_value=b'{"Series": []}')
    def test_sin_series(self, _):
        with self.assertRaises(ValueError):
            inegi.descargar("1")
