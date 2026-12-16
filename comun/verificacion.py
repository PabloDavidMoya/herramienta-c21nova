"""Verificación de que una ficha sigue ACTIVA en su fuente (15/11/2026).

Problema: se publicaban fichas ya alquiladas, reservadas o canceladas, y con precio o
dormitorios viejos. Cada fuente marca el estado distinto:
- RE/MAX: ListingStatusUID (ver scrapers.remax.motivo_inactiva).
- Century21: el buscador marca TODO como 'enPromocion', incluso avisos cuya ficha responde
  404 "AVISO TERMINADO" -- la única señal confiable es abrir /p/<id>?json=true.
- Infocasas: flags active/deleted/sold/pausd/draft en el JSON del listado y de la ficha.
- Clasipar: clasificados de dueños sin estado; si el aviso se cae la ficha da error, y muchos
  dueños editan el título a "ALQUILADO"/"VENDIDO".
"""
import json
import re
import urllib.error
import urllib.request

_RESERVADO_RE = re.compile(r"\b(reservad[oa]s?|se[ñn]ad[oa]s?|no\s+disponible)\b", re.I)
_CERRADO_RE = {
    "alquiler": re.compile(r"\b(ya\s+)?alquilad[oa]s?\b", re.I),
    "venta": re.compile(r"\b(ya\s+)?vendid[oa]s?\b", re.I),
}


def motivo_por_titulo(titulo: str, operacion: str):
    """Solo el TÍTULO: en la descripción 'se vende alquilado' (inversión) es normal."""
    t = titulo or ""
    m = _RESERVADO_RE.search(t)
    if m:
        return f"el título dice '{m.group(0)}'"
    rx = _CERRADO_RE.get(operacion)
    m = rx.search(t) if rx else None
    if m:
        return f"el título dice '{m.group(0)}'"
    return None


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------- Century21 ----------------
def c21_vivo(id_externo):
    """(motivo_inactiva|None, entity|None). Lanza excepción solo si no se pudo determinar."""
    # OJO: el ?json=true devuelve la ficha (status 'enPromocion', isActive True) AUNQUE el aviso
    # esté terminado; la única señal es que la página normal responde 404 "AVISO TERMINADO"
    # (confirmado 15/11/2026 con la 56310). Por eso se piden las dos.
    try:
        req = urllib.request.Request(f"https://century21.com.py/p/{id_externo}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read(1)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return f"aviso terminado en Century21 ({e.code} {e.reason})", None
        raise
    try:
        d = _get_json(f"https://century21.com.py/p/{id_externo}?json=true")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return f"aviso terminado en Century21 ({e.code} {e.reason})", None
        raise
    ent = d.get("entity") or {}
    if not ent:
        return "Century21 no devolvió la ficha", None
    if ent.get("status") and ent.get("status") != "enPromocion":
        return f"estado Century21: {ent.get('status')}", ent
    return None, ent


# ---------------- Infocasas ----------------
def infocasas_motivo_flags(p: dict):
    if p.get("active") is False:
        return "inactiva en Infocasas"
    for flag, txt in (("deleted", "borrada"), ("sold", "vendida/alquilada"), ("pausd", "pausada"), ("draft", "borrador")):
        if p.get(flag):
            return f"{txt} en Infocasas"
    if p.get("soldDate"):
        return "tiene fecha de cierre en Infocasas"
    return None


def infocasas_vivo(link):
    from scrapers.infocasas import _get_html, _NEXT_DATA_RE
    try:
        html = _get_html(link)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return f"la ficha ya no existe en Infocasas ({e.code})", None
        raise
    m = _NEXT_DATA_RE.search(html)
    if not m:
        return "Infocasas no devolvió los datos de la ficha", None
    pp = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    data = pp.get("data") or {}
    if pp.get("statusCode") and int(pp["statusCode"]) >= 400 or not data:
        return "la ficha ya no existe en Infocasas", None
    return infocasas_motivo_flags(data), data


# ---------------- Clasipar ----------------
def clasipar_vivo(link, operacion):
    import requests
    r = requests.get(link, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, allow_redirects=True)
    if r.status_code >= 400:
        return f"el aviso ya no existe en Clasipar ({r.status_code})", None
    if r.url.rstrip("/") != link.rstrip("/") and not re.search(r"-\d+$", r.url.rstrip("/")):
        return "Clasipar redirige a otra página (aviso dado de baja)", None
    titulo = re.search(r"<h1[^>]*>([^<]+)</h1>", r.text)
    motivo = motivo_por_titulo(titulo.group(1) if titulo else "", operacion)
    return motivo, {"html": r.text}


# ---------------- genérico, para /api/generar ----------------
def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _comparar(prop, precio, dorm, banos):
    cambios = []
    if precio is not None and prop["precio_original"] is not None and abs(float(precio) - float(prop["precio_original"])) > 0.5:
        fmt = lambda x: f"{float(x):,.0f}".replace(",", ".")
        cambios.append(f"precio {fmt(prop['precio_original'])} -> {fmt(precio)}")
    for campo, vivo in (("dormitorios", dorm), ("banos", banos)):
        guardado = _num(prop[campo])
        vivo = _num(vivo)
        if vivo is not None and vivo < 0:
            vivo = None
        # Sin dato guardado (lotes viejos migrados) no es un "cambio": no hay con qué comparar.
        if vivo is not None and guardado is not None and guardado != vivo:
            cambios.append(f"{campo} {prop[campo]} -> {vivo:g}")
    return cambios


def revalidar(prop, vivos_remax=None):
    """Devuelve (descartar: bool, motivo: str|None). descartar=True -> ya no está activa.
    motivo sin descartar -> datos cambiaron o no se pudo verificar (no generar igual)."""
    fuente = prop["fuente"]
    try:
        if fuente == "remax":
            from scrapers import remax
            if vivos_remax is None:
                vivos_remax = remax.verificar_en_vivo([prop["id_externo"]])
            if "__error__" in vivos_remax:
                raise RuntimeError(vivos_remax["__error__"])
            c = vivos_remax.get(prop["id_externo"])
            if c is None:
                return True, "ya no aparece en RE/MAX"
            m = remax.motivo_inactiva(c)
            if m:
                return True, f"NO activa en RE/MAX ({m})"
            cambios = _comparar(prop, c.get("ListingPrice"), c.get("NumberOfBedrooms"), c.get("NumberOfBathrooms"))
        elif fuente == "century21":
            m, ent = c21_vivo(prop["id_externo"])
            if m:
                return True, m
            m = motivo_por_titulo(ent.get("encabezado"), prop["operacion"])
            if m:
                return True, m
            cambios = _comparar(prop, ent.get("precio"), ent.get("recamaras"), ent.get("banios"))
        elif fuente == "infocasas":
            m, data = infocasas_vivo(prop["link"])
            if m:
                return True, m
            m = motivo_por_titulo(data.get("title"), prop["operacion"])
            if m:
                return True, m
            cambios = _comparar(prop, (data.get("price") or {}).get("amount"), data.get("bedrooms"), data.get("bathrooms"))
        elif fuente == "clasipar":
            m, _ = clasipar_vivo(prop["link"], prop["operacion"])
            if m:
                return True, m
            cambios = []  # Clasipar no tiene campos estructurados confiables para comparar
        else:
            return False, None
    except Exception as e:
        return False, f"no se pudo verificar en {fuente} ahora ({e}) -- probá de nuevo en un rato"
    if cambios:
        return False, f"los datos cambiaron en {fuente} (" + "; ".join(cambios) + ") -- volvé a barrer antes de generarla"
    return False, None
