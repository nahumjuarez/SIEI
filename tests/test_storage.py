import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from siei.storage import Almacen, Descarga, ErrorActualizacion


def validar(b):
    if not json.loads(b).get("dato"):
        raise ValueError("Esquema inválido")


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="SIEI espacio ñ ")
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)
        self.fetch = Mock(return_value=Descarga(b'{"dato":1}', etag='"v1"'))

    def obtener(self, **kw):
        return self.a.obtener("ejemplo:1", self.fetch, validar=validar, **kw)

    def test_primera_y_reutilizacion(self):
        r = self.obtener()
        self.assertEqual(r.estado, "actualizado")
        self.assertEqual(self.obtener().estado, "reutilizado")
        self.fetch.assert_called_once_with({})
        self.assertEqual(len(list((self.a.ruta / "objetos").iterdir())), 1)

    def test_offline_y_ttl(self):
        self.obtener()
        self.assertEqual(self.obtener(sin_conexion=True, ttl=0).estado, "desactualizado")
        self.assertEqual(self.fetch.call_count, 1)

    def test_304(self):
        r = self.obtener()
        self.fetch.return_value = Descarga(b"", 304, etag='"v1"')
        s = self.obtener(actualizar=True)
        self.assertEqual(s.estado, "sin_cambios")
        self.assertEqual(s.sha256, r.sha256)
        self.fetch.assert_called_with({"If-None-Match": '"v1"'})

    def test_last_modified(self):
        self.fetch.return_value = Descarga(
            b'{"dato":1}', last_modified="Tue, 01 Dec 2026 10:00:00 GMT"
        )
        self.obtener()
        self.fetch.return_value = Descarga(b"", 304)
        self.obtener(actualizar=True)
        self.fetch.assert_called_with({"If-Modified-Since": "Tue, 01 Dec 2026 10:00:00 GMT"})

    def test_304_sin_previo(self):
        self.fetch.return_value = Descarga(b"", 304)
        with self.assertRaises(ErrorActualizacion):
            self.obtener()
        self.assertFalse(self.a._indice("ejemplo:1").exists())

    def test_sin_validadores_compara_hash(self):
        self.fetch.return_value = Descarga(b'{"dato":1}')
        self.obtener()
        self.assertEqual(self.obtener(actualizar=True).estado, "sin_cambios")
        self.fetch.assert_called_with({})
        self.assertEqual(self.fetch.call_count, 2)

    def test_error_actualizacion_conserva(self):
        r = self.obtener()
        original = self.a._indice("ejemplo:1").read_bytes()
        self.fetch.side_effect = RuntimeError("SECRETO_SINTETICO")
        with self.assertRaises(ErrorActualizacion) as cm:
            self.obtener(actualizar=True)
        self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))
        self.assertEqual(self.a._indice("ejemplo:1").read_bytes(), original)
        self.assertEqual(self.a.local("ejemplo:1").sha256, r.sha256)

    def test_validar_antes_reemplazar(self):
        r = self.obtener()
        for b in [b"interrumpido", b'{"dato":0}', b"<html>Error</html>"]:
            self.fetch.return_value = Descarga(b)
            with self.subTest(b=b), self.assertRaises(ErrorActualizacion):
                self.obtener(actualizar=True)
            self.assertEqual(self.a.local("ejemplo:1").sha256, r.sha256)

    def test_actualizacion_y_snapshot(self):
        r = self.obtener()
        self.a.snapshot("publicacion", [r])
        self.fetch.return_value = Descarga(b'{"dato":2}')
        s = self.obtener(actualizar=True)
        self.assertNotEqual(s.sha256, r.sha256)
        self.assertEqual(self.a.historico("publicacion", "ejemplo:1").contenido, r.contenido)
        self.assertEqual(self.a.afectados("ejemplo:1", r.sha256), ["publicacion"])
        with self.assertRaises(FileExistsError):
            self.a.snapshot("publicacion", [r])

    def test_objeto_corrupto(self):
        r = self.obtener()
        (self.a.ruta / "objetos" / r.sha256).write_bytes(b"corrupto")
        with self.assertRaises(ValueError):
            self.a.local("ejemplo:1")
        with self.assertRaises(ValueError):
            self.obtener(actualizar=True)
        self.assertEqual(self.fetch.call_count, 1)

    def test_indice_corrupto(self):
        self.obtener()
        self.a._indice("ejemplo:1").write_bytes(b"no JSON")
        with self.assertRaises(ValueError):
            self.obtener()

    def test_ruta_absoluta_y_entorno(self):
        with self.assertRaises(ValueError):
            Almacen("datos")
        with patch.dict(os.environ, {"SIEI_DATOS": self.tmp.name}):
            self.assertEqual(Almacen().ruta, self.a.ruta)

    def test_otro_directorio(self):
        self.obtener()
        actual = Path.cwd()
        try:
            os.chdir(self.tmp.name)
            self.assertEqual(self.a.local("ejemplo:1").contenido, b'{"dato":1}')
        finally:
            os.chdir(actual)

    def test_deduplica_manifiestos_si_bytes_iguales(self):
        r = self.obtener()
        self.obtener(actualizar=True)
        self.assertEqual(len(list((self.a.ruta / "objetos").iterdir())), 1)
        self.assertEqual(
            len(list((self.a.ruta / "historial" / self.a._nombre("ejemplo:1")).iterdir())), 1
        )
        self.assertEqual(self.a.local("ejemplo:1").metadatos["adquirido"], r.metadatos["adquirido"])

    def test_fallo_atomico_no_altera_indice(self):
        r = self.obtener()
        real = os.replace

        def fallo(src, dest):
            if Path(dest) == self.a._indice("ejemplo:1"):
                raise OSError("Disco")
            real(src, dest)

        self.fetch.return_value = Descarga(b'{"dato":2}')
        with patch("siei.storage.os.replace", side_effect=fallo):
            with self.assertRaises(ErrorActualizacion):
                self.obtener(actualizar=True)
        self.assertEqual(self.a.local("ejemplo:1").sha256, r.sha256)
        self.assertFalse(list(self.a.ruta.rglob(".siei-*")))

    def test_bloqueo_escritor(self):
        self.a.ruta.mkdir(exist_ok=True)
        with self.a._escritor(), self.assertRaises(RuntimeError):
            self.obtener()
        self.fetch.assert_not_called()

    def test_snapshot_invalido(self):
        for nombre in ["../otro", "", "a/b"]:
            with self.subTest(nombre=nombre), self.assertRaises(ValueError):
                self.a.snapshot(nombre, [])
        with self.assertRaises(ValueError):
            self.a.snapshot("vacio", [])
        with self.assertRaises(ValueError):
            self.a.snapshot("ausente", ["ausente"])

    def test_ttl_invalido(self):
        for ttl in [-1, float("nan"), float("inf"), "dia"]:
            with self.subTest(ttl=ttl), self.assertRaises(ValueError):
                self.obtener(ttl=ttl)
