"""Catálogo multiproveedor con casos sintéticos, sin fuentes remotas."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from siei import catalog
from siei.catalog_sources import (
    normalizar_banxico_directorio,
    normalizar_banxico_rest,
    normalizar_inegi,
    normalizar_inpc,
    normalizar_recurso,
)
from siei.storage import Almacen, Descarga


def procedencia(raw):
    return dict(
        clave="sintetico:catalogo",
        sha256=hashlib.sha256(raw).hexdigest(),
        version="1" * 64,
        adquirido="2026-01-01T00:00:00+00:00",
    )


def rest(sid="SP001", titulo="Producto"):
    return json.dumps({"bmx": {"series": [{"idSerie": sid, "titulo": titulo}]}}).encode()


def registro(sid="SP001"):
    raw = rest(sid)
    return normalizar_banxico_rest(raw, procedencia=procedencia(raw))[0]


class HistoricalCatalogTests(unittest.TestCase):
    def test_rest_preserva_original_y_desconocidos(self):
        raw = rest()
        r = normalizar_banxico_rest(raw, procedencia=procedencia(raw))[0]
        self.assertEqual((r["proveedor"], r["sistema"], r["id"]), ("BANXICO", "SIE", "SP001"))
        self.assertEqual(r["metadatos_originales"][0]["idSerie"], "SP001")
        for campo in ("frecuencia", "unidad", "base", "estado_publicacion"):
            self.assertIsNone(r[campo])
            self.assertEqual(r["evidencia"][campo]["estado"], "desconocido")
        self.assertIsNone(r["cobertura"]["anunciada"])
        self.assertEqual(r["procedencia"][0]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_procedencia_hash_identidad_y_fecha_invalidos(self):
        raw = rest()
        for campo, valor in [
            ("sha256", "0" * 64),
            ("version", "../otro"),
            ("clave", ""),
            ("adquirido", "2026-01-01"),
        ]:
            p = procedencia(raw)
            p[campo] = valor
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                normalizar_banxico_rest(raw, procedencia=p)

    def test_wrapper_verifica_recurso_en_almacen(self):
        raw = rest()
        with tempfile.TemporaryDirectory() as t:
            a = Almacen(t)
            r = a.obtener("catalogo", lambda h: Descarga(raw), validar=lambda b: None)
            filas = normalizar_recurso(r, almacen=a, fuente="banxico_rest")
            self.assertTrue(filas[0]["procedencia"][0]["verificada_en_almacen"])
            otro = Almacen(a.ruta / "otro")
            with self.assertRaises(ValueError):
                normalizar_recurso(r, almacen=otro, fuente="banxico_rest")

    def test_normalizador_series_inegi_no_confunde_codigos_de_unidades(self):
        raw = b'{"id":"CL_UNIT","CODE":[{"value":"001","Description":"Unidad"}]}'
        with self.assertRaises(ValueError):
            normalizar_inegi(raw, banco="BISE", procedencia=procedencia(raw))

    def test_inegi_conserva_banco_y_ceros(self):
        raw = b'{"id":"CL_INDICATOR","CODE":[{"value":"001","Description":"Producto"}]}'
        r = normalizar_inegi(raw, banco="BISE", procedencia=procedencia(raw))[0]
        self.assertEqual(r["id"], "001")
        self.assertEqual(r["banco"], "BISE")
        self.assertEqual(r["sistema"], "BISE")

    def test_inpc_solo_ids_explicitos_contextos_y_metadata(self):
        raw = json.dumps(
            {
                "d": '<tr data-id="11201" data-arbolnivel="1" data-title="Ciudad"></tr><tr data-id="1120101" data-arbolnivel="2" data-title="Producto"><input id="CBox_Serie_123"></tr><tr data-id="1120102" data-arbolnivel="2" data-title="Otra ruta"><input id="CBox_Serie_123"></tr>'
            }
        ).encode()
        filas = normalizar_inpc(raw, procedencia=procedencia(raw))
        c = catalog.construir_historico(filas)
        self.assertEqual(len(c), 1)
        self.assertEqual(c.iloc[0].id, "123")
        self.assertEqual(len(c.iloc[0].contextos), 2)
        self.assertIsNone(c.iloc[0].geografia)

    def test_directorio_no_propaga_metadata_global_y_repite_contextos(self):
        raw = b'<h1>Puebla, quincenal, base 2010</h1><label for="nodo_a_SP1">Seleccionar serie Producto</label><input name="series" id="nodo_a_SP1" value="SP1"><label for="nodo_b_SP1">Seleccionar serie Otra etiqueta</label><input name="series" id="nodo_b_SP1" value="SP1">'
        filas = normalizar_banxico_directorio(raw, procedencia=procedencia(raw), cuadro="CP103")
        c = catalog.construir_historico(filas)
        self.assertEqual(len(c), 1)
        self.assertEqual(len(c.iloc[0].contextos), 2)
        self.assertIsNone(c.iloc[0].frecuencia)
        self.assertIsNone(c.iloc[0].base)
        self.assertIsNone(c.iloc[0].geografia)
        self.assertIn("Otra etiqueta", c.iloc[0].descripcion)

    def test_identidad_no_colisiona_proveedor_o_sistema(self):
        filas = [registro(), registro(), registro()]
        filas[1]["sistema"] = "OTRO"
        filas[2]["proveedor"] = "OTRO"
        self.assertEqual(len(catalog.construir_historico(filas)), 3)

    def test_combinar_determinista_sin_modificar_entradas(self):
        a = registro()
        b = registro()
        a["contextos"] = [dict(ruta="A", geografia="Puebla")]
        b["contextos"] = [dict(ruta="B", geografia="La Paz")]
        antes = json.dumps([a, b], sort_keys=True)
        x = catalog.construir_historico([a, b])
        y = catalog.construir_historico([b, a, a])
        self.assertEqual(x.to_json(), y.to_json())
        self.assertEqual(json.dumps([a, b], sort_keys=True), antes)

    def test_conflicto_metadata_se_conserva_sin_elegir(self):
        a = registro()
        b = registro()
        a["frecuencia"] = "Mensual"
        b["frecuencia"] = "Quincenal"
        c = catalog.construir_historico([a, b]).iloc[0]
        self.assertIsNone(c.frecuencia)
        self.assertEqual(c.evidencia["frecuencia"]["estado"], "conflicto")
        self.assertEqual(c.evidencia["frecuencia"]["valores"], ["Mensual", "Quincenal"])

    def test_busqueda_contexto_comun_no_mezcla_apariciones(self):
        r = registro()
        r["contextos"] = [
            dict(ruta="Alimentos", geografia="Puebla"),
            dict(ruta="Manufacturas", geografia="La Paz"),
        ]
        c = catalog.construir_historico([r])
        self.assertEqual(len(catalog.buscar(c, ruta="Alimentos", geografia="Puebla")), 1)
        self.assertEqual(len(catalog.buscar(c, ruta="Alimentos", geografia="La Paz")), 0)
        self.assertEqual(len(catalog.buscar(c, "Puebla", sistema="SIE")), 1)

    def test_contexto_legacy_y_comun_coherentes(self):
        r = registro()
        r["contextos"] = [{"RUTA_BIE": "Alimentos", "DESCRIPCIÓN ÁREA": "Puebla"}]
        c = catalog.construir_historico([r])
        self.assertEqual(len(catalog.buscar(c, ruta="Alimentos", geografia="Puebla")), 1)
        r["contextos"][0]["ruta"] = "Manufacturas"
        with self.assertRaises(ValueError):
            catalog.buscar(catalog.construir_historico([r]), ruta="Alimentos")

    def test_intervalo_exacto_interseccion_y_cobertura(self):
        r = registro()
        r["cobertura"]["anunciada"] = {"desde": "2001-01", "hasta": "2010-12"}
        c = catalog.construir_historico([r])
        self.assertEqual(len(catalog.buscar(c, intervalo=("2010-12", "2012-01"))), 1)
        self.assertEqual(
            len(catalog.buscar(c, intervalo=("2010-12", "2012-01"), modo_temporal="completa")), 0
        )
        self.assertEqual(
            len(catalog.buscar(c, intervalo=("2001-01", "2010-12"), modo_temporal="exacta")), 1
        )
        self.assertEqual(
            len(catalog.buscar(c, intervalo=("2002-01", "2010-12"), modo_temporal="exacta")), 0
        )
        self.assertEqual(
            len(
                catalog.buscar(
                    catalog.construir_historico([registro()]), intervalo=("2001-01", "2010-12")
                )
            ),
            0,
        )

    def test_intervalos_invalidos_y_periodo_legacy_independiente(self):
        c = catalog.construir_historico([registro()])
        for intervalo in [
            ("2001-13", "2002-01"),
            ("2002-01", "2001-01"),
            ("0000-01", "2001-01"),
            ("2001", "2002"),
            "2001-01",
        ]:
            with self.subTest(intervalo=intervalo), self.assertRaises(ValueError):
                catalog.buscar(c, intervalo=intervalo)
        with self.assertRaises(ValueError):
            catalog.buscar(c, intervalo=("2001-01", "2002-01"), modo_temporal="inventado")
        with self.assertRaises(ValueError):
            catalog.buscar(c, periodo="2001")

    def test_normalizadores_rechazan_esquemas_incompatibles(self):
        for raw in (
            b"<html>Error</html>",
            b'{"bmx":{"series":[]}}',
            b'{"bmx":{"series":[{"idSerie":"../x","titulo":"A"}]}}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                normalizar_banxico_rest(raw, procedencia=procedencia(raw))
        raw = b'<label for="x">Seleccionar serie Producto</label><input name="series" id="x" value="../x">'
        with self.assertRaises(ValueError):
            normalizar_banxico_directorio(raw, procedencia=procedencia(raw))

    def test_funciones_puras_sin_red(self):
        with (
            patch("requests.sessions.Session.request", side_effect=AssertionError("Sin HTTP")),
            patch("keyring.get_password", side_effect=AssertionError("Sin credenciales")),
        ):
            self.assertEqual(
                len(
                    catalog.construir_historico(
                        normalizar_banxico_rest(rest(), procedencia=procedencia(rest()))
                    )
                ),
                1,
            )

    def test_identidad_y_originales_conservan_evidencia_al_combinar(self):
        raw = rest()
        a = normalizar_banxico_rest(raw, procedencia=procedencia(raw))[0]
        p = procedencia(raw)
        p["clave"] = "sintetico:otra-fuente"
        b = normalizar_banxico_rest(raw, procedencia=p)[0]
        c = catalog.construir_historico([a, b]).iloc[0]
        self.assertEqual(c.evidencia["id"]["estado"], "verificado")
        self.assertEqual(len(c.evidencia["id"]["fuentes"]), 2)
        self.assertEqual(len(c.evidencia["metadatos_originales"]["fuentes"]), 2)
        self.assertEqual(c.metadatos_originales, [dict(idSerie="SP001", titulo="Producto")])

    def test_cobertura_conserva_evidencia_y_errores_de_esquema_son_explicitos(self):
        r = registro()
        r["cobertura"]["anunciada"] = dict(desde="2001-01", hasta="2002-12")
        r["evidencia"]["cobertura_anunciada"] = dict(
            estado="verificado", procedencia=r["procedencia"][0], localizador="periodo"
        )
        c = catalog.construir_historico([r]).iloc[0]
        self.assertEqual(c.evidencia["cobertura_anunciada"]["fuentes"][0]["localizador"], "periodo")
        for campo, valor in [
            ("normalizador", None),
            ("evidencia", []),
            ("procedencia", None),
            ("metadatos_originales", "texto"),
            ("cobertura", None),
        ]:
            candidato = registro()
            candidato[campo] = valor
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                catalog.construir_historico([candidato])

    def test_filtro_no_convierte_desconocido_en_texto_verificado(self):
        c = catalog.construir_historico([registro()])
        self.assertEqual(len(catalog.buscar(c, frecuencia="None")), 0)
        with self.assertRaises(ValueError):
            catalog.buscar(c, intervalo=("2001-01", "2002-01"), modo_temporal=[])


class ArchivedHistoricalCatalogTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("SIEI_BANXICO_DIRECTORIO"),
        "Definir SIEI_BANXICO_DIRECTORIO para el directorio archivado CP103",
    )
    def test_directorio_cp103_archivado(self):
        raw = Path(os.environ["SIEI_BANXICO_DIRECTORIO"]).read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "150d78f6ef3240c2e183892b5980e81d5aea84be3710f96f7cb53e684e9b960f",
        )
        with (
            tempfile.TemporaryDirectory() as t,
            patch("requests.sessions.Session.request", side_effect=AssertionError("Sin HTTP")),
            patch("keyring.get_password", side_effect=AssertionError("Sin credenciales")),
        ):
            a = Almacen(t)
            r = a.obtener(
                "archivo:cp103",
                lambda h: Descarga(raw),
                validar=lambda b: None,
                fuente="directorio oficial archivado CP103",
            )
            filas = normalizar_recurso(r, almacen=a, fuente="banxico_directorio", cuadro="CP103")
            c = catalog.construir_historico(filas)
            self.assertEqual(len(filas), 421)
            self.assertEqual(len(c), 421)
            self.assertEqual(c.id.nunique(), 421)
            self.assertEqual(c.contextos.map(len).sum(), 421)
            self.assertTrue(c.frecuencia.isna().all())
            self.assertTrue(c.geografia.isna().all())
            self.assertTrue(c.base.isna().all())
            self.assertTrue(all(p["verificada_en_almacen"] for ps in c.procedencia for p in ps))
