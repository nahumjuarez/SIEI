"""Identidad de snapshots, fallos de persistencia y auditoría sin eliminación."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from siei import Almacen, inegi
from siei.storage import Descarga, ErrorActualizacion, Recurso, _atomico
from tests.test_inegi import contenido


class ExactStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)

    def guardar(self, body=b"A", **opciones):
        return self.a.obtener(
            "serie",
            lambda h: Descarga(body, etag="v1"),
            validar=lambda b: None,
            actualizar=True,
            fuente="fuente",
            **opciones,
        )

    def test_metadata_es_copia_profunda(self):
        r = self.guardar(describir=lambda b: {"metodologia": {"base": "sintetica"}})
        copia = r.metadatos
        copia["sha256"] = "0" * 64
        copia["descripcion"]["metodologia"]["base"] = "otra"
        self.a.snapshot("exacto", [r])
        recuperado = self.a.historico("exacto", "serie")
        self.assertEqual(recuperado.sha256, hashlib.sha256(b"A").hexdigest())
        self.assertEqual(recuperado.metadatos["descripcion"]["metodologia"]["base"], "sintetica")

    def test_rechaza_claves_y_duplicados(self):
        r = self.guardar()
        for recursos in [["serie"], [r, r]]:
            with self.subTest(recursos=recursos), self.assertRaises(ValueError):
                self.a.snapshot("ambiguo", recursos)
        self.assertFalse((self.a.ruta / "snapshots" / "ambiguo.json").exists())

    def test_rechaza_otro_almacen(self):
        r = self.guardar()
        otro = Almacen(self.a.ruta / "otro")
        with self.assertRaises(ValueError):
            otro.snapshot("externo", [r])

    def test_rechaza_recursos_fabricados(self):
        r = self.guardar()
        for campo, valor in [("sha256", "0" * 64), ("clave", "otra"), ("fuente", "otra")]:
            metadata = r.metadatos
            metadata[campo] = valor
            falso = Recurso(
                r.contenido,
                r.estado,
                metadata,
                _almacen=str(self.a.ruta),
                _referencia=r._referencia,
            )
            with self.subTest(campo=campo), self.assertRaises((ValueError, FileNotFoundError)):
                self.a.snapshot("falso", [falso])
        falso = Recurso(
            b"B", r.estado, r.metadatos, _almacen=str(self.a.ruta), _referencia=r._referencia
        )
        with self.assertRaises(ValueError):
            self.a.snapshot("bytes_distintos", [falso])

    def test_actualizacion_otro_proceso_entre_lectura_y_snapshot(self):
        r = self.guardar()
        script = "from siei import Almacen; from siei.storage import Descarga; import sys; Almacen(sys.argv[1]).obtener('serie',lambda h:Descarga(b'B'),validar=lambda b:None,actualizar=True,fuente='fuente')"
        subprocess.run(
            [sys.executable, "-c", script, self.tmp.name], check=True, capture_output=True
        )
        self.a.snapshot("usado", [r])
        self.assertEqual(self.a.local("serie").contenido, b"B")
        self.assertEqual(self.a.historico("usado", "serie").contenido, b"A")

    def test_304_solo_cambia_comprobacion(self):
        r = self.guardar()
        s = self.a.obtener(
            "serie",
            lambda h: Descarga(b"", 304, etag="v2"),
            validar=lambda b: None,
            actualizar=True,
        )
        self.assertEqual(s.metadatos["adquirido"], r.metadatos["adquirido"])
        self.assertEqual(s.metadatos["ultima_adquisicion"], r.metadatos["ultima_adquisicion"])
        self.assertEqual(s.metadatos["version"], r.metadatos["version"])
        self.assertEqual(s.metadatos["etag"], "v2")
        self.assertEqual(len(list((self.a.ruta / "historial").rglob("*.json"))), 1)

    def test_200_identico_no_crea_historia(self):
        r = self.guardar()
        s = self.guardar()
        self.assertEqual(s.metadatos["version"], r.metadatos["version"])
        self.assertEqual(s.metadatos["adquirido"], r.metadatos["adquirido"])
        self.assertNotEqual(s.metadatos["ultima_adquisicion"], r.metadatos["ultima_adquisicion"])
        self.assertEqual(len(list((self.a.ruta / "historial").rglob("*.json"))), 1)

    def test_volatilidad_no_es_nueva_version_estadistica(self):
        def adquirir(body):
            return self.a.obtener(
                "inegi:sintetico",
                lambda h: Descarga(body),
                validar=inegi.metadatos,
                describir=inegi.describir,
                actualizar=True,
            )

        a = adquirir(contenido(LASTUPDATE="ayer"))
        b = adquirir(contenido(LASTUPDATE="hoy"))
        self.assertNotEqual(a.sha256, b.sha256)
        self.assertNotEqual(a.metadatos["version"], b.metadatos["version"])
        self.assertEqual(a.metadatos["version_estadistica"], b.metadatos["version_estadistica"])
        self.a.snapshot("antes", [a])
        self.assertEqual(self.a.historico("antes", "inegi:sintetico").contenido, a.contenido)

    def test_relevante_sin_cambio_bytes_crea_version(self):
        a = self.guardar(describir=lambda b: {"metodologia": "v1"})
        b = self.guardar(describir=lambda b: {"metodologia": "v2"})
        self.assertEqual(a.sha256, b.sha256)
        self.assertNotEqual(a.metadatos["version"], b.metadatos["version"])
        self.assertNotEqual(a.metadatos["version_estadistica"], b.metadatos["version_estadistica"])
        self.assertEqual(b.estado, "cambio_metodologico_potencial")

    def test_reaparicion_de_version_reutiliza_historia(self):
        a = self.guardar()
        self.guardar(b"B")
        otra_a = self.guardar()
        self.assertEqual(a.metadatos["version"], otra_a.metadatos["version"])
        self.assertEqual(len(list((self.a.ruta / "historial").rglob("*.json"))), 2)

    def test_fallos_entre_objeto_historial_y_cache(self):
        a = self.guardar()
        self.a.snapshot("protegido", [a])
        for etapa in ["objetos", "historial", "cache"]:
            body = ("nuevo-" + etapa).encode()

            def escribir(path, datos, etapa=etapa):
                if etapa in path.relative_to(self.a.ruta).parts:
                    raise OSError("Fallo sintético")
                _atomico(path, datos)

            with self.subTest(etapa=etapa), patch("siei.storage._atomico", side_effect=escribir):
                with self.assertRaises(ErrorActualizacion):
                    self.guardar(body)
            self.assertEqual(self.a.local("serie").contenido, b"A")
            self.assertEqual(self.a.historico("protegido", "serie").contenido, b"A")
        auditoria = self.a.auditar_objetos()
        self.assertEqual(auditoria["errores"], [])
        self.assertIn(hashlib.sha256(b"nuevo-historial").hexdigest(), auditoria["no_referenciados"])
        self.assertFalse(auditoria["limpieza_permitida"])

    def test_auditoria_no_modifica_ni_borra(self):
        self.guardar()
        sha = hashlib.sha256(b"huerfano").hexdigest()
        (self.a.ruta / "objetos" / sha).write_bytes(b"huerfano")
        antes = {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        self.assertEqual(self.a.auditar_objetos()["no_referenciados"], [sha])
        despues = {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        self.assertEqual(antes, despues)

    def test_auditoria_reporta_faltantes_y_corruptos(self):
        r = self.guardar()
        (self.a.ruta / "objetos" / r.sha256).write_bytes(b"corrupto")
        self.assertTrue(self.a.auditar_objetos()["errores"])
        (self.a.ruta / "objetos" / r.sha256).unlink()
        self.assertEqual(self.a.auditar_objetos()["faltantes"], [r.sha256])

    def test_lock_residual_vacio_no_impide_operacion(self):
        (self.a.ruta / "writer.lock").touch()
        self.assertEqual(self.guardar().contenido, b"A")

    def test_lock_de_proceso_terminado_se_libera(self):
        script = "from siei import Almacen; import os,sys; a=Almacen(sys.argv[1]); c=a._escritor(); c.__enter__(); os._exit(0)"
        subprocess.run(
            [sys.executable, "-c", script, self.tmp.name], check=True, capture_output=True
        )
        self.assertEqual(self.guardar().contenido, b"A")

    def test_snapshot_v1_y_historia_legacy_se_recuperan(self):
        r = self.guardar()
        m = r.metadatos
        for campo in ["formato", "version", "version_estadistica"]:
            m.pop(campo, None)
        archivo = self.a.ruta / "historial" / self.a._nombre("serie") / r._referencia
        archivo.rename(archivo.with_name("a" * 32 + ".json"))
        (self.a.ruta / "snapshots").mkdir()
        (self.a.ruta / "snapshots" / "legacy.json").write_text(
            json.dumps({"formato": 1, "recursos": [m]})
        )
        self.assertEqual(self.a.historico("legacy", "serie").contenido, b"A")

    def test_snapshot_corrupto_o_ambiguo_se_rechaza(self):
        r = self.guardar()
        self.a.snapshot("s", [r])
        path = self.a.ruta / "snapshots" / "s.json"
        d = json.loads(path.read_bytes())
        d["recursos"].append(d["recursos"][0])
        path.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            self.a.historico("s", "serie")

    def test_manifiesto_no_permite_rutas_en_version(self):
        self.guardar()
        path = self.a._indice("serie")
        d = json.loads(path.read_bytes())
        d["version"] = "../otro"
        path.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            self.a.local("serie")

    def test_firma_no_confunde_procedencia_con_contenido(self):
        def descripcion(procedencia, metodologia="v1"):
            return lambda b: {
                "firma_estadistica": "firma-sintetica",
                "firma_algoritmo": "sintetico",
                "metodologia": metodologia,
                "insumos": procedencia,
            }

        a = self.guardar(describir=descripcion("primera representacion"))
        b = self.guardar(describir=descripcion("otra representacion"))
        c = self.guardar(describir=descripcion("otra representacion", metodologia="v2"))
        self.assertNotEqual(a.metadatos["version"], b.metadatos["version"])
        self.assertEqual(a.metadatos["version_estadistica"], b.metadatos["version_estadistica"])
        self.assertNotEqual(b.metadatos["version_estadistica"], c.metadatos["version_estadistica"])
