"""Categorías de tipo de propiedad unificadas entre fuentes -- usado para decidir si el
anuncio lleva bullet de dormitorios/baños (solo aplica a vivienda) y para el filtro de
tipo de propiedad en el formulario de búsqueda."""
RESIDENCIALES = {"Casa", "Casa adosada", "Apartamento o piso"}

# Unión de todos los TIPOS/TIPOS_SLUG de scrapers\*.py, en el orden en que conviene mostrarlos.
TIPOS_DISPONIBLES = [
    "Casa",
    "Casa adosada",
    "Apartamento o piso",
    "Terreno",
    "Local comercial",
    "Oficina",
    "Edificio",
    "Galpón / Depósito",
    "Campo / Estancia",
    "Cochera / Estacionamiento",
]


def es_residencial(tipo_label: str) -> bool:
    return tipo_label in RESIDENCIALES
