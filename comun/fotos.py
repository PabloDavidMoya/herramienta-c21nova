import os
import time

import requests


def descargar_fotos(urls: list[str], dest_dir: str, max_fotos: int | None = None, sleep: float = 0.15):
    """max_fotos None o <= 0 = bajar todas las fotos de la propiedad."""
    os.makedirs(dest_dir, exist_ok=True)
    if max_fotos and max_fotos > 0:
        urls = urls[:max_fotos]
    bajadas, errores = [], []
    for k, url in enumerate(urls, 1):
        path = os.path.join(dest_dir, f"{k:02d}.jpg")
        if os.path.exists(path):
            bajadas.append(path)
            continue
        ok = False
        for intento in range(2):
            try:
                # requests (certifi) y no urllib: el CDN de Clasipar no manda su certificado
                # intermedio y urllib falla con CERTIFICATE_VERIFY_FAILED en Windows.
                resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
                resp.raise_for_status()
                data = resp.content
                with open(path, "wb") as f:
                    f.write(data)
                ok = True
                break
            except Exception as e:
                ultimo_error = str(e)
            time.sleep(0.3)
        if ok:
            bajadas.append(path)
        else:
            errores.append({"url": url, "motivo": ultimo_error})
        time.sleep(sleep)
    return bajadas, errores
