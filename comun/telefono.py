"""Normaliza teléfonos paraguayos a formato wa.me y arma el link directo al captador."""
import re
from urllib.parse import quote

MENSAJE_CAPTADOR = (
    "Hola colega, soy Pablo David de Century21 Nova. Tengo un cliente muy interesado "
    "en la propiedad Ref. {id_externo}, si aún está disponible te agradecería mucho "
    "fotos, ubicación y toda la información que tengas, desde ya un millón de gracias."
)


def normalizar_wa(numero):
    """'0981234567' / '+595 981 234567' / '595981234567' -> '595981234567'. None si no hay número."""
    if not numero:
        return None
    digitos = re.sub(r"\D", "", str(numero))
    if not digitos:
        return None
    if str(numero).strip().startswith("+") and not digitos.startswith("595"):
        return digitos  # número extranjero ya con código de país (ej. +55 Brasil)
    if digitos.startswith("0"):
        digitos = "595" + digitos[1:]
    elif not digitos.startswith("595"):
        digitos = "595" + digitos
    return digitos


def link_whatsapp(numero, id_externo):
    wa = normalizar_wa(numero)
    if not wa:
        return None
    mensaje = MENSAJE_CAPTADOR.format(id_externo=id_externo)
    return f"https://wa.me/{wa}?text={quote(mensaje)}"
