"""Reglas de precio: misma lógica que lote12_alquileres_gran_asuncion.py."""
import re


def convertir_a_gs(monto: float, moneda: str, cambio: float) -> int:
    if moneda == "USD":
        return round(float(monto) * cambio)
    return round(float(monto))


def aplicar_precio_mayor(descripcion: str, precio_gs: int, moneda: str, rango_min_mult=1.05, rango_max_mult=3.0):
    """Si la descripción menciona una cifra en Gs. mayor a la de la ficha (dentro de un rango
    razonable), se usa la mayor -- regla de Pablo (2026-10-03). Devuelve (precio_gs_final, nota)."""
    if moneda != "PYG":
        return precio_gs, ""
    desc = re.sub(r"\s+", " ", descripcion or "")
    cifras = [int(x.replace(".", "")) for x in re.findall(r"(?<!\d)(\d{1,3}(?:\.\d{3})+)(?!\d)", desc)]
    rel = [c for c in cifras if 500_000 <= c <= 60_000_000 and c != precio_gs]
    if rel and max(rel) > precio_gs * rango_min_mult and max(rel) <= precio_gs * rango_max_mult:
        nuevo = max(rel)
        nota = f"ficha Gs. {precio_gs:,}".replace(",", ".") + f" vs descripción Gs. {nuevo:,}".replace(",", ".") + " -> se usó el más alto"
        return nuevo, nota
    return precio_gs, ""


def excede_tope(precio_gs: int, tope=999_999_999) -> bool:
    return precio_gs > tope
