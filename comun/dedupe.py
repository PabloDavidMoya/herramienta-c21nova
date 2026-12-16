"""Deduplicado entre candidatas de distintas fuentes -- misma idea que lote9_barrido.py:
mismas coordenadas (~25m), mismos dormitorios, precio dentro de +-8%."""
import json
import math
import re

PRIORIDAD_FUENTE = {"century21": 1, "remax": 2, "infocasas": 3, "clasipar": 4}


def clave_descripcion(descripcion: str) -> str:
    d = re.sub(r"\s+", " ", descripcion or "").strip().lower()
    return d[:60]


def _distancia_m(lat1, lon1, lat2, lon2) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (float(lat1), float(lon1), float(lat2), float(lon2)))
    a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(a))  # metros


def es_duplicado_coordenadas(a: dict, b: dict, tolerancia_m=25, tolerancia_precio=0.08) -> bool:
    try:
        d = _distancia_m(a["lat"], a["lon"], b["lat"], b["lon"])
    except (TypeError, ValueError, KeyError):
        return False
    if d > tolerancia_m:
        return False
    if a.get("dormitorios") != b.get("dormitorios"):
        return False
    pa, pb = a.get("precio_gs"), b.get("precio_gs")
    if not pa or not pb:
        return False
    if abs(pa - pb) > tolerancia_precio * max(pa, pb):
        return False
    return True


def es_duplicado_de_historial(candidata: dict, filas_historial: list, incluir_nuevas: bool = False) -> bool:
    """Compara una candidata contra lo que ya se guardó en barridos anteriores (de cualquier
    fuente) -- detecta la misma propiedad real publicada en otro portal con otro ID externo,
    que el cruce de dedupe.es_duplicado_coordenadas() entre fuentes no ve porque solo compara
    dentro de un mismo barrido, no contra lo ya guardado en sesiones previas.
    Por default solo cuenta como "ya vista" si el registro quedó en un estado final (generada/
    publicada/rechazada/descartada) -- evita que algo ya publicado por Century21/RE-MAX
    reaparezca como candidata nueva vía Infocasas (o viceversa). Con incluir_nuevas=True
    también cuenta las que quedaron en 'nueva' sin acción, para que un barrido repetido no
    vuelva a mostrar siempre lo mismo."""
    for fila in filas_historial:
        mismo_id = fila["fuente"] == candidata["fuente"] and str(fila["id_externo"]) == str(candidata["id_externo"])
        if fila["estado"] == "nueva" and not incluir_nuevas:
            continue
        if mismo_id:
            return True
        # Cruce por coordenadas SOLO entre portales distintos: dentro de una misma fuente, las
        # coordenadas iguales son otras unidades del mismo edificio, no la misma propiedad.
        if fila["fuente"] == candidata["fuente"]:
            continue
        try:
            datos = json.loads(fila.get("datos_json") or "{}")
        except (TypeError, ValueError):
            continue
        historico = {
            "lat": datos.get("lat"), "lon": datos.get("lon"),
            "dormitorios": fila.get("dormitorios"), "precio_gs": fila.get("precio_gs"),
        }
        if es_duplicado_coordenadas(candidata, historico):
            return True
    return False


def elegir_preferida(a: dict, b: dict) -> dict:
    """Entre dos candidatas duplicadas, prioriza Century21 sobre RE/MAX."""
    pa = PRIORIDAD_FUENTE.get(a.get("fuente"), 9)
    pb = PRIORIDAD_FUENTE.get(b.get("fuente"), 9)
    return a if pa <= pb else b
