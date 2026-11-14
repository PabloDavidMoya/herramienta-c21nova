"""Chequea que el link público de una propiedad realmente cargue antes de bajar fotos y
armar la carpeta -- para no repetir el caso de la propiedad 50425 (rota en Century21 del
lado de ellos, pero la herramienta la generaba igual porque nunca se fijaba)."""
import requests


def link_vivo(url: str, timeout: float = 10) -> bool | None:
    """True si el link carga, False si el sitio responde con un error claro (4xx/5xx),
    None si no se pudo determinar (timeout, problema de red) -- en ese caso no bloqueamos,
    porque puede ser un corte nuestro y no de la propiedad."""
    if not url:
        return None
    try:
        # requests y no urllib: algunos portales (Clasipar) no validan con urllib en Windows.
        resp = requests.head(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout, allow_redirects=True)
        if resp.status_code == 405:  # sitios que no aceptan HEAD
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout, stream=True)
        return resp.status_code < 400
    except Exception:
        return None
