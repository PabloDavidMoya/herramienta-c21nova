"""Scraper de remax.com.py. OJO: no hay código vivo previo en el proyecto que haga este POST
de punta a punta -- solo la URL y el filtro documentados en CONTEXTO.md (sección "Lote 9").
Si falla, guarda la respuesta cruda en listados\\remax_debug_ultimo.json para poder ajustar
el body/headers inspeccionando el request real del sitio (DevTools)."""
import json
import os
import re
import time
import urllib.error
import urllib.request

from comun.precios import convertir_a_gs, aplicar_precio_mayor
from comun.tipos import es_residencial

URL = "https://www.remax.com.py/search/listing-search/docs/search"
URL_AGENTES = "https://www.remax.com.py/search/agent-search/docs/search"
TIPOS = {
    194: "Apartamento o piso", 799: "Apartamento o piso",
    202: "Casa", 198: "Casa", 205: "Casa", 3412: "Casa", 2907: "Casa", 5579: "Casa",
    5596: "Casa", 5582: "Casa",
    203: "Casa adosada", 3222: "Casa adosada",
    211: "Terreno", 18: "Terreno",
    13: "Local comercial", 1115: "Local comercial", 5546: "Local comercial",
    20: "Oficina", 3202: "Oficina",
    2901: "Galpón / Depósito",
    3499: "Edificio", 4710: "Edificio", 5575: "Edificio", 5576: "Edificio",
    14: "Campo / Estancia", 3192: "Campo / Estancia", 5573: "Campo / Estancia",
    15: "Cochera / Estacionamiento",
}
TRANSACTION_TYPE = {"alquiler": 260, "venta": 261}  # confirmado 17/10/2026 probando el endpoint en vivo
# Códigos de ListingStatusUID sacados del propio JS de remax.com.py (15/11/2026):
# 160 activa, 161 cancelada, 162 vencida, 164 con opción, 165 parcialmente alquilada,
# 166 prospecto, 167 alquilada, 168 reservada (sale agreed), 169 vendida,
# 170/171 vendida por otro/dueño, 1616 propuesta, 4812 borrador.
ESTADO_ACTIVA = 160
ESTADOS_RE_MAX = {160: "activa", 161: "cancelada", 162: "vencida", 164: "con opción",
                  165: "parcialmente alquilada", 166: "prospecto", 167: "alquilada",
                  168: "reservada", 169: "vendida", 170: "vendida por otro agente",
                  171: "vendida por el dueño", 1616: "propuesta", 4812: "borrador"}
POR_PAGINA = 200
MAX_PAGINAS = 25


class RemaxError(Exception):
    def __init__(self, mensaje, detalle=None, crudo=None):
        super().__init__(mensaje)
        self.detalle = detalle
        self.crudo = crudo


def _volcar_debug(contenido):
    from config import LISTADOS_DIR
    os.makedirs(LISTADOS_DIR, exist_ok=True)
    path = os.path.join(LISTADOS_DIR, "remax_debug_ultimo.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            if isinstance(contenido, (dict, list)):
                json.dump(contenido, f, ensure_ascii=False, indent=1)
            else:
                f.write(str(contenido))
    except Exception:
        pass
    return path


def _post(body: dict, url: str = URL, intentos: int = 3) -> dict:
    """Reintenta: el servidor de RE/MAX corta conexiones de forma intermitente (WinError 10060,
    visto el 10/11/2026 -- el mismo request falla y a los segundos responde bien)."""
    data = json.dumps(body).encode("utf-8")
    for i in range(intentos):
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError):
            if i == intentos - 1:
                raise
            time.sleep(2 * (i + 1))


def _buscar_agentes(agent_ids) -> dict:
    """El endpoint de listados no trae el teléfono del agente -- hay que pedirlo aparte
    al índice de agentes de RE/MAX, filtrando por AgentId (confirmado 19/10/2026 inspeccionando
    el request real que hace remax.com.py al mostrar la ficha). Devuelve {AgentId: (nombre, whatsapp)}."""
    ids = sorted({aid for aid in agent_ids if aid is not None})
    agentes = {}
    for i in range(0, len(ids), 40):  # en chunks para no mandar un filtro gigante
        chunk = ids[i:i + 40]
        filtro = " or ".join(f"content/AgentId eq {aid}" for aid in chunk)
        try:
            data = _post({"filter": filtro, "top": len(chunk), "skip": 0}, url=URL_AGENTES)
        except Exception:
            continue
        for item in data.get("value") or []:
            c = item.get("content", item)
            aid = c.get("AgentId")
            if aid is not None:
                agentes[aid] = (c.get("AgentName"), c.get("WhatsApp") or c.get("AgentPhone"))
    return agentes


def motivo_inactiva(c: dict):
    """None si la ficha está ACTIVA de verdad; si no, el motivo legible. Antes solo se miraba
    SoldDate y se colaban canceladas/vencidas/reservadas/en pausa (15/11/2026: 44 de 58 fichas
    RE/MAX del lote39 no estaban activas -- ej. 143013003-335, alquilada hace más de un año,
    figuraba como cancelada 161 con SoldDate=0)."""
    st = c.get("ListingStatusUID")
    if st != ESTADO_ACTIVA:
        return f"estado RE/MAX: {ESTADOS_RE_MAX.get(st, st)}"
    if c.get("OnHoldListing"):
        return "en pausa (OnHold)"
    if c.get("IsViewable") is False:
        return "no visible en remax.com.py"
    sold_date = c.get("SoldDate")
    if sold_date and sold_date <= time.time():
        return "tiene fecha de cierre (alquilada/vendida)"
    exp = c.get("ExpiryDate")
    if exp and exp < time.time():
        return "contrato de captación vencido sin renovar"
    return None


def verificar_en_vivo(mls_ids):
    """Consulta RE/MAX ahora mismo por cada MLSID. Devuelve {mls_id: content|None}
    (None = ya no aparece en el índice)."""
    ids = list(dict.fromkeys(i for i in mls_ids if i))
    out = {i: None for i in ids}
    for k in range(0, len(ids), 40):
        chunk = ids[k:k + 40]
        filtro = " or ".join(f"content/MLSID eq '{i}'" for i in chunk)
        data = _post({"filter": filtro, "top": len(chunk) * 2, "skip": 0})
        for item in data.get("value") or []:
            c = item.get("content", item)
            if c.get("MLSID") in out:
                out[c["MLSID"]] = c
    return out


def _normalizar(item: dict, operacion: str, cambio: float, rango_min_mult: float, rango_max_mult: float, agentes: dict | None = None):
    c = item.get("content", item)
    tipo_uid = c.get("PropertyTypeUID")
    if tipo_uid not in TIPOS:
        return None
    if c.get("HidePricePublic"):
        return None
    # Solo fichas ACTIVAS (ver motivo_inactiva): el buscador devuelve también canceladas,
    # vencidas, reservadas y alquiladas/vendidas.
    if motivo_inactiva(c):
        return None
    desc = re.sub(r"<[^>]+>", " ", (c.get("ListingDescriptions") or [{}])[0].get("Description", "") if isinstance(c.get("ListingDescriptions"), list) else (c.get("ListingDescriptions") or ""))
    precio_original = c.get("ListingPrice")
    moneda = c.get("ListingCurrency") or "USD"
    if not precio_original:
        return None
    precio_gs = convertir_a_gs(precio_original, moneda, cambio)
    precio_gs, nota = aplicar_precio_mayor(desc, precio_gs, moneda, rango_min_mult, rango_max_mult)
    fotos = sorted(c.get("ListingImages") or [], key=lambda x: x.get("Order", 0))
    fotos_urls = [f"https://cdn.gryphtech.com/userimages/114/Large/{f['FileName']}" for f in fotos if f.get("FileName")]
    coords = (c.get("Location") or {}).get("coordinates") or [None, None]
    office_id, listing_id = c.get("OfficeId"), c.get("ListingId")
    # El código real que usa RE/MAX (y que coincide con el que aparece en sus propios links
    # públicos) es MLSID -- NO el par OfficeId-ListingId que armábamos antes, que viene
    # truncado/no es el mismo número (confirmado 03/11/2026 comparando contra el ShortLink real).
    mls_id = c.get("MLSID") or f"{office_id}-{listing_id}"
    shortlinks = c.get("ShortLinks") or []
    short_link = next((s.get("ShortLink", "") for s in shortlinks if s.get("LanguageCode") == "es-PY"), "")
    if not short_link and shortlinks:
        short_link = shortlinks[0].get("ShortLink", "")
    if short_link and not short_link.startswith("http"):
        short_link = "https://www.remax.com.py/" + short_link.lstrip("/")
    nombre_agente, tel_agente = (agentes or {}).get(c.get("AgentId"), (None, None))
    return {
        "fuente": "remax",
        "id_externo": mls_id,
        "operacion": operacion,
        "tipo": TIPOS[tipo_uid],
        "zona": c.get("City") or c.get("Province") or "",
        "estado_depto": c.get("Province"),
        "municipio": c.get("City"),
        "precio_gs": precio_gs,
        "precio_original": precio_original,
        "moneda_original": moneda,
        "nota_precio": nota,
        "dormitorios": c.get("NumberOfBedrooms"),
        "banos": c.get("NumberOfBathrooms"),
        "m2": c.get("BuiltArea") or c.get("TotalArea"),
        "fotos_count": len(fotos_urls),
        "link": short_link,
        "lat": coords[1],
        "lon": coords[0],
        "descripcion": desc,
        "fotos_urls": fotos_urls,
        "captador_nombre": nombre_agente,
        "tel_captador": tel_agente,
    }


def buscar(operacion: str, zona_ok, cfg: dict, excluir_fn, limite=None, filtro_fn=None):
    """Mismo contrato que scrapers.century21.buscar(). Lanza RemaxError con mensaje legible
    si el endpoint cambió o rechaza la request (vuelca la respuesta cruda para depurar)."""
    tt = TRANSACTION_TYPE.get(operacion)
    if tt is None:
        raise RemaxError(f"Operación '{operacion}' no soportada para RE/MAX todavía (falta documentar el código de transacción de venta).")

    resultados, omitidos, total_visto = [], [], 0
    for items in _iterar_paginas(tt):
        agentes = _buscar_agentes(raw.get("content", raw).get("AgentId") for raw in items)
        for raw in items:
            total_visto += 1
            try:
                item = _normalizar(raw, operacion, float(cfg["cambio"]), float(cfg["rango_min_mult"]), float(cfg["rango_max_mult"]), agentes)
            except Exception as e:
                omitidos.append((raw.get("content", {}).get("ListingId", "?"), f"error normalizando: {e}"))
                continue
            if item is None:
                continue
            if not zona_ok(item["estado_depto"], item["municipio"]):
                continue
            if excluir_fn("remax", item["id_externo"]):
                continue
            if item["fotos_count"] < int(cfg["min_fotos"]):
                continue
            if es_residencial(item["tipo"]) and (item["dormitorios"] in (None, "") or item["banos"] in (None, "")):
                continue
            if item["precio_gs"] > int(cfg["tope_digitos_gs"]) and operacion == "alquiler":
                omitidos.append((item["id_externo"], "precio > 9 dígitos"))
                continue
            if filtro_fn and not filtro_fn(item):
                continue
            resultados.append(item)
            if limite and len(resultados) >= limite:
                return resultados, total_visto, omitidos
    return resultados, total_visto, omitidos


def _iterar_paginas(tt):
    for pagina in range(MAX_PAGINAS):
        body = {
            "filter": (f"content/MacroRegionId eq 114 and content/TransactionTypeUID eq {tt}"
                       f" and content/ListingStatusUID eq {ESTADO_ACTIVA} and content/OnHoldListing eq false"),
            "top": POR_PAGINA,
            "skip": pagina * POR_PAGINA,
        }
        try:
            data = _post(body)
        except Exception as e:
            path = _volcar_debug({"error": str(e), "body_enviado": body})
            raise RemaxError(
                "No se pudo consultar RE/MAX ni con 3 intentos: el sitio puede estar caído o lento "
                "(probá de nuevo en un rato), o cambió el endpoint. "
                f"Respuesta/error volcado en {path} para ajustar el request.",
                detalle=str(e),
            )
        pagina_items = data.get("value") or data.get("results") or []
        if not isinstance(pagina_items, list):
            path = _volcar_debug(data)
            raise RemaxError(f"RE/MAX devolvió un formato inesperado. Respuesta cruda en {path}.")
        yield pagina_items
        if len(pagina_items) < POR_PAGINA:
            break
