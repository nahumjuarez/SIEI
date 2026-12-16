"""Pruebas sintéticas del exportador oficial observado; no consumen Internet."""

import csv
import io
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from siei import Almacen, ErrorActualizacion, inpc
from siei.storage import ErrorFuente


def csv_sintetico(*, serie="123", generico="Tortilla de maíz", ciudad="Puebla, Pue."):
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(["Instituto Nacional de Estadística y Geografía", ""])
    w.writerow([""])
    w.writerow(["Fecha de consulta: 01/01/2026 00:00:00", ""])
    for clave, valor in [
        (
            "Título",
            inpc.TITULO
            + ciudad
            + ", Por objeto del gasto, 1. Alimentos, 01 Tortillas, "
            + generico,
        ),
        ("Periodo disponible", "Ene 2001-Dic 2001"),
        ("Periodicidad", "Mensual"),
        ("Cifra", "Índices"),
        ("Unidad", "Sin Unidad"),
        ("Base", inpc.BASE),
        ("Aviso", "Datos sintéticos.\r\nNo representan precios reales."),
        ("Tipo de información", "Índices"),
        ("Fecha", serie),
    ]:
        w.writerow([clave, valor])
    for i, mes in enumerate(inpc.MESES):
        w.writerow([mes + " 2001", f"{100 + i}.000000000000"])
    return buf.getvalue().encode("cp1252")


class InpcTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a = Almacen(self.temp.name)
        self.raw = csv_sintetico()
        self.http = Mock(status_code=200, content=self.raw, headers={})
        self.kw = dict(generico="Tortilla de maíz", ciudad="Puebla, Pue.", inicio=2001, fin=2001)

    def validar(self, raw):
        return inpc.validar(raw, serie="123", **self.kw)

    def obtener(self, **opciones):
        return inpc.obtener("123", almacen=self.a, **self.kw, **opciones)

    def test_csv_metadatos_y_originales(self):
        m = self.validar(self.raw)
        self.assertEqual(m["serie"], "123")
        self.assertEqual(m["generico"], "Tortilla de maíz")
        self.assertEqual(m["ciudad"], "Puebla, Pue.")
        df = inpc.a_dataframe(self.raw)
        self.assertEqual(df.TIME_PERIOD.tolist(), [f"2001-{m:02d}" for m in range(1, 13)])
        self.assertEqual(df.OBS_VALUE.iloc[0], "100.000000000000")
        self.assertEqual(df.valor.iloc[-1], 111)
        self.assertNotIn("valor", inpc.a_dataframe(self.raw, numerico=False))
        utf8 = b"\xef\xbb\xbf" + self.raw.decode("cp1252").encode("utf-8")
        self.assertEqual(inpc.metadatos(utf8, generico=self.kw["generico"]), m)

    def test_parametros_formulario_y_cache(self):
        with patch("siei.providers.inpc.requests.post", return_value=self.http) as post:
            r = self.obtener()
            self.assertEqual(self.obtener().contenido, r.contenido)
        post.assert_called_once()
        args, kw = post.call_args
        self.assertEqual(args[0], inpc.EXPORTACION)
        self.assertEqual(kw["data"]["_series"], "e|123,")
        self.assertEqual(kw["data"]["_tipo"], "Niveles")
        self.assertEqual(kw["data"]["_meta"], "1")
        self.assertEqual(kw["data"]["_orient"], "vertical")
        self.assertFalse(kw["allow_redirects"])
        self.assertEqual(r.contenido, self.raw)
        self.assertEqual(r.metadatos["fuente"], inpc.EXPORTACION)

    def test_rechazo_parametros_antes_http(self):
        for serie, inicio, fin in [
            ("123,456", 2001, 2001),
            ("123", True, 2001),
            ("123", 2002, 2001),
            ("123", 2001.0, 2002),
            ("abc", 2001, 2002),
        ]:
            with self.subTest(serie=serie, inicio=inicio), patch("requests.post") as post:
                with self.assertRaises(ValueError):
                    inpc.obtener(
                        serie, generico="a", ciudad="b", inicio=inicio, fin=fin, almacen=self.a
                    )
                post.assert_not_called()

    def test_identidades_no_son_coincidencias_textuales(self):
        for raw, codigo in [
            (csv_sintetico(serie="124"), "serie"),
            (csv_sintetico(ciudad="Iguala, Gro"), "geografia"),
            (csv_sintetico(generico="Tortillas de harina de trigo"), "generico"),
        ]:
            with self.subTest(codigo=codigo), self.assertRaises(ErrorFuente) as cm:
                self.validar(raw)
            self.assertEqual(cm.exception.codigo, codigo)

    def test_frecuencia_base_unidad_nacional(self):
        for viejo, nuevo, codigo in [
            (b"Mensual", b"Quincenal", "periodicidad"),
            (inpc.BASE.encode("cp1252"), b"Base otra", "referencia"),
            (b"Sin Unidad", b"Pesos por kilogramo", "respuesta_invalida"),
            (b"(mensual), Por ciudad, ", b"(mensual), Nacional, ", "geografia"),
        ]:
            with self.subTest(codigo=codigo), self.assertRaises(ErrorFuente) as cm:
                self.validar(self.raw.replace(viejo, nuevo))
            self.assertEqual(cm.exception.codigo, codigo)

    def test_duplicados_y_respuestas_invalidas(self):
        for raw in [
            b"<html>Error 200</html>",
            b'{"d":"Servicio no disponible"}',
            self.raw + self.raw.splitlines()[-1] + b"\r\n",
            self.raw.replace(b"100.000000000000", b"NaN"),
            self.raw.replace(b"100.000000000000", b"0"),
            self.raw.replace(b"100.000000000000", b"-1"),
        ]:
            with self.subTest(raw=raw[:10]), self.assertRaises(ErrorFuente):
                self.validar(raw)

    def test_faltantes_cobertura_y_no_imputacion(self):
        for raw in [
            self.raw.replace(b"100.000000000000", b"N/E"),
            self.raw.replace(b"100.000000000000", b""),
            self.raw.replace(b'"Ene 2001","100.000000000000"\r\n', b""),
        ]:
            # csv.writer no entrecomilla campos sin comas; quitar observación de forma inequívoca.
            if raw == self.raw:
                raw = b"\r\n".join(
                    line for line in self.raw.split(b"\r\n") if not line.startswith(b"Ene 2001,")
                )
            with self.assertRaises(ErrorFuente) as cm:
                self.validar(raw)
            self.assertEqual(cm.exception.codigo, "cobertura")
        with self.assertRaises(ErrorFuente):
            inpc.validar(
                self.raw,
                serie="123",
                generico=self.kw["generico"],
                ciudad=self.kw["ciudad"],
                inicio=2001,
                fin=2002,
            )

    def test_celda_original_mas_precision_no_redondeo(self):
        raw = self.raw.replace(b"100.000000000000", b"50.123456789012")
        self.assertEqual(inpc.a_dataframe(raw).OBS_VALUE.iloc[0], "50.123456789012")
        self.assertEqual(inpc.a_dataframe(raw).valor.iloc[0], 50.123456789012)

    def test_snapshot_y_sin_conexion(self):
        with patch("requests.post", return_value=self.http):
            r = self.obtener()
        self.a.snapshot("piloto", [r])
        with patch("requests.post", side_effect=AssertionError("Sin red")):
            self.assertEqual(self.obtener(sin_conexion=True).contenido, self.raw)
            rr = self.a.historico("piloto", inpc.clave("123", 2001, 2001))
            self.validar(rr.contenido)
            self.assertEqual(rr.sha256, r.sha256)
        with self.assertRaises(FileExistsError):
            self.a.snapshot("piloto", [r])

    def test_error_no_sustituye_ni_filtra_cuerpo(self):
        with patch("requests.post", return_value=self.http):
            r = self.obtener()
        antes = self.a.local(inpc.clave("123", 2001, 2001)).metadatos
        self.http.content = b"<html>SECRETO_SINTETICO</html>"
        with (
            patch("requests.post", return_value=self.http),
            self.assertRaises(ErrorActualizacion) as cm,
        ):
            self.obtener(actualizar=True)
        self.assertEqual(cm.exception.codigo, "respuesta_invalida")
        self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))
        self.assertEqual(self.a.local(inpc.clave("123", 2001, 2001)).metadatos, antes)
        self.assertEqual(self.a.local(inpc.clave("123", 2001, 2001)).sha256, r.sha256)

    def test_http_y_conexion_seguros(self):
        for status in (400, 404, 429, 500):
            self.http.status_code = status
            with (
                self.subTest(status=status),
                patch("requests.post", return_value=self.http),
                self.assertRaises(ErrorActualizacion) as cm,
            ):
                self.obtener()
            self.assertEqual(cm.exception.codigo, "http")
            self.assertEqual(cm.exception.http, status)
        with (
            patch(
                "requests.post", side_effect=requests.ConnectionError("https://SECRETO_SINTETICO")
            ),
            self.assertRaises(ErrorActualizacion) as cm,
        ):
            self.obtener()
        self.assertEqual(cm.exception.codigo, "conexion")
        self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))

    def test_misma_cifra_distinta_fecha_version_estadistica(self):
        with patch("requests.post", return_value=self.http):
            a = self.obtener()
        self.http.content = self.raw.replace(b"01/01/2026", b"02/01/2026")
        with patch("requests.post", return_value=self.http):
            b = self.obtener(actualizar=True)
        self.assertNotEqual(a.sha256, b.sha256)
        self.assertNotEqual(a.metadatos["version"], b.metadatos["version"])
        self.assertEqual(a.metadatos["version_estadistica"], b.metadatos["version_estadistica"])

    def test_error_fuente_no_admite_mensajes_arbitrarios(self):
        with self.assertRaises(ValueError):
            ErrorFuente("SECRETO_SINTETICO")
        with self.assertRaises(ValueError):
            ErrorFuente("http", http="http://SECRETO_SINTETICO")
        with patch(
            "siei.storage.requests.get", side_effect=requests.ConnectionError("SECRETO_SINTETICO")
        ):
            from siei.storage import solicitar

            with self.assertRaises(ErrorFuente) as cm:
                solicitar("https://example.invalid")
            self.assertEqual(cm.exception.codigo, "conexion")
            self.assertNotIn("SECRETO_SINTETICO", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class InpcLoteCatalogoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a = Almacen(self.temp.name)
        filas = list(csv.reader(io.StringIO(csv_sintetico().decode("cp1252"), newline="")))
        b = io.StringIO(newline="")
        w = csv.writer(b)
        for f in filas:
            if (
                len(f) == 2
                and f[0] not in ("Instituto Nacional de Estadística y Geografía",)
                and not f[0].startswith("Fecha de consulta:")
            ):
                w.writerow(f + ["456" if f[0] == "Fecha" else f[1]])
            else:
                w.writerow(f)
        self.raw = b.getvalue().encode("cp1252")
        self.fichas = [
            dict(serie=sid, generico="Tortilla de maíz", ciudad="Puebla, Pue.")
            for sid in ("123", "456")
        ]

    def test_lote_identidad_originales_snapshot_sin_red(self):
        respuesta = Mock(status_code=200, content=self.raw, headers={})
        with patch("requests.post", return_value=respuesta) as post:
            r = inpc.obtener_lote(self.fichas, inicio=2001, fin=2001, almacen=self.a)
        self.assertEqual(post.call_args.kwargs["data"]["_series"], "e|123,456,")
        self.assertEqual(r.contenido, self.raw)
        self.a.snapshot("lote", [r])
        with patch("requests.post", side_effect=AssertionError("red")):
            congelado = self.a.historico("lote", r.metadatos["clave"])
            df = inpc.a_dataframe(congelado.contenido, serie="456")
        self.assertEqual(df.OBS_VALUE.iloc[0], "100.000000000000")
        with self.assertRaises(ErrorFuente):
            inpc.a_dataframe(self.raw)
        with self.assertRaises(ErrorFuente):
            inpc.a_dataframe(self.raw, serie="789")

    def test_lote_rechaza_identidad_y_columnas_incompletas(self):
        self.fichas[1]["ciudad"] = "Otra ciudad"
        with patch(
            "requests.post", return_value=Mock(status_code=200, content=self.raw, headers={})
        ):
            with self.assertRaises(ErrorActualizacion) as e:
                inpc.obtener_lote(self.fichas, inicio=2001, fin=2001, almacen=self.a)
        self.assertEqual(e.exception.codigo, "geografia")
        with self.assertRaises(ErrorFuente):
            inpc.a_dataframe(
                self.raw.replace(b"Ene 2001,100.000000000000,100.000000000000", b'"Ene 2001",100'),
                serie="456",
            )

    def test_lote_limites_firma_y_consulta(self):
        self.assertEqual(
            inpc.clave_lote(["456", "123"], 2001, 2001), inpc.clave_lote(["123", "456"], 2001, 2001)
        )
        for ids in ([], ["123", "123"], [str(i) for i in range(51)]):
            with self.assertRaises(ValueError):
                inpc.clave_lote(ids, 2001, 2001)
        diferente = self.raw.replace(b"01/01/2026", b"02/01/2026")
        self.assertEqual(inpc.describir(self.raw), inpc.describir(diferente))

    def test_catalogo_preserva_identificadores_sin_extrapolar(self):
        html = '<tr data-id="11201" data-arbolnivel="3" data-title="Ciudad"></tr><tr data-id="1120101" data-arbolnivel="4" data-title="Grupo"></tr><tr data-id="112010101" data-arbolnivel="5" data-title="Producto"><input id="CBox_Serie_999"></tr>'
        raw = json.dumps(dict(d=html)).encode()
        with patch(
            "requests.post", return_value=Mock(status_code=200, content=raw, headers={})
        ) as post:
            r = inpc.catalogo("1120", nivel=3, expandir=True, almacen=self.a)
        self.assertTrue(post.call_args.kwargs["json"]["open"])
        filas = inpc.nodos_catalogo(r.contenido)
        self.assertEqual(filas[-1]["serie"], "999")
        self.assertEqual(filas[-1]["ruta"], ["Ciudad", "Grupo", "Producto"])
        self.assertTrue(filas[-1]["hoja"])
        self.assertFalse(filas[0]["hoja"])
        with self.assertRaises(ErrorFuente):
            inpc.nodos_catalogo(b'{"d":""}')


class InpcFaltantesCompuestosTests(unittest.TestCase):
    def test_nombre_compuesto_verificado_completo(self):
        b = csv_sintetico(generico="Pasteles, pastelillos y pan dulce empaquetado")
        nombre = "Pasteles, pastelillos y pan dulce empaquetado"
        m = inpc.validar(
            b, serie="123", generico=nombre, ciudad="Puebla, Pue.", inicio=2001, fin=2001
        )
        self.assertEqual(m["generico"], nombre)
        with self.assertRaises(ErrorFuente):
            inpc.validar(
                b, serie="123", generico="Pan dulce", ciudad="Puebla, Pue.", inicio=2001, fin=2001
            )

    def test_na_explicito_no_se_imputa_y_modo_estricto_rechaza(self):
        b = csv_sintetico().replace(b"100.000000000000", b"NA")
        kw = dict(
            serie="123", generico="Tortilla de maíz", ciudad="Puebla, Pue.", inicio=2001, fin=2001
        )
        with self.assertRaises(ErrorFuente) as e:
            inpc.validar(b, **kw)
        self.assertEqual(e.exception.codigo, "cobertura")
        inpc.validar(b, **kw, completo=False)
        df = inpc.a_dataframe(b)
        self.assertEqual(df.OBS_VALUE.iloc[0], "NA")
        self.assertTrue(df.valor.isna().iloc[0])
        with tempfile.TemporaryDirectory() as d:
            a = Almacen(d)
            ficha = [{k: kw[k] for k in ("serie", "generico", "ciudad")}]
            with patch("requests.post", return_value=Mock(status_code=200, content=b, headers={})):
                r = inpc.obtener_lote(ficha, inicio=2001, fin=2001, almacen=a, completo=False)
            self.assertEqual(r.contenido, b)
            with (
                patch("requests.post", side_effect=AssertionError("red")),
                self.assertRaises(ErrorFuente),
            ):
                inpc.obtener_lote(ficha, inicio=2001, fin=2001, almacen=a)
