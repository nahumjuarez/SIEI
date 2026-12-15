"""Coordinación secuencial: respuestas sintéticas y persistencia temporal."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from siei import Almacen
from siei import acquisition as acq
from siei.storage import Descarga, ErrorFuente


def tarea(sid="1"):
    return {
        "clave": "simulado:" + sid,
        "consulta": {
            "proveedor": "SINTETICO",
            "sistema": "prueba",
            "canal": "simulado",
            "parametros": {"serie": sid},
        },
        "validacion": {"version": "prueba.v1"},
    }


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(Path(self.tmp.name) / "store")
        self.progress = Path(self.tmp.name) / "trabajo.json"
        self.plan = acq.crear_plan([tarea()])
        self.calls = []
        self.network = patch(
            "requests.sessions.Session.request", side_effect=AssertionError("Sin red")
        )
        self.network.start()
        self.addCleanup(self.network.stop)
        self.credentials = patch(
            "keyring.get_password", side_effect=AssertionError("Sin credenciales")
        )
        self.credentials.start()
        self.addCleanup(self.credentials.stop)

    def adquirir(self, t, almacen):
        sid = t["consulta"]["parametros"]["serie"]
        self.calls.append(sid)
        body = json.dumps({"serie": sid, "valor": "100.00"}).encode()
        return almacen.obtener(t["clave"], lambda h: Descarga(body), validar=json.loads)

    def validar(self, t, r):
        if json.loads(r.contenido)["serie"] != t["consulta"]["parametros"]["serie"]:
            raise ValueError("Identidad incorrecta")

    def ejecutar(self, **kw):
        return acq.ejecutar(
            self.plan,
            almacen=self.a,
            progreso=self.progress,
            adquirir=kw.pop("adquirir", self.adquirir),
            validar=kw.pop("validar", self.validar),
            **kw,
        )

    def test_plan_canonico_identidades_y_duplicados(self):
        primero = tarea()
        segundo = dict(reversed(list(primero.items())))
        self.assertEqual(acq.crear_plan([primero]), acq.crear_plan([segundo]))
        otro = tarea()
        otro["validacion"]["version"] = "prueba.v2"
        self.assertNotEqual(self.plan["id"], acq.crear_plan([otro])["id"])
        with self.assertRaises(ValueError):
            acq.crear_plan([tarea(), tarea()])
        for malas in ([], [{"clave": "x"}], [{**tarea(), "password": "sintetico"}]):
            with self.subTest(malas=malas), self.assertRaises(ValueError):
                acq.crear_plan(malas)

    def test_completa_reutiliza_y_snapshot_cientifico(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2")])
        r = self.ejecutar(snapshot="estudio")
        self.assertEqual(r["estado"], "completa")
        self.assertEqual(self.calls, ["1", "2"])
        self.assertFalse(r["snapshot"]["parcial"])
        for sid in ("1", "2"):
            self.assertEqual(
                json.loads(self.a.historico("estudio", "simulado:" + sid).contenido)["serie"], sid
            )
        with patch.object(self, "adquirir", side_effect=AssertionError("No readquirir")):
            self.assertEqual(self.ejecutar(snapshot="estudio")["estado"], "completa")

    def test_interrupcion_antes_del_recurso_reanuda(self):
        with self.assertRaises(KeyboardInterrupt):
            self.ejecutar(adquirir=Mock(side_effect=KeyboardInterrupt), max_intentos=3)
        r = self.ejecutar(max_intentos=3)
        self.assertEqual(r["estado"], "completa")
        self.assertEqual(self.calls, ["1"])
        self.assertEqual(next(iter(r["tareas"].values()))["intentos"], 2)

    def test_interrupcion_despues_recurso_sin_progreso_reconcilia(self):
        def interrumpir(t, almacen):
            self.adquirir(t, almacen)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.ejecutar(adquirir=interrumpir, max_intentos=3)
        self.assertEqual(self.ejecutar(max_intentos=3)["estado"], "completa")
        self.assertEqual(self.calls, ["1"])

    def test_interrupcion_despues_checkpoint_reconcilia(self):
        real = self.a.snapshot

        def interrumpir(nombre, recursos):
            real(nombre, recursos)
            raise KeyboardInterrupt

        with (
            patch.object(self.a, "snapshot", side_effect=interrumpir),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.ejecutar()
        self.assertEqual(self.ejecutar()["estado"], "completa")
        self.assertEqual(self.calls, ["1"])

    def test_interrupcion_antes_de_registrar_completada_reconcilia(self):
        real = acq._guardar

        def interrumpir(path, d):
            if any(t["estado"] == "completada" for t in d["tareas"].values()):
                raise KeyboardInterrupt
            real(path, d)

        with (
            patch("siei.acquisition._guardar", side_effect=interrumpir),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.ejecutar()
        self.assertEqual(self.ejecutar()["estado"], "completa")
        self.assertEqual(self.calls, ["1"])

    def test_cache_vigente_cambia_pero_referencia_completada_no(self):
        r = self.ejecutar()
        ref = next(iter(r["tareas"].values()))["recurso"]
        nuevo = self.a.obtener(
            "simulado:1",
            lambda h: Descarga(b'{"serie":"1","valor":"200"}'),
            validar=json.loads,
            actualizar=True,
        )
        self.assertNotEqual(ref["sha256"], nuevo.sha256)
        self.assertEqual(self.ejecutar()["tareas"], r["tareas"])
        self.assertEqual(self.calls, ["1"])

    def test_corrupcion_del_recurso_no_readquiere(self):
        r = self.ejecutar()
        ref = next(iter(r["tareas"].values()))["recurso"]
        (self.a.ruta / "objetos" / ref["sha256"]).write_bytes(b"corrupto")
        antes = self.progress.read_bytes()
        with self.assertRaises(ValueError):
            self.ejecutar()
        self.assertEqual(self.calls, ["1"])
        self.assertEqual(self.progress.read_bytes(), antes)

    def test_referencia_registrada_discrepante_se_rechaza(self):
        self.ejecutar()
        d = json.loads(self.progress.read_bytes())
        next(iter(d["tareas"].values()))["recurso"]["version"] = "0" * 64
        self.progress.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            self.ejecutar()
        self.assertEqual(self.calls, ["1"])

    def test_manifiesto_corrupto_no_se_sobrescribe(self):
        self.progress.write_bytes(b"no json")
        with self.assertRaises(ValueError):
            self.ejecutar()
        self.assertEqual(self.progress.read_bytes(), b"no json")
        self.assertEqual(self.calls, [])

    def test_otro_plan_o_presupuesto_no_reutiliza_progreso(self):
        self.ejecutar()
        with self.assertRaises(ValueError):
            self.ejecutar(max_intentos=2)
        self.plan = acq.crear_plan([tarea("2")])
        with self.assertRaises(ValueError):
            self.ejecutar()

    def test_limites_validacion_parametros(self):
        for maximo in (True, 0, -1, 1.5):
            with self.subTest(maximo=maximo), self.assertRaises(ValueError):
                self.ejecutar(max_intentos=maximo)
        with self.assertRaises(ValueError):
            acq.ejecutar(
                self.plan,
                almacen=self.a,
                progreso="relativo.json",
                adquirir=self.adquirir,
                validar=self.validar,
            )

    def test_reintentos_acotados_sin_espera_real(self):
        intentos = []

        def adquirir(t, almacen):
            intentos.append(1)
            if len(intentos) < 3:
                raise ErrorFuente("conexion")
            return self.adquirir(t, almacen)

        esperar = Mock()
        r = self.ejecutar(
            adquirir=adquirir,
            max_intentos=3,
            reintentar=lambda t, d, n: 2,
            esperar=esperar,
            politica="conexion.v1",
        )
        self.assertEqual(r["estado"], "completa")
        self.assertEqual(esperar.call_count, 2)
        self.assertEqual(next(iter(r["tareas"].values()))["intentos"], 3)

    def test_agotamiento_no_presenta_completada(self):
        r = self.ejecutar(
            adquirir=Mock(side_effect=ErrorFuente("conexion")),
            max_intentos=2,
            reintentar=lambda *a: 0,
            esperar=Mock(),
        )
        self.assertEqual(r["estado"], "incompleta")
        t = next(iter(r["tareas"].values()))
        self.assertEqual(t["estado"], "fallida")
        self.assertEqual(t["intentos"], 2)

    def test_desconocido_y_validacion_no_reintentan_ni_filtran(self):
        retry = Mock(return_value=0)
        r = self.ejecutar(
            adquirir=Mock(side_effect=RuntimeError("SECRETO_SINTETICO")),
            max_intentos=3,
            reintentar=retry,
        )
        retry.assert_not_called()
        self.assertEqual(r["estado"], "incompleta")
        self.assertNotIn("SECRETO_SINTETICO", self.progress.read_text())

    def test_error_validacion_bloquea_sin_reintento(self):
        retry = Mock(return_value=0)
        r = self.ejecutar(
            validar=Mock(side_effect=ValueError("SECRETO_SINTETICO")),
            max_intentos=3,
            reintentar=retry,
        )
        retry.assert_not_called()
        self.assertEqual(next(iter(r["tareas"].values()))["estado"], "bloqueada")
        self.assertNotIn("SECRETO_SINTETICO", self.progress.read_text())

    def test_400_no_tiene_reintento_implicito(self):
        r = self.ejecutar(adquirir=Mock(side_effect=ErrorFuente("http", http=400)), max_intentos=3)
        self.assertEqual(next(iter(r["tareas"].values()))["intentos"], 1)
        self.assertEqual(r["estado"], "incompleta")

    def test_trabajo_incompleto_snapshot_parcial_explicito(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2")])

        def adquirir(t, almacen):
            if t["clave"] == "simulado:2":
                raise ValueError("fallo")
            return self.adquirir(t, almacen)

        with self.assertRaises(ValueError):
            self.ejecutar(adquirir=adquirir, snapshot="estudio")
        r = self.ejecutar(adquirir=adquirir, snapshot="estudio", permitir_parcial=True)
        self.assertEqual(r["estado"], "incompleta")
        self.assertTrue(r["snapshot"]["parcial"])
        self.assertEqual(r["snapshot"]["nombre"], "parcial_estudio")
        self.assertEqual(
            self.a.historico("parcial_estudio", "simulado:1").metadatos["clave"], "simulado:1"
        )
        with self.assertRaises(KeyError):
            self.a.historico("parcial_estudio", "simulado:2")

    def test_bloqueo_de_trabajo(self):
        with acq._bloqueo(self.progress), self.assertRaises(RuntimeError):
            self.ejecutar()

    def test_proveedor_no_puede_entregar_otra_clave(self):
        def adquirir(t, almacen):
            return almacen.obtener("otra", lambda h: Descarga(b'{"serie":"1"}'), validar=json.loads)

        r = self.ejecutar(adquirir=adquirir)
        self.assertEqual(next(iter(r["tareas"].values()))["estado"], "bloqueada")

    def test_rechaza_clave_repetida_con_otro_contrato(self):
        otra = tarea()
        otra["validacion"]["version"] = "prueba.v2"
        with self.assertRaises(ValueError):
            acq.crear_plan([tarea(), otra])

    def test_progreso_no_puede_fingir_trabajo_completo(self):
        self.ejecutar(adquirir=Mock(side_effect=RuntimeError("fallo")))
        d = json.loads(self.progress.read_bytes())
        d["estado"] = "completa"
        self.progress.write_text(json.dumps(d))
        antes = self.progress.read_bytes()
        with self.assertRaises(ValueError):
            self.ejecutar()
        self.assertEqual(antes, self.progress.read_bytes())

    def test_progreso_con_esquema_de_tarea_roto_se_rechaza(self):
        self.ejecutar()
        d = json.loads(self.progress.read_bytes())
        d["tareas"] = []
        self.progress.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            self.ejecutar()

    def test_snapshot_preexistente_ajeno_no_se_adopta(self):
        uno = self.adquirir(tarea(), self.a)
        dos = self.adquirir(tarea("2"), self.a)
        self.a.snapshot("ajeno", [uno, dos])
        with self.assertRaises(ValueError):
            self.ejecutar(snapshot="ajeno")
        self.assertEqual(self.a.historico("ajeno", "simulado:2").contenido, dos.contenido)

    def test_snapshot_registrado_alterado_se_rechaza(self):
        self.ejecutar(snapshot="estudio")
        path = self.a.ruta / "snapshots" / "estudio.json"
        d = json.loads(path.read_bytes())
        dos = self.adquirir(tarea("2"), self.a)
        d["recursos"].append(self.a.validar_recurso(dos))
        path.write_text(json.dumps(d))
        antes = self.progress.read_bytes()
        with self.assertRaises(ValueError):
            self.ejecutar(snapshot="estudio")
        self.assertEqual(antes, self.progress.read_bytes())

    def test_snapshot_registrado_no_admite_otro_alcance(self):
        self.ejecutar(snapshot="estudio")
        d = json.loads(self.progress.read_bytes())
        d["snapshot"]["tareas"] = []
        self.progress.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            self.ejecutar(snapshot="estudio")

    def test_interrupcion_snapshot_final_requiere_revision_explicita(self):
        real = self.a.snapshot

        def interrumpir(nombre, recursos):
            path = real(nombre, recursos)
            if nombre == "estudio":
                raise KeyboardInterrupt
            return path

        with (
            patch.object(self.a, "snapshot", side_effect=interrumpir),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.ejecutar(snapshot="estudio")
        with self.assertRaises(ValueError):
            self.ejecutar(snapshot="estudio")
        self.assertEqual(self.calls, ["1"])

    def test_secretos_no_se_ocultan_en_tuplas_json(self):
        mala = tarea()
        mala["consulta"]["parametros"]["opciones"] = ({"token": "sintetico"},)
        with self.assertRaises(ValueError):
            acq.crear_plan([mala])

    def test_espera_persistida_reanuda_con_reloj_simulado(self):
        reloj = Mock(return_value=100)
        with self.assertRaises(KeyboardInterrupt):
            self.ejecutar(
                adquirir=Mock(side_effect=ErrorFuente("conexion")),
                max_intentos=2,
                reintentar=lambda *a: 10,
                reloj=reloj,
                esperar=Mock(side_effect=KeyboardInterrupt),
                politica="conexion.v1",
            )
        d = json.loads(self.progress.read_bytes())
        self.assertEqual(next(iter(d["tareas"].values()))["reanudar_desde"], 110)
        esperar = Mock()
        r = self.ejecutar(
            max_intentos=2,
            reintentar=lambda *a: 10,
            reloj=Mock(return_value=106),
            esperar=esperar,
            politica="conexion.v1",
        )
        esperar.assert_called_once_with(4)
        self.assertEqual(r["estado"], "completa")
        self.assertEqual(self.calls, ["1"])

    def test_fallo_reemplazo_progreso_conserva_ultimo_documento(self):
        self.ejecutar()
        antes = self.progress.read_bytes()
        real = acq.os.replace

        def fallo(src, dest):
            if Path(dest) == self.progress:
                raise OSError("disco simulado")
            return real(src, dest)

        with patch("siei.acquisition.os.replace", side_effect=fallo), self.assertRaises(OSError):
            self.ejecutar()
        self.assertEqual(antes, self.progress.read_bytes())
        self.assertFalse(list(self.progress.parent.glob(".progreso-*")))

    def test_proveedor_no_puede_entregar_recurso_de_otro_almacen(self):
        with tempfile.TemporaryDirectory() as tmp:
            otro = Almacen(Path(tmp) / "externo")
            ajeno = otro.obtener(
                "simulado:1", lambda h: Descarga(b'{"serie":"1"}'), validar=json.loads
            )
            r = self.ejecutar(adquirir=lambda *a: ajeno)
        self.assertEqual(next(iter(r["tareas"].values()))["estado"], "bloqueada")
        self.assertEqual(r["estado"], "incompleta")

    def test_recibo_snapshot_no_permite_leer_fuera_del_almacen(self):
        self.ejecutar(snapshot="estudio")
        d = json.loads(self.progress.read_bytes())
        d["snapshot"]["archivo"] = "../ajeno.json"
        self.progress.write_text(json.dumps(d))
        antes = self.progress.read_bytes()
        with self.assertRaises(ValueError):
            self.ejecutar(snapshot="estudio")
        self.assertEqual(antes, self.progress.read_bytes())

    def test_checkpoint_faltante_no_se_sustituye_por_cache_actual(self):
        r = self.ejecutar()
        ref = next(iter(r["tareas"].values()))["recurso"]
        (self.a.ruta / "snapshots" / (ref["checkpoint"] + ".json")).unlink()
        antes = self.progress.read_bytes()
        with self.assertRaises(FileNotFoundError):
            self.ejecutar()
        self.assertEqual(self.calls, ["1"])
        self.assertEqual(antes, self.progress.read_bytes())

    def test_error_desconocido_detiene_adquisiciones_posteriores_y_reanudacion(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2"), tarea("3")])
        adquirir = Mock(side_effect=RuntimeError("fallo desconocido"))
        r = self.ejecutar(adquirir=adquirir)
        adquirir.assert_called_once()
        estados = [r["tareas"][t["id"]]["estado"] for t in self.plan["tareas"]]
        self.assertEqual(estados, ["fallida", "pendiente", "pendiente"])
        posterior = Mock(side_effect=AssertionError("No adquirir tras fallo registrado"))
        reanudada = self.ejecutar(adquirir=posterior)
        posterior.assert_not_called()
        self.assertEqual(reanudada["tareas"], r["tareas"])

    def test_bloqueo_validacion_detiene_adquisiciones_posteriores_y_reanudacion(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2"), tarea("3")])
        r = self.ejecutar(validar=Mock(side_effect=ValueError("identidad inválida")))
        self.assertEqual(self.calls, ["1"])
        estados = [r["tareas"][t["id"]]["estado"] for t in self.plan["tareas"]]
        self.assertEqual(estados, ["bloqueada", "pendiente", "pendiente"])
        adquirir = Mock(side_effect=AssertionError("No adquirir tras bloqueo registrado"))
        self.ejecutar(adquirir=adquirir)
        adquirir.assert_not_called()

    def test_detenida_reconcilia_recursos_disponibles_sin_adquirir_nuevos(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2"), tarea("3")])
        previo = self.adquirir(tarea("2"), self.a)
        self.calls.clear()
        adquirir = Mock(side_effect=RuntimeError("fallo desconocido"))
        r = self.ejecutar(adquirir=adquirir, snapshot="estudio", permitir_parcial=True)
        adquirir.assert_called_once()
        estados = [r["tareas"][t["id"]]["estado"] for t in self.plan["tareas"]]
        self.assertEqual(estados, ["fallida", "completada", "pendiente"])
        self.assertEqual(r["estado"], "incompleta")
        self.assertEqual(self.a.historico("parcial_estudio", "simulado:2").sha256, previo.sha256)
        adquirir.reset_mock()
        self.ejecutar(adquirir=adquirir, snapshot="estudio", permitir_parcial=True)
        adquirir.assert_not_called()

    def test_snapshot_parcial_conserva_alcance_tras_reconciliar_otro_recurso(self):
        self.plan = acq.crear_plan([tarea("1"), tarea("2"), tarea("3")])
        self.adquirir(tarea("2"), self.a)
        adquirir = Mock(side_effect=RuntimeError("fallo desconocido"))
        inicial = self.ejecutar(adquirir=adquirir, snapshot="estudio", permitir_parcial=True)
        self.adquirir(tarea("3"), self.a)
        adquirir.reset_mock()
        recuperada = self.ejecutar(adquirir=adquirir)
        adquirir.assert_not_called()
        self.assertEqual(recuperada["snapshot"], inicial["snapshot"])
        self.assertEqual(recuperada["estado"], "incompleta")
        self.assertEqual(self.ejecutar(adquirir=adquirir)["snapshot"], inicial["snapshot"])
        with self.assertRaises(ValueError):
            self.ejecutar(adquirir=adquirir, snapshot="estudio", permitir_parcial=True)
        nuevo = self.ejecutar(adquirir=adquirir, snapshot="ampliado", permitir_parcial=True)
        self.assertEqual(len(nuevo["snapshot"]["tareas"]), 2)
        with self.assertRaises(KeyError):
            self.a.historico("parcial_estudio", "simulado:3")
        self.assertEqual(
            self.a.historico("parcial_ampliado", "simulado:3").metadatos["clave"], "simulado:3"
        )
