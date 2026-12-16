"""Linaje técnico de un directorio existente; no inventa relaciones estadísticas."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from siei import Almacen, lineage
from siei.catalog import construir_historico
from siei.catalog_sources import VERSION_NORMALIZADOR, normalizar_recurso
from siei.storage import Descarga


class ArchivedLineageTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("SIEI_BANXICO_DIRECTORIO"),
        "Definir SIEI_BANXICO_DIRECTORIO para probar linaje documental archivado",
    )
    def test_normalizacion_cp103_linaje_tecnico_snapshot_offline(self):
        raw = Path(os.environ["SIEI_BANXICO_DIRECTORIO"]).read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        self.assertEqual(sha, "150d78f6ef3240c2e183892b5980e81d5aea84be3710f96f7cb53e684e9b960f")
        with (
            tempfile.TemporaryDirectory() as temp,
            patch("requests.sessions.Session.request", side_effect=AssertionError("Sin HTTP")),
            patch("keyring.get_password", side_effect=AssertionError("Sin credenciales")),
        ):
            a = Almacen(temp)
            fuente = a.obtener(
                "archivo:cp103",
                lambda h: Descarga(raw),
                validar=lambda b: None,
                fuente="directorio oficial archivado CP103",
            )
            filas = normalizar_recurso(
                fuente, almacen=a, fuente="banxico_directorio", cuadro="CP103"
            )
            tabla = construir_historico(filas)
            cuerpo = tabla.to_json(orient="records", force_ascii=False).encode("utf-8")
            derivado = a.obtener(
                "derivado:cp103",
                lambda h: Descarga(cuerpo),
                validar=json.loads,
                fuente="normalización local documentada",
            )
            tecnico = lineage.registrar_linaje(
                "linaje:cp103",
                insumos=[fuente],
                resultado=derivado,
                transformacion={
                    "nombre": "normalizar directorio Banxico y construir catálogo",
                    "version": VERSION_NORMALIZADOR,
                    "parametros": {"cuadro": "CP103"},
                },
                almacen=a,
            )
            d = lineage.leer_linaje(tecnico.contenido)
            self.assertEqual(d["insumos"][0]["sha256"], sha)
            self.assertEqual(d["resultado"]["sha256"], derivado.sha256)
            self.assertNotIn("relaciones", d)
            self.assertEqual(len(tabla), 421)
            a.snapshot("cp103_consumido", [fuente, derivado, tecnico])
            antes = {str(p): p.read_bytes() for p in a.ruta.rglob("*") if p.is_file()}
            self.assertEqual(a.historico("cp103_consumido", "archivo:cp103").contenido, raw)
            self.assertEqual(
                lineage.leer_linaje(a.historico("cp103_consumido", "linaje:cp103").contenido), d
            )
            self.assertEqual(
                antes, {str(p): p.read_bytes() for p in a.ruta.rglob("*") if p.is_file()}
            )
