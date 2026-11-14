"""Listado de contactos de captación (negocios encontrados en Google Maps): se guardan en la
tabla `contactos` para no repetirlos entre búsquedas y para llevar el seguimiento
(pendiente -> contactado -> interesado / descartado)."""
import csv
import io
from datetime import datetime, timezone
from urllib.parse import quote

from db import get_db
from comun.telefono import normalizar_wa

ESTADOS = {"pendiente", "contactado", "interesado", "descartado"}

RUBROS_SUGERIDOS = [
    "inmobiliaria",
    "constructora",
    "desarrolladora inmobiliaria",
    "administración de propiedades",
    "escribanía",
    "estudio de arquitectura",
    "loteadora",
]


def _ahora():
    return datetime.now(timezone.utc).isoformat()


def link_whatsapp(telefono, nombre, zona, plantilla: str):
    """Solo celulares (09xx -> 5959xx): a un fijo no le llega WhatsApp."""
    wa = normalizar_wa(telefono)
    if not wa or not wa.startswith("5959"):
        return None
    try:
        mensaje = plantilla.format(nombre=nombre or "", zona=zona or "")
    except (KeyError, IndexError, ValueError):
        mensaje = plantilla
    return f"https://wa.me/{wa}?text={quote(mensaje)}"


def guardar(lugares: list[dict], rubro: str, zona: str) -> list[int]:
    """Inserta los nuevos como 'pendiente'; a los que ya estaban solo les refresca los datos
    de contacto (no pisa estado ni nota). Devuelve los ids en el mismo orden."""
    con = get_db()
    ids = []
    ahora = _ahora()
    for l in lugares:
        fila = con.execute("SELECT id FROM contactos WHERE place_id=?", (l["place_id"],)).fetchone()
        if fila is None:
            cur = con.execute(
                """INSERT INTO contactos (place_id, nombre, rubro, zona, direccion, telefono, web,
                   rating, resenas, maps_url, estado, nota, primer_visto, actualizado)
                   VALUES (?,?,?,?,?,?,?,?,?,?, 'pendiente', '', ?, ?)""",
                (l["place_id"], l["nombre"], rubro, zona, l["direccion"], l["telefono"], l["web"],
                 l["rating"], l["resenas"], l["maps_url"], ahora, ahora),
            )
            ids.append(cur.lastrowid)
        else:
            con.execute(
                """UPDATE contactos SET nombre=?, direccion=?, telefono=?, web=?, rating=?, resenas=?,
                   maps_url=? WHERE id=?""",
                (l["nombre"], l["direccion"], l["telefono"], l["web"], l["rating"], l["resenas"],
                 l["maps_url"], fila["id"]),
            )
            ids.append(fila["id"])
    con.commit()
    con.close()
    return ids


def listar(estado=None, rubro=None, zona=None, ids=None) -> list[dict]:
    con = get_db()
    q = "SELECT * FROM contactos WHERE 1=1"
    args = []
    if estado:
        q += " AND estado=?"
        args.append(estado)
    if rubro:
        q += " AND rubro LIKE ?"
        args.append(f"%{rubro}%")
    if zona:
        q += " AND zona LIKE ?"
        args.append(f"%{zona}%")
    if ids is not None:
        if not ids:
            con.close()
            return []
        q += f" AND id IN ({','.join('?' * len(ids))})"
        args.extend(ids)
    q += " ORDER BY actualizado DESC, nombre"
    filas = [dict(r) for r in con.execute(q, args).fetchall()]
    con.close()
    return filas


def actualizar(cid: int, estado=None, nota=None):
    if estado is not None and estado not in ESTADOS:
        raise ValueError(f"estado inválido: {estado}")
    con = get_db()
    if estado is not None:
        con.execute("UPDATE contactos SET estado=?, actualizado=? WHERE id=?", (estado, _ahora(), cid))
    if nota is not None:
        con.execute("UPDATE contactos SET nota=?, actualizado=? WHERE id=?", (nota, _ahora(), cid))
    con.commit()
    con.close()


def a_csv(filas: list[dict]) -> str:
    """CSV con BOM para que Excel lo abra con acentos bien."""
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Nombre", "Rubro", "Zona", "Dirección", "Teléfono", "WhatsApp", "Web", "Rating",
                "Reseñas", "Google Maps", "Estado", "Nota"])
    for f in filas:
        wa = normalizar_wa(f.get("telefono"))
        w.writerow([
            f["nombre"], f["rubro"], f["zona"], f.get("direccion") or "", f.get("telefono") or "",
            f"+{wa}" if wa and wa.startswith("5959") else "", f.get("web") or "",
            f.get("rating") or "", f.get("resenas") or "", f.get("maps_url") or "",
            f["estado"], f.get("nota") or "",
        ])
    return buf.getvalue()
