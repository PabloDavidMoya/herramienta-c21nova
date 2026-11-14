"""Agrupación de zonas para el formulario y prioridad de orden -- misma idea que zprio() en
lote12_alquileres_gran_asuncion.py, pero parametrizada para que el usuario elija zonas
específicas (no solo el grupo completo)."""
import unicodedata

GRUPOS = {
    "asuncion": {"nombre": "Asunción (capital)"},
    "gran_asuncion": {"nombre": "Gran Asunción"},
    "aledanas": {"nombre": "Ciudades aledañas"},
}

MUNICIPIOS_GRAN_ASUNCION_CANON = [
    "Luque", "San Lorenzo", "Lambaré", "Fernando de la Mora",
    "Mariano Roque Alonso", "Villa Elisa", "Ñemby", "Limpio",
]
MUNICIPIOS_ALEDANAS_CANON = [
    "Capiatá", "Areguá", "Itauguá", "Itá", "Ypané", "Guarambaré",
]

MUNICIPIOS_GRAN_ASUNCION = {
    "luque", "san lorenzo", "lambaré", "fernando de la mora",
    "mariano roque alonso", "villa elisa", "ñemby", "nemby", "limpio",
}
MUNICIPIOS_ALEDANAS = {
    "capiatá", "capiata", "areguá", "aregua", "itauguá", "itauguá", "itá", "ita",
    "ypané", "ypane", "guarambaré", "guarambare",
}


def _slug(texto: str) -> str:
    t = (texto or "").strip().lower()
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    return t.replace(" ", "_")


# Zonas específicas seleccionables en el formulario -- una por municipio (más Asunción capital
# como bloque único, porque ahí "municipio" en los datos de origen es el barrio, no un municipio).
ZONAS = (
    [{"clave": "asuncion", "nombre": "Asunción (capital)", "grupo": "asuncion"}]
    + [{"clave": _slug(m), "nombre": m, "grupo": "gran_asuncion"} for m in MUNICIPIOS_GRAN_ASUNCION_CANON]
    + [{"clave": _slug(m), "nombre": m, "grupo": "aledanas"} for m in MUNICIPIOS_ALEDANAS_CANON]
)


def grupos_con_zonas() -> dict:
    """Para el template: cada grupo con su lista de zonas específicas tildables por separado."""
    out = {}
    for clave, info in GRUPOS.items():
        out[clave] = {"nombre": info["nombre"], "zonas": [z for z in ZONAS if z["grupo"] == clave]}
    return out


def grupo_de(estado: str, municipio: str) -> str | None:
    e = (estado or "").lower()
    m = (municipio or "").lower()
    if e.startswith("asunci"):
        return "asuncion"
    if m in MUNICIPIOS_GRAN_ASUNCION:
        return "gran_asuncion"
    if m in MUNICIPIOS_ALEDANAS:
        return "aledanas"
    return None


def clave_zona(estado: str, municipio: str) -> str | None:
    """Zona específica (no el grupo) a la que pertenece la propiedad -- lo que se compara
    contra la selección del usuario en el formulario."""
    g = grupo_de(estado, municipio)
    if g == "asuncion":
        return "asuncion"
    if g is not None:
        return _slug(municipio)
    return None


def zona_permitida(estado: str, municipio: str, zonas_seleccionadas: list[str]) -> bool:
    clave = clave_zona(estado, municipio)
    return clave is not None and clave in zonas_seleccionadas


def zona_prioridad(estado: str, municipio: str) -> int:
    g = grupo_de(estado, municipio)
    return {"asuncion": 1, "gran_asuncion": 2, "aledanas": 3}.get(g, 9)


def zona_label(estado: str, municipio: str) -> str:
    m = municipio or ""
    e = (estado or "").lower()
    return f"{m}, Asunción" if e.startswith("asunci") else m
