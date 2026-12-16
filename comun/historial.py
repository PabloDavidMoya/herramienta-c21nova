import json
from datetime import datetime, timezone

from db import get_db
from comun.zonas import _slug, es_filtro_conocido, label_coincide

ESTADOS_FINALES = {"generada", "publicada", "rechazada", "descartada"}
# En consulta con el captador (Fase 0): no son finales, pero tampoco deben volver a salir como
# candidatas nuevas en otro barrido.
ESTADOS_EN_CURSO = {"consultando", "confirmada"}


def _ahora():
    return datetime.now(timezone.utc).isoformat()


def ya_registrada(fuente: str, id_externo: str) -> bool:
    con = get_db()
    row = con.execute(
        "SELECT estado FROM propiedades WHERE fuente=? AND id_externo=?",
        (fuente, str(id_externo)),
    ).fetchone()
    con.close()
    return row is not None and row["estado"] in (ESTADOS_FINALES | ESTADOS_EN_CURSO)


def upsert_candidata(c: dict) -> int:
    """Inserta la candidata como 'nueva' si no existe, o si existe pero sigue en 'nueva'
    actualiza sus datos (no pisa estados finales como generada/publicada/rechazada/descartada)."""
    con = get_db()
    existente = con.execute(
        "SELECT id, estado FROM propiedades WHERE fuente=? AND id_externo=?",
        (c["fuente"], str(c["id_externo"])),
    ).fetchone()
    ahora = _ahora()
    datos_json = json.dumps(c.get("datos", {}), ensure_ascii=False)
    if existente is None:
        cur = con.execute(
            """INSERT INTO propiedades
               (fuente, id_externo, operacion, tipo, zona, precio_gs, precio_original,
                moneda_original, nota_precio, dormitorios, banos, m2, fotos_count, link,
                captador_nombre, tel_captador,
                estado, datos_json, primer_visto, actualizado)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'nueva', ?, ?, ?)""",
            (
                c["fuente"], str(c["id_externo"]), c["operacion"], c.get("tipo"), c.get("zona"),
                c.get("precio_gs"), c.get("precio_original"), c.get("moneda_original"),
                c.get("nota_precio", ""), c.get("dormitorios"), c.get("banos"), c.get("m2"),
                c.get("fotos_count"), c.get("link"),
                c.get("captador_nombre"), c.get("tel_captador"),
                datos_json, ahora, ahora,
            ),
        )
        con.commit()
        pid = cur.lastrowid
    else:
        pid = existente["id"]
        if existente["estado"] == "nueva":
            con.execute(
                """UPDATE propiedades SET operacion=?, tipo=?, zona=?, precio_gs=?, precio_original=?,
                   moneda_original=?, nota_precio=?, dormitorios=?, banos=?, m2=?, fotos_count=?,
                   link=?, captador_nombre=?, tel_captador=?, datos_json=?, actualizado=? WHERE id=?""",
                (
                    c["operacion"], c.get("tipo"), c.get("zona"), c.get("precio_gs"),
                    c.get("precio_original"), c.get("moneda_original"), c.get("nota_precio", ""),
                    c.get("dormitorios"), c.get("banos"), c.get("m2"), c.get("fotos_count"),
                    c.get("link"), c.get("captador_nombre"), c.get("tel_captador"),
                    datos_json, ahora, pid,
                ),
            )
            con.commit()
    con.close()
    return pid


def marcar_generada(prop_id: int, lote: str, carpeta: str):
    con = get_db()
    con.execute(
        "UPDATE propiedades SET estado='generada', lote=?, carpeta=?, actualizado=? WHERE id=?",
        (lote, carpeta, _ahora(), prop_id),
    )
    con.commit()
    con.close()


def guardar_telefono(prop_id: int, telefono: str):
    """Teléfono del captador cargado a mano (ej. Clasipar, que lo oculta detrás de un botón).
    No cambia el estado: una 'nueva' sigue siendo 'nueva'."""
    con = get_db()
    con.execute(
        "UPDATE propiedades SET tel_captador=?, actualizado=? WHERE id=?",
        ((telefono or "").strip() or None, _ahora(), prop_id),
    )
    con.commit()
    con.close()


def marcar_estado(prop_id: int, estado: str):
    if estado not in ESTADOS_FINALES | ESTADOS_EN_CURSO | {"nueva"}:
        raise ValueError(f"estado inválido: {estado}")
    con = get_db()
    con.execute(
        "UPDATE propiedades SET estado=?, actualizado=? WHERE id=?",
        (estado, _ahora(), prop_id),
    )
    con.commit()
    con.close()


def obtener(prop_id: int):
    con = get_db()
    row = con.execute("SELECT * FROM propiedades WHERE id=?", (prop_id,)).fetchone()
    con.close()
    return dict(row) if row else None


def zonas_usadas():
    con = get_db()
    rows = con.execute("SELECT DISTINCT zona FROM propiedades WHERE zona IS NOT NULL AND zona != ''").fetchall()
    con.close()
    return sorted((r["zona"] for r in rows), key=str.lower)


def listar(estado=None, fuente=None, lote=None, id_externo=None,
           dorm_min=None, dorm_max=None, banos_min=None, banos_max=None, zona=None):
    con = get_db()
    q = "SELECT * FROM propiedades WHERE 1=1"
    args = []
    for col, minimo, maximo in (("dormitorios", dorm_min, dorm_max), ("banos", banos_min, banos_max)):
        if minimo is not None or maximo is not None:
            q += f" AND {col} >= ?"
            args.append(max(minimo or 0, 0))
        if maximo is not None:
            q += f" AND {col} <= ?"
            args.append(maximo)
    if estado:
        q += " AND estado=?"
        args.append(estado)
    if fuente:
        q += " AND fuente=?"
        args.append(fuente)
    if lote:
        q += " AND lote LIKE ?"
        args.append(f"%{lote}%")
    if id_externo:
        q += " AND id_externo LIKE ?"
        args.append(f"%{id_externo}%")
    q += " ORDER BY actualizado DESC"
    rows = con.execute(q, args).fetchall()
    con.close()
    filas = [dict(r) for r in rows]
    if zona and es_filtro_conocido(zona):
        # Opción del desplegable: grupo ('g:gran_asuncion'), zona ('luque') o barrio
        # ('asuncion:villa_morra'), clasificando el texto guardado de cada propiedad.
        filas = [f for f in filas if label_coincide(f.get("zona") or "", zona)]
    elif zona:
        # Texto libre. En Python y no con LIKE: las zonas vienen con acentos/mayúsculas distintos según la
        # fuente ("Lambaré"/"lambare", "Fernando De La Mora"/"Fernando de la Mora").
        buscado = _slug(zona)
        filas = [f for f in filas if buscado in _slug(f.get("zona") or "")]
    return filas


def registrar_barrido(fuentes, operacion, zonas, cantidad_pedida, candidatas_encontradas):
    con = get_db()
    con.execute(
        "INSERT INTO barridos (fecha, fuentes, operacion, zonas, cantidad_pedida, candidatas_encontradas) "
        "VALUES (?,?,?,?,?,?)",
        (_ahora(), ",".join(fuentes), operacion, ",".join(zonas), cantidad_pedida, candidatas_encontradas),
    )
    con.commit()
    con.close()


def siguiente_nombre_lote() -> str:
    r"""Mira fotos\loteN\ existentes (incluye los viejos de herramientas\lote*.py) y sugiere loteN+1."""
    import os
    import re
    from config import FOTOS_DIR

    maxn = 0
    if os.path.isdir(FOTOS_DIR):
        for d in os.listdir(FOTOS_DIR):
            m = re.match(r"lote(\d+)", d)
            if m:
                maxn = max(maxn, int(m.group(1)))
    return f"lote{maxn + 1}"
