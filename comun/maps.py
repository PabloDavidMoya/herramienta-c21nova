"""Búsqueda de negocios en Google Maps (Places API "New" - Text Search) para armar listados de
captación: inmobiliarias, constructoras, etc. por zona, con teléfono, web y link a Maps.

Necesita una API key de Google Cloud con "Places API (New)" habilitada, cargada en Config
(clave google_maps_key). Cada página de resultados (hasta 20 lugares) es 1 request facturable;
Google da un cupo gratis mensual por SKU, para el volumen de esta herramienta suele alcanzar.
"""
import time

import requests

URL_TEXT_SEARCH = "https://places.googleapis.com/v1/places:searchText"
CAMPOS = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.nationalPhoneNumber",
    "places.internationalPhoneNumber",
    "places.websiteUri",
    "places.rating",
    "places.userRatingCount",
    "places.googleMapsUri",
    "places.businessStatus",
    "nextPageToken",
])


class ErrorMaps(Exception):
    pass


def buscar_lugares(api_key: str, consulta: str, max_resultados: int = 20) -> list[dict]:
    if not api_key:
        raise ErrorMaps("Falta la API key de Google Maps: cargala en la pestaña Config.")
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": CAMPOS,
    }
    body = {"textQuery": consulta, "languageCode": "es", "regionCode": "PY", "pageSize": 20}
    lugares = []
    while len(lugares) < max_resultados:
        resp = requests.post(URL_TEXT_SEARCH, json=body, headers=headers, timeout=30)
        if resp.status_code != 200:
            try:
                msg = resp.json().get("error", {}).get("message") or resp.text
            except ValueError:
                msg = resp.text
            raise ErrorMaps(f"Google Maps respondió {resp.status_code}: {msg[:300]}")
        data = resp.json()
        for p in data.get("places") or []:
            if p.get("businessStatus") == "CLOSED_PERMANENTLY":
                continue
            lugares.append(_normalizar(p))
        token = data.get("nextPageToken")
        if not token:
            break
        body = {**body, "pageToken": token}
        time.sleep(0.5)
    return lugares[:max_resultados]


def _normalizar(p: dict) -> dict:
    return {
        "place_id": p.get("id"),
        "nombre": (p.get("displayName") or {}).get("text") or "Sin nombre",
        "direccion": p.get("formattedAddress"),
        "telefono": p.get("nationalPhoneNumber") or p.get("internationalPhoneNumber"),
        "web": p.get("websiteUri"),
        "rating": p.get("rating"),
        "resenas": p.get("userRatingCount"),
        "maps_url": p.get("googleMapsUri"),
    }
