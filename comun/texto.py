r"""Generación del texto del anuncio: mismas reglas que los scripts viejos de herramientas\lote*.py
(flags() de amenities por keyword + plantilla con emojis, bullets y firma)."""
from comun.tipos import es_residencial

FLAGS = [
    (["amoblad"], "Amoblado"),
    (["piscina"], "Piscina"),
    (["cochera", "estacionamiento", "garage", "garaje"], "Cochera / estacionamiento"),
    (["aire acondicionado", "climatizad"], "Aire acondicionado"),
    (["balc"], "Balcón"),
    (["patio"], "Patio"),
    (["quincho"], "Quincho"),
    (["ascensor"], "Ascensor"),
    (["a estrenar"], "A estrenar"),
    (["seguridad", "barrio cerrado", "amurallado"], "Seguridad"),
    (["lavander", "lavadero"], "Lavadero"),
    (["suite"], "Con suite"),
    (["gimnasio"], "Gimnasio"),
]


def flags(descripcion: str) -> list[str]:
    d = (descripcion or "").lower()
    out = []
    for keywords, etiqueta in FLAGS:
        if any(k in d for k in keywords):
            out.append(etiqueta)
    return out[:5]


def fmt(n) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def _precio_txt(operacion, gs, moneda_original, precio_original):
    if operacion == "venta":
        if moneda_original == "USD":
            return f"US$ {fmt(precio_original)}"
        return f"Gs. {fmt(gs)}"
    # alquiler
    txt = f"Gs. {fmt(gs)} al mes"
    if moneda_original == "USD":
        txt += f" (US$ {fmt(precio_original)} al mes)"
    return txt


def generar_texto(
    *,
    operacion: str,          # 'venta' | 'alquiler'
    tipo_label: str,         # "Casa", "Apartamento o piso", etc.
    zona: str,
    precio_gs: int,
    precio_original: float,
    moneda_original: str,
    dormitorios: int,
    banos: int | None,
    m2,
    descripcion: str,
    id_externo: str,
    wa: str,
    firma: str,
) -> str:
    precio_txt = _precio_txt(operacion, precio_gs, moneda_original, precio_original)
    # Nunca link ni nombre del portal de origen: el anuncio es público y cualquiera podría ir
    # directo a la publicación original. El link queda solo en captadores.txt / historial.
    referencia = f"Ref. {id_externo}"
    bullets = []
    if es_residencial(tipo_label):
        if dormitorios and dormitorios > 0:
            bano_txt = f" y {banos} baño{'s' if banos != 1 else ''}" if banos not in (None, "") else ""
            primer_bullet = f"{dormitorios} dormitorio{'s' if dormitorios != 1 else ''}{bano_txt}"
        else:
            bano_txt = f" con {banos} baño{'s' if banos != 1 else ''}" if banos not in (None, "") else ""
            primer_bullet = f"Monoambiente{bano_txt}"
        bullets.append(primer_bullet)
    if m2:
        bullets.append(f"{str(m2).replace('.', ',')} m² construidos")
    bullets += flags(descripcion)
    cuerpo = "\n".join("✅ " + b for b in bullets)

    if operacion == "venta":
        texto = (
            f"🏡 EN VENTA {tipo_label.upper()} EN {zona.upper()}: {precio_txt}\n\n"
            f"⚠️ Atención: esta propiedad está EN VENTA (no es alquiler). Precio total: {precio_txt}. "
            f"Escribime y te paso fotos, planos, formas de pago y todos los detalles.\n\n"
            f"{cuerpo}\n\n📍 {zona}\n💰 Venta: {precio_txt}\n\n"
            f"👉 Escribime ahora y coordinamos una visita.\n📲 WhatsApp {wa}\n{firma} · {referencia}"
        )
    else:
        texto = (
            f"🏡 ALQUILO {tipo_label.upper()} EN {zona.upper()}: {precio_txt}\n\n"
            f"Una excelente opción para mudarte ya, en {zona}. Escribime y te paso fotos, requisitos y todos los detalles.\n\n"
            f"{cuerpo}\n\n📍 {zona}\n💰 Alquiler: {precio_txt}\n\n"
            f"👉 Escribime ahora y coordinamos una visita.\n📲 WhatsApp {wa}\n{firma} · {referencia}"
        )
    return texto
