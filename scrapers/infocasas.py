"""Scraper de infocasas.com.py. Cada página de búsqueda es Next.js server-rendered: trae
un <script id="__NEXT_DATA__"> con el JSON completo del listado (fotos, WhatsApp del
propietario/inmobiliaria, precio, m², ubicación) -- no hace falta login ni sesión de Chrome,
confirmado pidiendo las páginas en vivo el 04/11/2026. Mismo patrón que century21.py (JSON
embebido) en vez del POST que usa remax.py."""
import json
import re
import urllib.request

from comun.precios import convertir_a_gs, aplicar_precio_mayor
from comun.tipos import es_residencial
from comun.verificacion import infocasas_motivo_flags, motivo_por_titulo

BASE = "https://www.infocasas.com.py"
TIPOS_SLUG = {
    "casas": "Casa",
    "departamentos": "Apartamento o piso",
    "terrenos": "Terreno",
    "locales-comerciales": "Local comercial",
    "oficinas": "Oficina",
}
ZONAS_SLUG = ["asuncion", "central", "cordillera"]  # 'central'/'cordillera' = depto. entero, se filtra con zona_ok
MAX_PAGINAS = 60
_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def _get_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def _pagina(operacion: str, tipo_slug: str, zona_slug: str, n: int) -> list:
    sufijo = "" if n == 1 else f"/pagina{n}"
    url = f"{BASE}/{operacion}/{tipo_slug}/{zona_slug}{sufijo}"
    html = _get_html(url)
    m = _NEXT_DATA_RE.search(html)
    if not m:
        return []
    data = json.loads(m.group(1))
    sf = (data.get("props", {}).get("pageProps", {}).get("fetchResult", {}) or {}).get("searchFast") or {}
    return sf.get("data") or []


def _iterar_propiedades(operacion: str, tipo_slug: str):
    for zona_slug in ZONAS_SLUG:
        for n in range(1, MAX_PAGINAS + 1):
            try:
                items = _pagina(operacion, tipo_slug, zona_slug, n)
            except Exception:
                break
            if not items:
                break
            for it in items:
                yield it


def _normalizar(p: dict, operacion: str, tipo_label: str, cambio: float, rango_min_mult: float, rango_max_mult: float, estado_raw, municipio_raw) -> dict:
    desc = re.sub(r"\s+", " ", p.get("description") or "")
    precio = p.get("price") or {}
    moneda_nombre = (precio.get("currency") or {}).get("name") or ""
    moneda = "USD" if "U$S" in moneda_nombre or "USD" in moneda_nombre else "PYG"
    precio_original = float(precio.get("amount") or 0)
    precio_gs = convertir_a_gs(precio_original, moneda, cambio)
    precio_gs, nota = aplicar_precio_mayor(desc, precio_gs, moneda, rango_min_mult, rango_max_mult)
    fotos_urls = [im["image"] for im in (p.get("images") or []) if im.get("image")]
    # Infocasas usa -1 como "no aplica" en bedrooms para tipos sin dormitorios (ej. terreno) --
    # confirmado el 04/11/2026 viendo varios terrenos reales con bedrooms=-1.
    dormitorios = p.get("bedrooms")
    if dormitorios is not None and dormitorios < 0:
        dormitorios = None
    owner = p.get("owner") or {}
    zona = f"{municipio_raw}, Asunción" if (estado_raw or "").lower().startswith("asunci") else (municipio_raw or estado_raw or "")
    return {
        "fuente": "infocasas",
        "id_externo": str(p["id"]),
        "operacion": operacion,
        "tipo": tipo_label,
        "zona": zona,
        "estado_depto": estado_raw,
        "municipio": municipio_raw,
        "precio_gs": precio_gs,
        "precio_original": precio_original,
        "moneda_original": moneda,
        "nota_precio": nota,
        "dormitorios": dormitorios,
        "banos": p.get("bathrooms"),
        "m2": p.get("m2") or p.get("m2Built"),
        "fotos_count": len(fotos_urls),
        "link": BASE + p["link"] if p.get("link") else None,
        "lat": p.get("latitude"),
        "lon": p.get("longitude"),
        "descripcion": desc,
        "fotos_urls": fotos_urls,
        "captador_nombre": owner.get("name"),
        "tel_captador": owner.get("whatsapp_phone"),
    }


def buscar(operacion: str, zona_ok, cfg: dict, excluir_fn, limite=None, filtro_fn=None):
    """Mismo contrato que scrapers.century21.buscar(). El límite se reparte por tipo de
    propiedad -- si no, como cada tipo se busca por separado (a diferencia de century21/remax,
    que traen todos los tipos mezclados en un solo feed), "casas" solo podía agotar el límite
    entero antes de llegar a terreno/local/oficina."""
    resultados = []
    omitidos = []
    total_visto = 0
    vistos_id = set()
    vistos_desc = set()
    limite_por_tipo = max(limite // len(TIPOS_SLUG), 8) if limite else None
    for tipo_slug, tipo_label in TIPOS_SLUG.items():
        encontrados_tipo = 0
        for p in _iterar_propiedades(operacion, tipo_slug):
            pid = p.get("id")
            if pid is None or pid in vistos_id:
                continue
            vistos_id.add(pid)
            total_visto += 1

            loc = p.get("locations") or {}
            estado_raw = ((loc.get("state") or [{}])[0] or {}).get("name")
            municipio_raw = ((loc.get("neighbourhood") or [{}])[0] or {}).get("name")
            if not zona_ok(estado_raw, municipio_raw):
                continue
            if excluir_fn("infocasas", str(pid)):
                continue
            # Solo ACTIVAS (15/11/2026): ni vendidas/alquiladas, pausadas, borradas ni reservadas.
            motivo = infocasas_motivo_flags(p) or motivo_por_titulo(p.get("title"), operacion)
            if motivo:
                omitidos.append((pid, motivo))
                continue

            nf = p.get("image_count") or len(p.get("images") or [])
            if p.get("hidePrice") or not (p.get("price") or {}).get("amount") or nf < int(cfg["min_fotos"]):
                continue
            if es_residencial(tipo_label) and (p.get("bedrooms") in (None, "") or p.get("bathrooms") in (None, "")):
                continue

            desc_key = re.sub(r"\s+", " ", (p.get("description") or "")).strip().lower()[:60]
            if desc_key in vistos_desc:
                omitidos.append((pid, "repetida"))
                continue
            vistos_desc.add(desc_key)

            item = _normalizar(
                p, operacion, tipo_label, float(cfg["cambio"]), float(cfg["rango_min_mult"]), float(cfg["rango_max_mult"]),
                estado_raw, municipio_raw,
            )
            if item["precio_gs"] > int(cfg["tope_digitos_gs"]) and operacion == "alquiler":
                omitidos.append((pid, "precio > 9 dígitos"))
                continue
            if filtro_fn and not filtro_fn(item):
                continue
            resultados.append(item)
            encontrados_tipo += 1
            if limite_por_tipo and encontrados_tipo >= limite_por_tipo:
                break
    return resultados, total_visto, omitidos
