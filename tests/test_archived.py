"""Regresión archivada optativa. Solo lee el almacén proporcionado por SIEI_ARCHIVOS."""

import hashlib
import os
import unittest
from decimal import Decimal
from pathlib import Path

from siei import inegi


@unittest.skipUnless(
    os.environ.get("SIEI_ARCHIVOS"),
    "Definir SIEI_ARCHIVOS para validar respuestas oficiales archivadas",
)
class ArchivedTests(unittest.TestCase):
    def test_poblacion_oficial_archivada(self):
        root = Path(os.environ["SIEI_ARCHIVOS"])
        sha = "af43c5b9d789a511de25d8cb7f3176765967a21c43fb15022057b75eccf804cc"
        b = (root / "raw" / f"1002000001_{sha}.json").read_bytes()
        self.assertEqual(hashlib.sha256(b).hexdigest(), sha)
        df = inegi.a_dataframe(b)
        self.assertEqual(df.shape, (16, 8))
        self.assertEqual(
            Decimal(df.loc[df.TIME_PERIOD.eq("2020"), "OBS_VALUE"].iloc[0]), Decimal("126014024")
        )

    def test_catalogos_archivados(self):
        root = Path(os.environ["SIEI_ARCHIVOS"]) / "catalogos"
        ids = []
        for banco, filas in [("BISE", 32314), ("BIE-BISE", 90983)]:
            archivos = list(root.glob(f"CL_INDICATOR_{banco}_*.json"))
            self.assertEqual(
                len(archivos), 1, "Seleccionar una sola versión archivada para esta regresión"
            )
            b = archivos[0].read_bytes()
            self.assertEqual(hashlib.sha256(b).hexdigest(), archivos[0].stem.rsplit("_", 1)[1])
            df = inegi.catalogo_a_dataframe(b)
            self.assertEqual(len(df), filas)
            self.assertEqual(df.id.nunique(), filas)
            ids.append(set(df.id))
        self.assertEqual(len(ids[0] & ids[1]), 466)
