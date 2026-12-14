"""Conversión derivada explícita; el valor publicado se conserva en otra columna."""

import math
import re
from decimal import Decimal, InvalidOperation


def valor_decimal(valor, *, faltantes=(None, ""), miles=False) -> Decimal | None:
    """Valida números sin pérdida decimal ni coerción de marcadores desconocidos."""
    if valor is None or isinstance(valor, str) and valor in faltantes:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float, Decimal)):
        raise ValueError("Tipo numérico inesperado.")
    texto = str(valor)
    if miles and "," in texto:
        if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", texto):
            raise ValueError("Agrupación de miles inválida.")
        texto = texto.replace(",", "")
    try:
        resultado = Decimal(texto)
    except InvalidOperation:
        raise ValueError("Valor numérico inválido.") from None
    if not resultado.is_finite():
        raise ValueError("Valor no finito.")
    return resultado


def valor_numerico(valor, *, faltantes=(None, ""), miles=False) -> float | None:
    """Convierte a float finito y rechaza pérdida decimal visible; no promete exactitud binaria."""
    decimal = valor_decimal(valor, faltantes=faltantes, miles=miles)
    if decimal is None:
        return None
    resultado = float(decimal)
    if not math.isfinite(resultado) or Decimal(str(resultado)) != decimal:
        raise ValueError("El valor pierde precisión; utilice el original con Decimal.")
    return resultado


def numero_canonico(valor, *, faltantes=(None, ""), miles=False):
    """Representación decimal exacta para comparación, sin modificar datos publicados."""
    decimal = valor_decimal(valor, faltantes=faltantes, miles=miles)
    if decimal is None:
        return None
    if decimal == 0:
        return "0"
    texto = format(decimal, "f")
    return texto.rstrip("0").rstrip(".") if "." in texto else texto
