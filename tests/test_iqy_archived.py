"""HIST-003 optativa: originales externos, sin adquisición ni fixtures en Git."""

import hashlib
import json
import os
import re
import tempfile
import unittest
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import Mock, patch

from siei.providers import banxico_iqy as iqy
from siei.storage import Almacen, ErrorFuente


class _FilasAlternativas(HTMLParser):
    """Lector independiente de celdas del canal HTML alternativo archivado."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.filas = []
        self.fila = None
        self.celda = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.fila = []
        elif tag in ("td", "th") and self.fila is not None:
            self.celda = []
        elif tag == "br" and self.celda is not None:
            self.celda.append(" ")

    def handle_data(self, data):
        if self.celda is not None:
            self.celda.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.celda is not None:
            self.fila.append(" ".join("".join(self.celda).split()))
            self.celda = None
        elif tag == "tr" and self.fila is not None:
            self.filas.append(self.fila)
            self.fila = None


def alternativa(raw):
    parser = _FilasAlternativas()
    parser.feed(raw.decode("iso-8859-1"))
    parser.close()
    pares = {}
    for fila in parser.filas:
        if len(fila) != 2:
            continue
        m = re.fullmatch(r"([A-Za-z]{3}) ([0-9]{4})", fila[0])
        if m is not None:
            periodo = f"{m[2]}-{iqy.MESES.index(m[1]) + 1:02d}"
            if periodo in pares:
                raise ValueError("Periodo duplicado en exportación alternativa.")
            pares[periodo] = Decimal(fila[1])
    return pares


@unittest.skipUnless(
    os.environ.get("SIEI_IQY_ARCHIVOS"), "Definir SIEI_IQY_ARCHIVOS con el piloto IQY archivado"
)
class IqyArchivedTests(unittest.TestCase):
    def original(self, nombre):
        root = Path(os.environ["SIEI_IQY_ARCHIVOS"]) / "http"
        raw = (root / (nombre + ".bin")).read_bytes()
        registro = json.loads((root / (nombre + ".json")).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), registro["sha256"])
        self.assertEqual(len(raw), registro["bytes"])
        return raw, registro

    def test_cinco_originales_624_pares_y_snapshot_offline(self):
        esperadas = {
            "SP953": ("Bistec de res", "Acapulco", 120, "2Q Dic 2010"),
            "SP964": ("Pollo en piezas", "Acapulco", 120, "2Q Dic 2010"),
            "SP17372": ("Bistec de res", "La Paz", 120, "2Q Dic 2010"),
            "SP17365": ("Pollo en piezas", "La Paz", 120, "2Q Dic 2010"),
            "SP1": ("I n d i c e   G e n e r a l", "Nacional", 144, "2Q Jul 2018"),
        }
        total = locales = 0
        with (
            tempfile.TemporaryDirectory() as t,
            patch(
                "requests.sessions.Session.request",
                side_effect=AssertionError("Red real bloqueada"),
            ),
            patch(
                "keyring.get_password", side_effect=AssertionError("Credenciales reales bloqueadas")
            ),
        ):
            a = Almacen(t)
            recursos = []
            for sid, (nombre, ciudad, cantidad, referencia) in esperadas.items():
                with self.subTest(serie=sid):
                    raw, registro = self.original("iqy_completa_" + sid)
                    alt, _ = self.original("directorio_formulario_" + sid)
                    self.assertEqual(registro["status"], 200)
                    meta = iqy.validar(raw, serie=sid, inicio=2001, fin=2012, completo=False)
                    self.assertEqual(meta["serie"], sid)
                    self.assertIn(" ".join(nombre.split()), meta["titulo"])
                    self.assertIn(ciudad, meta["titulo"])
                    self.assertEqual(meta["referencia"], referencia)
                    self.assertEqual(meta["consulta"]["parametros"]["version"], "2")
                    self.assertEqual(
                        meta["cobertura_solicitada"], {"desde": "2001-01", "hasta": "2012-12"}
                    )
                    df = iqy.a_dataframe(raw)
                    self.assertEqual(len(df), cantidad)
                    pares = dict(
                        zip(df.TIME_PERIOD, (Decimal(v) for v in df.OBS_VALUE), strict=True)
                    )
                    self.assertEqual(pares, alternativa(alt))
                    self.assertTrue(all(v.is_finite() and v > 0 for v in pares.values()))
                    self.assertEqual(min(pares), "2001-01")
                    self.assertEqual(max(pares), "2012-12" if sid == "SP1" else "2010-12")
                    if sid == "SP1":
                        iqy.validar(raw, serie=sid, inicio=2001, fin=2012)
                        self.assertEqual(len(meta["avisos_generales"]), 1)
                    else:
                        with self.assertRaises(ErrorFuente) as cm:
                            iqy.validar(raw, serie=sid, inicio=2001, fin=2012)
                        self.assertEqual(cm.exception.codigo, "cobertura")
                        locales += cantidad
                    with patch(
                        "requests.get", return_value=Mock(status_code=200, content=raw, headers={})
                    ):
                        recurso = iqy.obtener(sid, inicio=2001, fin=2012, completo=False, almacen=a)
                    self.assertEqual(recurso.contenido, raw)
                    recursos.append(recurso)
                    total += cantidad
            self.assertEqual(locales, 480)
            self.assertEqual(total, 624)
            a.snapshot("iqy_archivado", recursos)
            antes = {str(p): p.read_bytes() for p in a.ruta.rglob("*") if p.is_file()}
            with patch("requests.get", side_effect=AssertionError("Sin HTTP")):
                for sid, original in zip(esperadas, recursos, strict=True):
                    offline = iqy.obtener(
                        sid, inicio=2001, fin=2012, completo=False, almacen=a, sin_conexion=True
                    )
                    fijo = a.historico("iqy_archivado", iqy.clave(sid, 2001, 2012))
                    self.assertEqual(offline.contenido, original.contenido)
                    self.assertEqual(fijo.sha256, original.sha256)
                    self.assertEqual(fijo.metadatos["version"], original.metadatos["version"])
            self.assertEqual(
                antes, {str(p): p.read_bytes() for p in a.ruta.rglob("*") if p.is_file()}
            )

    def test_errores_archivados_200_y_400_no_son_series(self):
        for nombre, status in (("original", 200), ("iqy_SP953", 400)):
            with self.subTest(nombre=nombre):
                raw, registro = self.original(nombre)
                self.assertEqual(registro["status"], status)
                with self.assertRaises(ErrorFuente):
                    iqy.validar(raw, serie="SP953", inicio=2001, fin=2012, completo=False)
