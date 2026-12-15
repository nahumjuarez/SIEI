"""Contratos IQY sintéticos; sin servicios ni credenciales reales."""

import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from siei.providers import banxico_iqy as iqy
from siei.storage import Almacen, Descarga, ErrorActualizacion, ErrorFuente


def html_sintetico(serie="SP999", *, fin=12, referencia="2Q Dic 2010"):
    filas = [
        "<tr><td>Banco de M&eacute;xico</td></tr>",
        "<tr><td>Fecha de consulta: 01/01/2026 10:00:00</td></tr>",
    ]
    for k, v in [
        ("Título", "Índice sintético, Ciudad, producto con comas"),
        ("Periodo disponible", f"Ene 2001 - {iqy.MESES[fin - 1]} 2001"),
        ("Periodicidad", "Mensual"),
        ("Cifra", "Indices"),
        ("Unidad", "Sin Unidad"),
        ("Base", referencia),
        ("Aviso", ""),
        ("Tipo de información", "Índices"),
    ]:
        filas.append(f"<tr><td>{k}</td><td>{v}</td></tr>")
    filas.append(f"<tr><td>Fecha</td><td>{serie}</td></tr>")
    filas.extend(
        f"<tr><td>2001-{m:02d}-01</td><td>{99 + m}.000000000000</td></tr>"
        for m in range(1, fin + 1)
    )
    return ("<html><table>" + "".join(filas) + "</table></html>").encode("iso-8859-1")


class IqyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Almacen(self.tmp.name)
        self.raw = html_sintetico()
        self.http = Mock(status_code=200, content=self.raw, headers={})
        self.net = patch(
            "requests.sessions.Session.request", side_effect=AssertionError("Red bloqueada")
        )
        self.net.start()
        self.addCleanup(self.net.stop)
        self.credentials = patch(
            "keyring.get_password", side_effect=AssertionError("Credenciales bloqueadas")
        )
        self.credentials.start()
        self.addCleanup(self.credentials.stop)

    def validar(self, raw, **kw):
        return iqy.validar(raw, serie="SP999", inicio=2001, fin=2001, **kw)

    def obtener(self, **kw):
        return iqy.obtener("SP999", inicio=2001, fin=2001, almacen=self.a, **kw)

    def test_metadata_y_valores_originales(self):
        m = self.validar(self.raw)
        self.assertEqual(m["serie"], "SP999")
        self.assertEqual(m["referencia"], "2Q Dic 2010")
        self.assertIsNone(m["geografia"])
        self.assertIsNone(m["version_nativa"])
        self.assertEqual(m["cobertura_solicitada"], {"desde": "2001-01", "hasta": "2001-12"})
        self.assertTrue(m["cobertura_completa"])
        df = iqy.a_dataframe(self.raw)
        self.assertEqual(df.OBS_VALUE.iloc[0], "100.000000000000")
        self.assertEqual(df.PERIODO_ORIGINAL.iloc[0], "2001-01-01")
        self.assertEqual(df.TIME_PERIOD.iloc[0], "2001-01")
        self.assertNotIn("valor", df)
        self.assertEqual(iqy.a_dataframe(self.raw, numerico=True).valor.iloc[0], 100)

    def test_disponible_es_explicita_y_no_inventa_mes(self):
        raw = html_sintetico(fin=6)
        with self.assertRaises(ErrorFuente) as e:
            self.validar(raw)
        self.assertEqual(e.exception.codigo, "cobertura")
        m = self.validar(raw, completo=False)
        self.assertFalse(m["cobertura_completa"])
        self.assertEqual(m["cobertura_entregada"]["hasta"], "2001-06")
        self.assertEqual(len(iqy.a_dataframe(raw)), 6)

    def test_huecos_y_limites_no_son_disponibilidad(self):
        for raw in [
            self.raw.replace(b"<tr><td>2001-02-01</td><td>101.000000000000</td></tr>", b""),
            self.raw.replace(b"2001-01-01", b"2000-12-01"),
            self.raw.replace(b"Dic 2001", b"Jun 2001"),
        ]:
            with self.subTest(raw=raw[:30]), self.assertRaises(ErrorFuente):
                self.validar(raw, completo=False)

    def test_identidad_incorrecta(self):
        with self.assertRaises(ErrorFuente) as e:
            self.validar(html_sintetico("SP888"))
        self.assertEqual(e.exception.codigo, "serie")

    def test_html_error_y_tablas_ambiguas(self):
        for raw in [
            b"<html>No existen los identificadores</html>",
            self.raw + self.raw,
            b"<table><tr><td>Fecha</td><td>SP999</td></tr></table>",
        ]:
            with self.subTest(raw=raw[:30]), self.assertRaises(ErrorFuente):
                self.validar(raw)

    def test_metadata_duplicada_ausente_y_frecuencia(self):
        for raw in [
            self.raw.replace(b"<tr><td>Base</td><td>2Q Dic 2010</td></tr>", b""),
            self.raw.replace(b"</table>", b"<tr><td>Base</td><td>Otra</td></tr></table>"),
            self.raw.replace(b"Mensual", b"Quincenal"),
        ]:
            with self.subTest(raw=raw[:30]), self.assertRaises(ErrorFuente):
                self.validar(raw)

    def test_fecha_duplicados_y_numeros_invalidos(self):
        for viejo, nuevo in [
            (b"2001-01-01", b"2001-01-02"),
            (b"2001-02-01", b"2001-01-01"),
            (b"100.000000000000", b"NA"),
            (b"100.000000000000", b"NaN"),
            (b"100.000000000000", b""),
            (b"2001-01-01", b"Ene 2001"),
        ]:
            with self.subTest(nuevo=nuevo), self.assertRaises(ErrorFuente):
                self.validar(self.raw.replace(viejo, nuevo))

    def test_precision_original_separada_de_float(self):
        raw = self.raw.replace(b"100.000000000000", b"9007199254740993")
        self.assertEqual(iqy.a_dataframe(raw).OBS_VALUE.iloc[0], "9007199254740993")
        with self.assertRaises(ValueError):
            iqy.a_dataframe(raw, numerico=True)

    def test_parametros_rechazados_antes_de_http(self):
        for sid, inicio, fin in [
            ("SP1,SP2", 2001, 2002),
            ("../SP1", 2001, 2002),
            ("SP1", True, 2002),
            ("SP1", 2002, 2001),
            ("SP1", 0, 2001),
        ]:
            with self.subTest(sid=sid), patch("requests.get") as get, self.assertRaises(ValueError):
                iqy.obtener(sid, inicio=inicio, fin=fin, almacen=self.a)
            get.assert_not_called()
        with self.assertRaises(ValueError):
            self.obtener(completo="si")

    def test_adquisicion_parametros_y_original(self):
        with patch("requests.get", return_value=self.http) as get:
            r = self.obtener()
        self.assertEqual(r.contenido, self.raw)
        self.assertEqual(get.call_args.args[0], iqy.URL)
        self.assertEqual(
            get.call_args.kwargs["params"],
            {
                "series": "SP999",
                "tipoInformacionIQY": "1",
                "locale": "es",
                "version": "2",
                "anoInicial": 2001,
                "anoFinal": 2001,
            },
        )
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(
            r.metadatos["descripcion"]["firma_algoritmo"], "banxico.iqy.mensual.decimal.v1"
        )
        self.assertNotEqual(r.metadatos["clave"], "banxico:SP999")

    def test_cache_offline_revalida_politica_sin_escritura(self):
        self.http.content = html_sintetico(fin=6)
        with patch("requests.get", return_value=self.http):
            r = self.obtener(completo=False)
        antes = {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        with patch("requests.get", side_effect=AssertionError("Sin HTTP")) as get:
            self.assertEqual(self.obtener(completo=False, sin_conexion=True).contenido, r.contenido)
            for offline in (False, True):
                with self.assertRaises(ErrorFuente):
                    self.obtener(sin_conexion=offline)
        get.assert_not_called()
        self.assertEqual(
            antes, {str(p): p.read_bytes() for p in self.a.ruta.rglob("*") if p.is_file()}
        )

    def test_cache_legacy_invalida_se_rechaza(self):
        k = iqy.clave("SP999", 2001, 2001)
        self.a.obtener(k, lambda h: Descarga(b"error"), validar=lambda b: None)
        with self.assertRaises(ErrorFuente):
            self.obtener(sin_conexion=True)

    def test_error_http_y_conexion_no_filtran_datos(self):
        for valor, codigo, http in [
            (Mock(status_code=400), "http", 400),
            (Mock(status_code=429), "http", 429),
            (requests.ConnectionError("SECRETO_SINTETICO"), "conexion", None),
        ]:
            kw = {"side_effect": valor} if isinstance(valor, Exception) else {"return_value": valor}
            with (
                self.subTest(codigo=codigo),
                patch("requests.get", **kw),
                self.assertRaises(ErrorActualizacion) as e,
            ):
                self.obtener()
            self.assertEqual(e.exception.codigo, codigo)
            self.assertEqual(e.exception.http, http)
            self.assertNotIn("SECRETO_SINTETICO", str(e.exception))

    def test_error_contenido_preserva_y_snapshot_exacto(self):
        with patch("requests.get", return_value=self.http):
            r = self.obtener()
        self.a.snapshot("iqy", [r])
        self.http.content = b"<html>SECRETO_SINTETICO</html>"
        with patch("requests.get", return_value=self.http), self.assertRaises(ErrorActualizacion):
            self.obtener(actualizar=True)
        self.assertEqual(self.a.local(iqy.clave("SP999", 2001, 2001)).contenido, r.contenido)
        self.assertEqual(self.a.historico("iqy", r.metadatos["clave"]).contenido, r.contenido)

    def test_304_condicional_y_offline(self):
        self.http.headers = {"ETag": "v1"}
        with patch("requests.get", return_value=self.http):
            r = self.obtener()
        with patch(
            "requests.get", return_value=Mock(status_code=304, content=b"", headers={})
        ) as get:
            s = self.obtener(actualizar=True)
        self.assertEqual(get.call_args.kwargs["headers"], {"If-None-Match": "v1"})
        self.assertEqual(s.metadatos["version"], r.metadatos["version"])

    def test_descriptor_decimal_fecha_y_orden(self):
        d = iqy.describir(self.raw)
        self.assertEqual(d, iqy.describir(self.raw.replace(b"01/01/2026", b"02/01/2026")))
        self.assertEqual(d, iqy.describir(self.raw.replace(b"100.000000000000", b"100.0")))
        self.assertNotEqual(d, iqy.describir(self.raw.replace(b"100.000000000000", b"102.0")))
        self.assertNotEqual(d, iqy.describir(self.raw.replace(b"2Q Dic 2010", b"2Q Jul 2018")))
        primero = b"<tr><td>2001-01-01</td><td>100.000000000000</td></tr>"
        segundo = b"<tr><td>2001-02-01</td><td>101.000000000000</td></tr>"
        self.assertIn(primero + segundo, self.raw)
        self.assertEqual(d, iqy.describir(self.raw.replace(primero + segundo, segundo + primero)))

    def test_aviso_general_publicado_se_conserva(self):
        aviso = "Aviso importante: Se actualizó la metadata de esta serie sintética."
        fila = f"<tr><td>{aviso}</td></tr>".encode("iso-8859-1")
        raw = self.raw.replace(b"<tr><td>Fecha de consulta:", fila + b"<tr><td>Fecha de consulta:")
        meta = self.validar(raw)
        self.assertEqual(meta["avisos_generales"], [aviso])
        self.assertEqual(iqy.describir(raw)["metodologia"]["avisos_generales"], [aviso])
        self.assertNotEqual(iqy.describir(raw), iqy.describir(self.raw))

    def test_institucion_ausente_o_duplicada_se_rechaza(self):
        fila = b"<tr><td>Banco de M&eacute;xico</td></tr>"
        for raw in (
            self.raw.replace(fila, b""),
            self.raw.replace(fila, fila + fila),
            self.raw.replace(fila, b"<tr><td>Otra institucion</td></tr>"),
        ):
            with self.subTest(raw=raw[:60]), self.assertRaises(ErrorFuente):
                self.validar(raw)

    def test_fila_incompleta_y_html_sin_cerrar_se_rechazan(self):
        for raw in (
            self.raw.replace(
                b"<tr><td>2001-01-01</td><td>100.000000000000</td></tr>",
                b"<tr><td>2001-01-01</td></tr>",
            ),
            self.raw.replace(b"</table>", b""),
        ):
            with self.subTest(raw=raw[-60:]), self.assertRaises(ErrorFuente):
                self.validar(raw)

    def test_tabla_multiserie_adicional_no_se_ignora(self):
        adicional = b"<table><tr><td>Fecha</td><td>SP1</td><td>SP2</td></tr></table>"
        with self.assertRaises(ErrorFuente):
            self.validar(self.raw + adicional)
