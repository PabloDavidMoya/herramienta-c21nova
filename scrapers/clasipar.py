"""Scraper de clasipar.paraguay.com (clasificados, muchos dueños directos).

Cómo está armado el sitio (confirmado pidiendo las páginas en vivo el 12/11/2026):
- Listado server-rendered por categoría y localidad:
  /inmuebles/<categoria>/localidad:<slug>-<id>[/page-N]
  Cada tarjeta ya trae link, precio, operación ("Doy en alquiler" / "Vendo") y si lo ofrece un
  "Particular" o una "Inmobiliaria" -- se filtra ahí, antes de abrir la ficha.
- La ficha trae un <script type="application/ld+json"> con lat/lon, dormitorios, baños y
  descripción; las fotos están en clasicdn.paraguay.com/pictures/.../<id_foto>L.jpg.
- El teléfono del anunciante está oculto detrás del botón "Mostrar datos de contacto" y NO se
  automatiza: queda el link de la ficha para verlo a mano.
- El certificado SSL del sitio no valida con urllib en Windows; requests (certifi) sí.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from comun.precios import convertir_a_gs, aplicar_precio_mayor
from comun.tipos import es_residencial
from comun.verificacion import motivo_por_titulo

BASE = "https://clasipar.paraguay.com"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
MAX_PAGINAS = 4  # por categoría y localidad; Clasipar ordena por más reciente

CATEGORIAS = {
    "casas": "Casa",
    "duplex": "Casa adosada",
    "departamentos": "Apartamento o piso",
    "terrenos": "Terreno",
    "locales-oficinas-salones": "Local comercial",
    "depositos": "Galpón / Depósito",
}

# (slug de localidad en Clasipar, estado/depto, municipio) -- estado/municipio con el mismo
# formato que usan las otras fuentes, para que comun.zonas los clasifique igual.
LOCALIDADES = [
    ("asuncion-3", "Asunción", None),
    ("luque-30", "Central", "Luque"),
    ("san-lorenzo-35", "Central", "San Lorenzo"),
    ("lambare-28", "Central", "Lambaré"),
    ("fernando-de-la-mora-23", "Central", "Fernando de la Mora"),
    ("mariano-roque-alonso-31", "Central", "Mariano Roque Alonso"),
    ("villa-elisa-36", "Central", "Villa Elisa"),
    ("nemby-32", "Central", "Ñemby"),
    ("limpio-29", "Central", "Limpio"),
    ("capiata-22", "Central", "Capiatá"),
    ("aregua-21", "Central", "Areguá"),
    ("itaugua-26", "Central", "Itauguá"),
    ("ita-25", "Central", "Itá"),
    ("ypane-39", "Central", "Ypané"),
    ("guarambare-24", "Central", "Guarambaré"),
    ("san-bernardino-253", "Cordillera", "San Bernardino"),
]

OPERACIONES = {"doy en alquiler": "alquiler", "vendo": "venta"}

_CARD_RE = re.compile(
    r'<a href="(?P<link>https://clasipar\.paraguay\.com/inmuebles/[a-z0-9-]+/[a-z0-9-]+-(?P<id>\d+))"'
    r' class="titAnuncio"[^>]*>(?P<titulo>[^<]*)</a>.*?'
    r'<p class="price">(?P<precio>[^<]*)</p>.*?'
    r'<strong>(?P<oper>[^<]+)</strong> \| Ofrecido por: <strong>(?P<ofrece>[^<]+)</strong>',
    re.S,
)
_LD_RE = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S)
_FOTO_RE = re.compile(r'clasicdn\.paraguay\.com/pictures/(\d{4}/\d{2}/\d{2}/\d+)/(\d+)[LSF]\.(?:webp|jpg)')


def _get(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def _parsear_precio(txt: str):
    """'Gs. 8.000.000' -> (8000000, 'PYG'); 'US$. 190.000,00' -> (190000, 'USD')."""
    txt = (txt or "").strip()
    moneda = "USD" if "US" in txt.upper() else "PYG"
    numero = re.sub(r"[^\d,]", "", txt).split(",")[0]
    return (float(numero) if numero else 0.0), moneda


def _campo(html: str, etiqueta: str):
    m = re.search(re.escape(etiqueta) + r'\s*</span>\s*<h6>([^<]*)</h6>', html)
    if m:
        return m.group(1).strip()
    # Ficha técnica: "Dormitorios: </span> <b>5</b>" u otras variantes con un tag en medio.
    m = re.search(re.escape(etiqueta) + r'\s*(?:</[^>]+>\s*)?<[^>]+>\s*([^<]+)<', html)
    return m.group(1).strip() if m else None


def _a_numero(valor):
    if valor in (None, ""):
        return None
    try:
        return float(str(valor).replace(".", "").replace(",", "."))
    except ValueError:
        return None


_DORM_TXT_RE = re.compile(r"(\d{1,2})\s*(?:dormitorios?|dorm\.?|habitaciones|piezas)\b", re.I)
_BANOS_TXT_RE = re.compile(r"(\d{1,2})\s*baños?\b", re.I)


def _numero_en_texto(texto: str, patron):
    m = patron.search(texto or "")
    return float(m.group(1)) if m else None


def _limpiar_barrio(barrio: str | None) -> str | None:
    if not barrio:
        return None
    barrio = barrio.strip(" .-")
    return barrio.title() if (barrio.isupper() or barrio.islower()) else barrio


def _tarjetas(categoria: str, slug_localidad: str):
    for n in range(1, MAX_PAGINAS + 1):
        sufijo = "" if n == 1 else f"/page-{n}"
        try:
            html = _get(f"{BASE}/inmuebles/{categoria}/localidad:{slug_localidad}{sufijo}")
        except Exception:
            return
        tarjetas = list(_CARD_RE.finditer(html))
        if not tarjetas:
            return
        for m in tarjetas:
            yield m.groupdict()


def _ficha(link: str) -> dict:
    html = _get(link)
    ld = {}
    for bloque in _LD_RE.findall(html):
        try:
            data = json.loads(bloque, strict=False)  # la descripción trae saltos de línea crudos
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") not in (None, "BreadcrumbList"):
            ld = data
            break
    # Solo las fotos cuya carpeta termina en el id de ESTE aviso: la página también muestra
    # miniaturas de avisos relacionados.
    id_aviso = re.search(r"-(\d+)$", link).group(1)
    fotos = []
    for carpeta, foto_id in _FOTO_RE.findall(html):
        if not carpeta.endswith("/" + id_aviso):
            continue
        url = f"https://clasicdn.paraguay.com/pictures/{carpeta}/{foto_id}L.jpg"
        if url not in fotos:
            fotos.append(url)
    # El <h5> del anunciante puede traer <br><small>Ir al sitio...</small> adentro (empresas).
    nombre = re.search(r'infoAnunciante__header">.*?<h5[^>]*>\s*([^<]+)', html, re.S)
    return {
        "ld": ld,
        "html": html,
        "fotos": fotos,
        "anunciante": nombre.group(1).strip() if nombre else None,
        "precio_ficha": (re.search(r'class="user-price">([^<]*)<', html) or [None, None])[1],
        "barrio": _limpiar_barrio(_campo(html, "Zona")),
        "ciudad": _campo(html, "Ciudad:"),
        "m2": _a_numero(_campo(html, "Superficie construida:")) or _a_numero(_campo(html, "Superficie de terreno m2:")),
    }


def buscar(operacion: str, zona_ok, cfg: dict, excluir_fn, limite=None, filtro_fn=None):
    """Mismo contrato que scrapers.century21.buscar()."""
    cambio = float(cfg["cambio"])
    min_fotos = int(cfg["min_fotos"])
    tope = int(cfg["tope_digitos_gs"])

    # 1) Tarjetas del listado: barato, filtra operación/zona/precio sin abrir fichas.
    # parcial: acá todavía no se sabe el barrio (sale de la ficha); se re-chequea más abajo.
    localidades = [l for l in LOCALIDADES if zona_ok(l[1], l[2] or "", parcial=True)]
    trabajos = [(cat, loc) for cat in CATEGORIAS for loc in localidades]

    def _bajar(par):
        cat, loc = par
        return cat, loc, list(_tarjetas(cat, loc[0]))

    preseleccion = []
    total_visto = 0
    vistos = set()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for cat, loc, tarjetas in pool.map(_bajar, trabajos):
            for t in tarjetas:
                if t["id"] in vistos:
                    continue
                vistos.add(t["id"])
                total_visto += 1
                if OPERACIONES.get(t["oper"].strip().lower()) != operacion:
                    continue
                if excluir_fn("clasipar", t["id"]):
                    continue
                # Solo ACTIVAS (15/11/2026): dueños que editan el título a ALQUILADO/VENDIDO/RESERVADO.
                if motivo_por_titulo(t["titulo"], operacion):
                    continue
                monto, moneda = _parsear_precio(t["precio"])
                if not monto:
                    continue
                preseleccion.append((cat, loc, t, monto, moneda))

    # 2) Fichas: solo de las preseleccionadas, en paralelo y hasta juntar el límite.
    resultados, omitidos = [], []
    # Intercalar categorías (casa, depto, terreno, casa, depto...) para que con un límite chico
    # no salgan solo casas, que son las que se recorren primero.
    por_categoria = {}
    for item in preseleccion:
        por_categoria.setdefault(item[0], []).append(item)
    intercalada = []
    colas = list(por_categoria.values())
    while any(colas):
        for cola in colas:
            if cola:
                intercalada.append(cola.pop(0))
    limite_fichas = (limite * 4) if limite else len(intercalada)
    lote = intercalada[:limite_fichas]

    def _detalle(item):
        try:
            return item, _ficha(item[2]["link"])
        except Exception as e:
            return item, e

    with ThreadPoolExecutor(max_workers=6) as pool:
        for (cat, loc, t, monto, moneda), ficha in pool.map(_detalle, lote):
            if isinstance(ficha, Exception):
                omitidos.append((t["id"], f"ficha no cargó: {ficha}"))
                continue
            if len(ficha["fotos"]) < min_fotos:
                continue
            tipo_label = CATEGORIAS[cat]
            ld = ficha["ld"]
            desc_cruda = ld.get("description") or ""
            dorm = (_a_numero(ld.get("numberOfRooms")) or _a_numero(_campo(ficha["html"], "Dormitorios:"))
                    or _numero_en_texto(desc_cruda, _DORM_TXT_RE))
            banos = (_a_numero(ld.get("numberOfBathroomsTotal")) or _a_numero(_campo(ficha["html"], "Baños:"))
                     or _numero_en_texto(desc_cruda, _BANOS_TXT_RE))
            # Los particulares de Clasipar muchas veces no cargan baños: con dormitorios alcanza
            # (el texto del anuncio ya omite el baño si no hay dato).
            if es_residencial(tipo_label) and dorm is None:
                continue

            estado_raw, municipio_raw = loc[1], loc[2]
            if estado_raw == "Asunción":
                municipio_raw = ficha["barrio"] or "Asunción"
                zona = f"{municipio_raw}, Asunción" if ficha["barrio"] else "Asunción"
            else:
                zona = municipio_raw
            if not zona_ok(estado_raw, municipio_raw):  # barrio no tildado
                continue

            desc = re.sub(r"\s+", " ", ld.get("description") or "").strip()
            precio_gs = convertir_a_gs(monto, moneda, cambio)
            precio_gs, nota = aplicar_precio_mayor(
                desc, precio_gs, moneda, float(cfg["rango_min_mult"]), float(cfg["rango_max_mult"])
            )
            if operacion == "alquiler" and precio_gs > tope:
                omitidos.append((t["id"], "precio > 9 dígitos"))
                continue

            ofrece = t["ofrece"].strip()
            item = {
                "fuente": "clasipar",
                "id_externo": t["id"],
                "operacion": operacion,
                "tipo": tipo_label,
                "zona": zona,
                "estado_depto": estado_raw,
                "municipio": municipio_raw,
                "precio_gs": precio_gs,
                "precio_original": monto,
                "moneda_original": moneda,
                "nota_precio": nota,
                "dormitorios": int(dorm) if dorm is not None else None,
                "banos": int(banos) if banos is not None else None,
                "m2": ficha["m2"],
                "fotos_count": len(ficha["fotos"]),
                "link": t["link"],
                "lat": ld.get("latitude") or None,
                "lon": ld.get("longitude") or None,
                "descripcion": desc,
                "fotos_urls": ficha["fotos"],
                # Sin teléfono (oculto en Clasipar); el nombre lleva si es dueño directo.
                "captador_nombre": f"{ficha['anunciante'] or 'Sin nombre'} ({ofrece})",
                "tel_captador": None,
            }
            if filtro_fn and not filtro_fn(item):
                continue
            resultados.append(item)
            if limite and len(resultados) >= limite:
                break
    return resultados, total_visto, omitidos
