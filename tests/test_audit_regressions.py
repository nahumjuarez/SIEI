"""Regresiones de la auditoría: casos sintéticos que deben proteger la versión consumida."""

import json
import tempfile
import unittest

from siei import Almacen, banxico
from siei.storage import Descarga


class AuditRegressionTests(unittest.TestCase):
    def test_snapshot_fija_recurso_consumido_aunque_cache_cambie(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Almacen(tmp)
            original = a.obtener("serie", lambda h: Descarga(b"A"), validar=lambda b: None)
            a.obtener("serie", lambda h: Descarga(b"B"), validar=lambda b: None, actualizar=True)
            a.snapshot("consumido", [original])
            self.assertEqual(a.historico("consumido", "serie").contenido, b"A")

    def test_304_no_crea_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Almacen(tmp)
            a.obtener("serie", lambda h: Descarga(b"A", etag="v1"), validar=lambda b: None)
            a.obtener(
                "serie", lambda h: Descarga(b"", 304), validar=lambda b: None, actualizar=True
            )
            self.assertEqual(len(list((a.ruta / "historial").rglob("*.json"))), 1)

    def test_banxico_numeros_no_se_pierden(self):
        body = json.dumps(
            {
                "bmx": {
                    "series": [
                        {
                            "idSerie": "SF1",
                            "datos": [
                                {"fecha": "01/01/2020", "dato": 12.5},
                                {"fecha": "02/01/2020", "dato": "13.5"},
                            ],
                        }
                    ]
                }
            }
        ).encode()
        self.assertEqual(list(banxico.a_dataframe(body)["valor"]), [12.5, 13.5])
