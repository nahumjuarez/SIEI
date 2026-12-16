"""Relaciones sintéticas y linaje de recursos; sin homologación científica."""

import copy
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from siei import Almacen, lineage
from siei.catalog import construir_historico
from siei.catalog_sources import normalizar_recurso
from siei.storage import Descarga


def identidad(sid, proveedor="P", sistema="S"):
    return {"proveedor": proveedor, "sistema": sistema, "id": sid}


def evidencia(recurso=None):
    return [
        {"documento": "Documento sintético", "localizador": "sección sintética", "recurso": recurso}
    ]


class RelationsTests(unittest.TestCase):
    def setUp(self):
        self.a = identidad("001")
        self.b = identidad("002")
        self.c = identidad("003")
        self.catalogo = pd.DataFrame([self.a, self.b, self.c, identidad("001", "OTRO")])

    def relacion(self, tipo="sucesion", origen=None, destino=None, **kw):
        return lineage.crear_relacion(tipo, origen or [self.a], destino or [self.b], **kw)

    def construir(self, relaciones):
        return lineage.construir_relaciones(relaciones, catalogo=self.catalogo)

    def test_uno_a_uno_compuesto_y_original_inmutable(self):
        original = copy.deepcopy(self.a)
        r = self.relacion(destino=[identidad("001", "OTRO")])
        self.assertEqual(r["origen"], [original])
        self.assertEqual(r["destino"][0]["proveedor"], "OTRO")
        self.assertEqual(r["cardinalidad"], {"origen": 1, "destino": 1})
        self.assertEqual(r["direccion"], "origen_a_destino")
        self.assertEqual(r["estado"], "candidato")
        self.assertIsNone(r["alcance"])
        self.a["id"] = "cambio"
        self.assertEqual(r["origen"], [original])

    def test_division_fusion_y_cardinalidades(self):
        division = self.relacion("division", destino=[self.c, self.b])
        fusion = self.relacion("fusion", origen=[self.c, self.a])
        self.assertEqual(division["destino"], [self.b, self.c])
        self.assertEqual(fusion["cardinalidad"], {"origen": 2, "destino": 1})
        for tipo, origen, destino in [
            ("division", [self.a], [self.b]),
            ("fusion", [self.a], [self.b]),
            ("sucesion", [self.a, self.c], [self.b]),
        ]:
            with self.subTest(tipo=tipo), self.assertRaises(ValueError):
                self.relacion(tipo, origen, destino)

    def test_reexpresion_y_cambio_metodologico_mismo_id(self):
        parametros = {"formula": "100 * I_t / I_b", "referencia": "2001-02"}
        r = self.relacion("reexpresion", destino=[self.a], parametros=parametros)
        self.assertEqual(r["parametros"], parametros)
        self.assertEqual(r["origen"], r["destino"])
        self.construir([r, self.relacion("cambio_metodologico", destino=[self.a])])
        with self.assertRaises(ValueError):
            self.relacion("reexpresion")

    def test_identidades_desconocidas_y_duplicadas_rechazadas(self):
        for origen in ([], [self.a, self.a], [identidad("no existe")], [identidad(1)]):
            with self.subTest(origen=origen), self.assertRaises(ValueError):
                if origen and origen[0].get("id") == "no existe":
                    self.construir([self.relacion(origen=origen)])
                else:
                    lineage.crear_relacion("sucesion", origen, [self.b])

    def test_desconocido_explicito_no_promueve_evidencia(self):
        r = self.relacion(
            estado="desconocido",
            evidencia=[{"documento": None, "localizador": None, "recurso": None}],
        )
        self.assertIsNone(r["evidencia"][0]["recurso"])
        self.assertEqual(self.construir([r])["relaciones"][0]["estado"], "desconocido")

    def test_verificado_requiere_revision_y_evidencia(self):
        revision = {"responsable": "Revisor sintético", "fecha": "2026-12-15T00:00:00+00:00"}
        for datos in ({}, {"revision": revision}, {"evidencia": evidencia()}):
            with self.subTest(datos=datos), self.assertRaises(ValueError):
                self.relacion(estado="verificado", **datos)
        r = self.relacion(estado="verificado", evidencia=evidencia(), revision=revision)
        self.assertEqual(r["estado"], "verificado")
        with self.assertRaises(ValueError):
            self.relacion(
                "equivalencia_candidata",
                estado="verificado",
                evidencia=evidencia(),
                revision=revision,
            )

    def test_tiempo_explicito_y_entradas_invalidas(self):
        alcance = {"desde": "2001-01", "hasta": "2010-12", "frecuencia": "mensual"}
        self.assertEqual(
            self.relacion(alcance=alcance)["alcance"], {**alcance, "convencion": "inclusiva"}
        )
        for periodo in (
            {**alcance, "desde": "2011-01"},
            {**alcance, "hasta": "2010-13"},
            {**alcance, "desde": "0000-01"},
            {**alcance, "desde": "2001"},
        ):
            with self.subTest(periodo=periodo), self.assertRaises(ValueError):
                self.relacion(alcance=periodo)
        for campo in (
            {"tipo": "empalme"},
            {"estado": "aprobado"},
            {"observaciones": 1},
            {"parametros": {"valor": float("nan")}},
        ):
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                tipo = campo.get("tipo", "sucesion")
                self.relacion(tipo, **{k: v for k, v in campo.items() if k != "tipo"})

    def test_determinismo_y_duplicados_exactos(self):
        uno = self.relacion()
        dos = self.relacion("division", destino=[self.c, self.b])
        a = self.construir([uno, dos, uno])
        b = self.construir([dos, uno])
        self.assertEqual(a, b)
        self.assertEqual(len(a["relaciones"]), 2)
        self.assertEqual(dos, self.relacion("division", destino=[self.b, self.c]))

    def test_contradicciones_conservadas_y_no_dag_universal(self):
        a = self.relacion(estado="candidato")
        b = self.relacion(estado="rechazado", observaciones="Prueba de conflicto")
        d = self.construir([a, b])
        self.assertEqual(len(d["relaciones"]), 2)
        self.assertEqual(d["conflictos"][0]["tipo"], "estados_contradictorios")
        inversa = self.relacion(origen=[self.b], destino=[self.a])
        self.assertEqual(len(self.construir([a, inversa])["relaciones"]), 2)
        alcance1 = {"desde": "2001", "hasta": "2002", "frecuencia": "anual"}
        alcance2 = {"desde": "2003", "hasta": "2004", "frecuencia": "anual"}
        d = self.construir(
            [
                self.relacion(alcance=alcance1),
                self.relacion(origen=[self.b], destino=[self.a], alcance=alcance2),
            ]
        )
        self.assertEqual(d["conflictos"], [])

    def test_registro_manipulado_no_se_acepta(self):
        r = self.relacion()
        r["destino"] = [self.c]
        with self.assertRaises(ValueError):
            self.construir([r])

    def test_cardinalidad_rechaza_tipos_invalidos(self):
        for campo in ("origen", "destino"):
            for valor in (True, False, 1.0, "1", None, -1, 0, 2):
                with self.subTest(campo=campo, valor=valor):
                    relacion = self.relacion()
                    relacion["cardinalidad"][campo] = valor
                    with self.assertRaises(ValueError):
                        self.construir([relacion])

    def test_lector_rechaza_cardinalidad_invalida(self):
        for campo in ("origen", "destino"):
            for valor in (True, False, 1.0, "1", None, -1, 0, 2):
                with self.subTest(campo=campo, valor=valor):
                    documento = self.construir([self.relacion()])
                    documento["relaciones"][0]["cardinalidad"][campo] = valor
                    contenido = json.dumps(documento).encode("utf-8")
                    with self.assertRaises(ValueError):
                        lineage.leer_relaciones(contenido)

    def test_parametros_con_claves_no_textuales_no_se_reinterpretan(self):
        with self.assertRaises(ValueError):
            self.relacion(parametros={1: "no convertir en texto"})

    def test_catalogo_incompleto_produce_error_de_contrato(self):
        with self.assertRaises(ValueError):
            lineage.construir_relaciones([self.relacion()], catalogo=[{"proveedor": "P"}])

    def test_referencia_incompleta_no_parece_exacta(self):
        ref = {"clave": "k", "sha256": "a" * 64}
        with self.assertRaises(ValueError):
            self.relacion(evidencia=evidencia(ref))

    def test_reexpresiones_con_referencias_distintas_no_colapsan_en_conflicto(self):
        a = self.relacion(
            "reexpresion",
            destino=[self.a],
            parametros={"formula": "100 * I_t / I_b", "referencia": "2001-01"},
        )
        b = self.relacion(
            "reexpresion",
            destino=[self.a],
            estado="rechazado",
            parametros={"formula": "100 * I_t / I_b", "referencia": "2001-02"},
        )
        self.assertEqual(self.construir([a, b])["conflictos"], [])

    def test_oposicion_temporal_conocida_y_convencion_explicita(self):
        alcance = {"desde": "2001-01", "hasta": "2002-12", "frecuencia": "mensual"}
        a = self.relacion(alcance=alcance)
        b = self.relacion(origen=[self.b], destino=[self.a], alcance=alcance)
        self.assertEqual(
            self.construir([a, b])["conflictos"][0]["tipo"], "sucesiones_opuestas_contemporaneas"
        )
        with self.assertRaises(ValueError):
            self.relacion(alcance={**alcance, "convencion": "exclusiva"})


class DerivedLineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)
        self.addCleanup(patch.stopall)
        patch("requests.sessions.Session.request", side_effect=AssertionError("Sin red")).start()
        patch("keyring.get_password", side_effect=AssertionError("Sin credenciales")).start()

    def guardar(self, clave="sintetico:fuente", raw=b"A"):
        return self.a.obtener(
            clave,
            lambda h: Descarga(raw),
            validar=lambda b: None,
            actualizar=True,
            fuente="original sintético",
        )

    def documento(self, **kw):
        a, b = identidad("1"), identidad("2")
        relacion = lineage.crear_relacion("sucesion", [a], [b], **kw)
        return lineage.construir_relaciones([relacion], catalogo=[a, b])

    def test_guardado_actualiza_local_sin_ignorar_argumento(self):
        a = self.documento()
        ra = lineage.guardar_relaciones("relaciones:prueba", a, almacen=self.a)
        self.a.snapshot("antes", [ra])
        repetido = lineage.guardar_relaciones("relaciones:prueba", a, almacen=self.a)
        self.assertEqual(ra.metadatos["version"], repetido.metadatos["version"])
        rb = lineage.guardar_relaciones(
            "relaciones:prueba", self.documento(observaciones="revisión sintética"), almacen=self.a
        )
        self.assertNotEqual(ra.sha256, rb.sha256)
        self.assertEqual(self.a.historico("antes", "relaciones:prueba").contenido, ra.contenido)
        self.assertEqual(
            lineage.leer_relaciones(rb.contenido),
            self.documento(observaciones="revisión sintética"),
        )

    def test_ref_declarada_y_ref_validada_se_distinguen(self):
        fuente = self.guardar()
        ref = {k: fuente.metadatos[k] for k in ("clave", "sha256", "version")}
        doc = self.documento(evidencia=evidencia(ref))
        sin = lineage.guardar_relaciones("relaciones:declarada", doc, almacen=self.a)
        con = lineage.guardar_relaciones(
            "relaciones:validada", doc, almacen=self.a, recursos=[fuente]
        )
        self.assertEqual(sin.metadatos["descripcion"]["recursos_evidencia"], [])
        self.assertEqual(
            con.metadatos["descripcion"]["recursos_evidencia"][0]["sha256"], fuente.sha256
        )
        self.assertEqual(sin.contenido, con.contenido)
        with tempfile.TemporaryDirectory() as t, self.assertRaises(ValueError):
            lineage.guardar_relaciones("ajena", doc, almacen=Almacen(t), recursos=[fuente])

    def test_linaje_tecnico_preserva_dos_versiones_misma_clave(self):
        a, b = self.guardar(), self.guardar(raw=b"B")
        resultado = self.guardar("sintetico:resultado", b"derivado")
        transformacion = {
            "nombre": "comparación sintética",
            "version": "1",
            "parametros": {"regla": "sin cálculo científico"},
        }
        r = lineage.registrar_linaje(
            "linaje:comparacion",
            insumos=[b, a, a],
            resultado=resultado,
            transformacion=transformacion,
            almacen=self.a,
        )
        d = lineage.leer_linaje(r.contenido)
        self.assertEqual(len(d["insumos"]), 2)
        self.assertEqual(
            {x["version"] for x in d["insumos"]}, {a.metadatos["version"], b.metadatos["version"]}
        )
        self.assertNotIn("relaciones", d)
        self.assertEqual(
            lineage.registrar_linaje(
                "linaje:comparacion",
                insumos=[a, b],
                resultado=resultado,
                transformacion=transformacion,
                almacen=self.a,
            ).sha256,
            r.sha256,
        )
        self.a.snapshot("consumido", [r, resultado])
        antes = {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        self.assertEqual(
            lineage.leer_linaje(self.a.historico("consumido", "linaje:comparacion").contenido), d
        )
        self.assertEqual(
            antes, {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        )

    def test_linaje_rechaza_recurso_ajeno_transformacion_vacia_y_autorreferencia(self):
        a = self.guardar()
        for insumos, resultado, transformacion in (
            ([a], a, {}),
            ([a], a, {"nombre": "x", "version": "1", "parametros": {}}),
        ):
            with self.subTest(transformacion=transformacion), self.assertRaises(ValueError):
                lineage.registrar_linaje(
                    "linaje:mal",
                    insumos=insumos,
                    resultado=resultado,
                    transformacion=transformacion,
                    almacen=self.a,
                )
        with tempfile.TemporaryDirectory() as t:
            otro = Almacen(t)
            b = otro.obtener("otro", lambda h: Descarga(b"B"), validar=lambda x: None)
            with self.assertRaises(ValueError):
                lineage.registrar_linaje(
                    "linaje:mal",
                    insumos=[a],
                    resultado=b,
                    transformacion={"nombre": "x", "version": "1", "parametros": {}},
                    almacen=self.a,
                )

    def test_lectores_rechazan_esquemas_ajenos_y_corruptos(self):
        for lector in (lineage.leer_relaciones, lineage.leer_linaje):
            for raw in (b"error", b"[]", b"{}"):
                with self.subTest(lector=lector.__name__, raw=raw), self.assertRaises(ValueError):
                    lector(raw)

    def test_catalogo_existente_y_linaje_normalizacion_real_sintetica(self):
        raw = b'{"bmx":{"series":[{"idSerie":"SP999","titulo":"Serie sintetica"}]}}'
        fuente = self.guardar("sintetico:catalogo", raw)
        filas = normalizar_recurso(fuente, almacen=self.a, fuente="banxico_rest")
        catalogo = construir_historico(filas)
        identidad_serie = identidad("SP999", "BANXICO", "SIE")
        d = lineage.construir_relaciones(
            [lineage.crear_relacion("cambio_metodologico", [identidad_serie], [identidad_serie])],
            catalogo=catalogo,
        )
        rel = lineage.guardar_relaciones("relaciones:catalogo", d, almacen=self.a)
        tecnico = lineage.registrar_linaje(
            "linaje:catalogo",
            insumos=[fuente],
            resultado=rel,
            transformacion={
                "nombre": "registro de hipótesis sintética",
                "version": "1",
                "parametros": {},
            },
            almacen=self.a,
        )
        self.assertEqual(lineage.leer_linaje(tecnico.contenido)["resultado"]["sha256"], rel.sha256)

    def test_legacy_sin_version_conserva_incertidumbre_y_original(self):
        r = self.guardar()
        m = r.metadatos
        historial = self.a.ruta / "historial" / hashlib.sha256(m["clave"].encode()).hexdigest()
        original = historial / (m["version"] + ".json")
        registro = json.loads(original.read_bytes())
        for campo in ("formato", "version", "version_estadistica", "version_estadistica_algoritmo"):
            registro.pop(campo, None)
        legacy_path = historial / ("a" * 32 + ".json")
        legacy_path.write_text(json.dumps(registro), encoding="utf-8")
        original.unlink()
        cache = self.a.ruta / "cache" / (hashlib.sha256(m["clave"].encode()).hexdigest() + ".json")
        for campo in ("formato", "version", "version_estadistica", "version_estadistica_algoritmo"):
            m.pop(campo, None)
        cache.write_text(json.dumps(m), encoding="utf-8")
        legacy = self.a.local(m["clave"])
        antes = legacy_path.read_bytes()
        resultado = self.guardar("resultado:legacy", b"derivado")
        linaje = lineage.registrar_linaje(
            "linaje:legacy",
            insumos=[legacy],
            resultado=resultado,
            transformacion={"nombre": "normalización sintética", "version": "1", "parametros": {}},
            almacen=self.a,
        )
        self.assertIsNone(lineage.leer_linaje(linaje.contenido)["insumos"][0]["version"])
        self.assertEqual(legacy_path.read_bytes(), antes)

    def test_json_ambiguo_y_contenedores_ciclicos_rechazados(self):
        documento = self.documento()
        raw = json.dumps(documento).encode()
        ambiguo = b'{"formato":"otra interpretacion",' + raw[1:]
        with self.assertRaises(ValueError):
            lineage.leer_relaciones(ambiguo)
        fuente = self.guardar()
        salida = self.guardar("resultado:json", b"salida")
        tecnico = lineage.registrar_linaje(
            "linaje:json",
            insumos=[fuente],
            resultado=salida,
            transformacion={"nombre": "x", "version": "1", "parametros": {}},
            almacen=self.a,
        )
        with self.assertRaises(ValueError):
            lineage.leer_linaje(b'{"formato":"otra interpretacion",' + tecnico.contenido[1:])
        datos = {}
        datos["ciclo"] = datos
        with self.assertRaises(ValueError):
            lineage.crear_relacion("sucesion", [identidad("1")], [identidad("2")], parametros=datos)
