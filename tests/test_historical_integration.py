"""Colaboración sintética entre interfaces históricas; sin servicios reales."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from siei import Almacen, acquisition, banxico_iqy, construir_catalogo_historico
from siei.catalog import buscar
from siei.catalog_sources import normalizar_recurso
from siei.storage import Descarga, ErrorFuente
from tests.test_banxico_iqy import html_sintetico


class HistoricalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.a = Almacen(self.root / "store")
        self.net = patch("requests.sessions.Session.request", side_effect=AssertionError("Sin red"))
        self.net.start()
        self.addCleanup(self.net.stop)
        self.credentials = patch(
            "keyring.get_password", side_effect=AssertionError("Sin credenciales")
        )
        self.credentials.start()
        self.addCleanup(self.credentials.stop)

    def plan(self, completo=True):
        return acquisition.crear_plan(
            [
                {
                    "clave": banxico_iqy.clave("SP999", 2001, 2001),
                    "consulta": {
                        "proveedor": "BANXICO",
                        "sistema": "SIE",
                        "canal": "IQY",
                        "parametros": {
                            "series": "SP999",
                            "anoInicial": 2001,
                            "anoFinal": 2001,
                            "tipoInformacionIQY": "1",
                            "locale": "es",
                            "version": "2",
                        },
                    },
                    "validacion": {"version": "iqy.mensual.v1", "completo": completo},
                }
            ]
        )

    def validar(self, tarea, recurso):
        p = tarea["consulta"]["parametros"]
        banxico_iqy.validar(
            recurso.contenido,
            serie=p["series"],
            inicio=p["anoInicial"],
            fin=p["anoFinal"],
            completo=tarea["validacion"]["completo"],
        )

    def test_descubrimiento_adquisicion_y_reanudacion_con_cache_cambiada(self):
        raw_catalogo = json.dumps(
            {"bmx": {"series": [{"idSerie": "SP999", "titulo": "Índice sintético"}]}}
        ).encode()
        catalogo = self.a.obtener(
            "sintetico:catalogo", lambda h: Descarga(raw_catalogo), validar=json.loads
        )
        filas = normalizar_recurso(catalogo, almacen=self.a, fuente="banxico_rest")
        tabla = construir_catalogo_historico(filas)
        self.assertEqual(buscar(tabla, "sintético", sistema="SIE").id.tolist(), ["SP999"])
        self.assertIsNone(tabla.iloc[0].geografia)
        plan = self.plan()
        raw = html_sintetico()

        def adquirir(tarea, almacen):
            return banxico_iqy.obtener("SP999", inicio=2001, fin=2001, almacen=almacen)

        with patch("siei.providers.banxico_iqy.solicitar", return_value=Descarga(raw)) as http:
            primero = acquisition.ejecutar(
                plan,
                almacen=self.a,
                progreso=self.root / "job.json",
                adquirir=adquirir,
                validar=self.validar,
                snapshot="sintetico",
            )
        http.assert_called_once()
        tid = plan["tareas"][0]["id"]
        referencia = primero["tareas"][tid]["recurso"]
        nuevo_raw = raw.replace(b"100.000000000000", b"100.5")
        with patch("siei.providers.banxico_iqy.solicitar", return_value=Descarga(nuevo_raw)):
            nuevo = banxico_iqy.obtener(
                "SP999", inicio=2001, fin=2001, almacen=self.a, actualizar=True
            )
        self.assertNotEqual(nuevo.sha256, referencia["sha256"])
        segundo = acquisition.ejecutar(
            plan,
            almacen=self.a,
            progreso=self.root / "job.json",
            adquirir=Mock(side_effect=AssertionError("No readquirir")),
            validar=self.validar,
            snapshot="sintetico",
        )
        self.assertEqual(segundo["estado"], "completa")
        self.assertEqual(segundo["tareas"][tid]["recurso"], referencia)
        self.assertEqual(self.a.historico("sintetico", plan["tareas"][0]["clave"]).contenido, raw)

    def test_validacion_estricta_no_reutiliza_aprobacion_parcial(self):
        raw = html_sintetico(fin=6)
        with patch("siei.providers.banxico_iqy.solicitar", return_value=Descarga(raw)):
            banxico_iqy.obtener("SP999", inicio=2001, fin=2001, completo=False, almacen=self.a)
        adquirir = Mock(side_effect=AssertionError("No HTTP durante reconciliación"))
        with self.assertRaises(ErrorFuente) as cm:
            acquisition.ejecutar(
                self.plan(),
                almacen=self.a,
                progreso=self.root / "strict.json",
                adquirir=adquirir,
                validar=self.validar,
            )
        self.assertEqual(cm.exception.codigo, "cobertura")
        adquirir.assert_not_called()
        self.assertFalse((self.root / "strict.json").exists())
