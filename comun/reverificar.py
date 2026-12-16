"""Re-verificación diaria de lo publicado/generado/confirmado (Fase 0, 15/11/2026).

Corre sola en segundo plano al abrir la herramienta si pasaron más de 24 h desde la última
(o con el botón del Historial). Lo que ya no está activo en la fuente se marca 'descartada' y
se anota en fotos\\BAJAR_de_Marketplace_<fecha>.txt para bajarlo de Marketplace.
Century21 se consulta despacio (se bloquea si se le pega rápido, visto el 15/11).
"""
import os
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta

from config import FOTOS_DIR
from db import get_db, get_config, set_config
from comun import verificacion
from comun.historial import marcar_estado

ESTADOS = ("publicada", "generada", "confirmada")
CADA_HORAS = 24
ESTADO = {"estado": "inactivo"}
_lock = threading.Lock()


def _debe_correr():
    ult = get_config().get("ultima_reverificacion") or ""
    try:
        return datetime.now() - datetime.fromisoformat(ult) >= timedelta(hours=CADA_HORAS)
    except ValueError:
        return True


def _correr():
    con = get_db()
    props = [dict(r) for r in con.execute(
        "SELECT * FROM propiedades WHERE estado IN (%s)" % ",".join("?" * len(ESTADOS)), ESTADOS)]
    con.close()
    ESTADO.update(estado="corriendo", inicio=datetime.now().isoformat(timespec="seconds"),
                  total=len(props), revisadas=0, descartadas=0, cambiaron=0, sin_verificar=0)
    bajar, cambios = defaultdict(list), []
    for p in props:
        descartar, motivo = verificacion.revalidar(p)
        ESTADO["revisadas"] += 1
        if descartar:
            marcar_estado(p["id"], "descartada")
            ESTADO["descartadas"] += 1
            if p["estado"] in ("publicada", "generada"):
                bajar[p.get("lote") or "-"].append(f"[{p['fuente']}] {p['id_externo']} | {p.get('tipo')} {p.get('zona')} | {motivo} | captador: {p.get('captador_nombre')}")
        elif motivo and "cambiaron" in motivo:
            ESTADO["cambiaron"] += 1
            cambios.append(f"{p.get('lote')} [{p['fuente']}] {p['id_externo']} | {motivo}")
        elif motivo:
            ESTADO["sin_verificar"] += 1
        time.sleep(1.5 if p["fuente"] == "century21" else 0.3)
    fecha = datetime.now().strftime("%Y-%m-%d")
    if bajar or cambios:
        ruta = os.path.join(FOTOS_DIR, f"BAJAR_de_Marketplace_{fecha}.txt")
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(f"\n######## Re-verificación automática {datetime.now():%Y-%m-%d %H:%M} ########\n")
            for lote in sorted(bajar):
                f.write(f"\n== {lote} ({len(bajar[lote])}) -- ya no activas, BAJAR de Marketplace\n" + "\n".join(bajar[lote]) + "\n")
            if cambios:
                f.write("\n-- Datos distintos a la fuente (corregir el anuncio) --\n" + "\n".join(cambios) + "\n")
        ESTADO["archivo"] = ruta
    ESTADO.update(estado="listo", fin=datetime.now().isoformat(timespec="seconds"))
    set_config({"ultima_reverificacion": datetime.now().isoformat(timespec="seconds")})


def lanzar(forzar=False):
    """Arranca la re-verificación en segundo plano si corresponde. Devuelve el estado."""
    with _lock:
        if ESTADO.get("estado") == "corriendo":
            return ESTADO
        if not forzar and not _debe_correr():
            return {**ESTADO, "ultima": get_config().get("ultima_reverificacion")}
        ESTADO["estado"] = "corriendo"

    def trabajo():
        try:
            _correr()
        except Exception as e:
            ESTADO.update(estado="error", error=str(e))

    threading.Thread(target=trabajo, daemon=True).start()
    return ESTADO
