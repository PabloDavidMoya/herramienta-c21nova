"""Buscador de opciones para un cliente (Fase 0, 15/11/2026).

Con lo que busca el cliente (campos busca_* del caso) se buscan propiedades del Historial que
coincidan, se ordenan (primero las confirmadas por el captador, después las publicadas) y se
VERIFICAN EN VIVO en la fuente antes de ofrecerlas: nada se ofrece si ya no está activo.
Lo que resulta inactivo se descarta en la base de paso.
"""
import re
from datetime import datetime, timedelta, timezone

from db import get_db
from comun import verificacion
from comun.consultas import confirmacion_vigente, DIAS_VIGENCIA, _parse
from comun.historial import marcar_estado
from comun.zonas import _slug
from comun.telefono import link_whatsapp

# Qué estados del Historial se pueden ofrecer, y en qué orden de preferencia.
PRIORIDAD_ESTADO = {"confirmada": 0, "publicada": 1, "generada": 1, "consultando": 2, "nueva": 3}
TOLERANCIA_PRECIO = 1.10  # hasta 10% arriba del presupuesto máximo


def _zonas(texto):
    return [_slug(z) for z in re.split(r"[,;/]| y ", texto or "") if _slug(z)]


def _confirmada(p):
    f = _parse(p.get("confirmada_fecha"))
    if p.get("estado") == "confirmada" and f and datetime.now(timezone.utc) - f <= timedelta(days=DIAS_VIGENCIA):
        return True
    return bool(confirmacion_vigente(p["id_externo"]))


def candidatas(caso):
    """Propiedades del Historial que coinciden con lo que busca el cliente (sin verificar)."""
    op = caso.get("busca_operacion")
    if op not in ("alquiler", "venta"):
        raise ValueError("Cargá primero si busca alquilar o comprar (campo 'Operación').")
    q = "SELECT * FROM propiedades WHERE operacion=? AND estado IN (%s)" % ",".join("?" * len(PRIORIDAD_ESTADO))
    args = [op, *PRIORIDAD_ESTADO]
    if caso.get("busca_tipo"):
        q += " AND tipo=?"
        args.append(caso["busca_tipo"])
    if caso.get("busca_precio_min"):
        q += " AND precio_gs>=?"
        args.append(int(caso["busca_precio_min"]))
    if caso.get("busca_precio_max"):
        q += " AND precio_gs<=?"
        args.append(int(int(caso["busca_precio_max"]) * TOLERANCIA_PRECIO))
    if caso.get("busca_dorm_min"):
        q += " AND dormitorios>=?"
        args.append(int(caso["busca_dorm_min"]))
    con = get_db()
    filas = [dict(r) for r in con.execute(q, args)]
    con.close()

    zonas = _zonas(caso.get("busca_zonas"))
    if zonas:
        filas = [p for p in filas if any(z in _slug(p.get("zona") or "") for z in zonas)]
    ya = {r.strip() for r in (caso.get("opciones_ofrecidas") or "").split(",") if r.strip()}
    ya.add(str(caso.get("ref") or "").strip())
    filas = [p for p in filas if p["id_externo"] not in ya]

    presu = int(caso["busca_precio_max"]) if caso.get("busca_precio_max") else None
    for p in filas:
        p["confirmada"] = _confirmada(p)
    filas.sort(key=lambda p: (
        0 if p["confirmada"] else 1,
        PRIORIDAD_ESTADO.get(p["estado"], 9),
        abs((p.get("precio_gs") or 0) - presu) if presu else 0,
        -(p.get("fotos_count") or 0),
    ))
    return filas


def _fmt_precio(p):
    if p.get("moneda_original") == "USD" and p.get("precio_original"):
        return f"US$ {float(p['precio_original']):,.0f}".replace(",", ".")
    return f"Gs. {int(p.get('precio_gs') or 0):,}".replace(",", ".")


def _linea_cliente(i, p):
    """Línea para el cliente: SIN link ni nombre de la fuente (regla de Pablo), solo Ref."""
    partes = [p.get("tipo") or "Propiedad", p.get("zona") or ""]
    amb = []
    if p.get("dormitorios"):
        amb.append(f"{p['dormitorios']} dorm.")
    if p.get("banos"):
        amb.append(f"{p['banos']} baño{'s' if p['banos'] != 1 else ''}")
    sufijo = " al mes" if p.get("operacion") == "alquiler" else ""
    ref = p.get("id_externo") or p.get("ref")
    return f"{i}) {' en '.join(x for x in partes if x)}{' · ' + ', '.join(amb) if amb else ''} · {p.get('precio') or _fmt_precio(p)}{sufijo} · Ref. {ref}"


def buscar(caso, n=3, max_verificar=12):
    """Hasta n opciones ACTIVAS (verificadas en vivo). Devuelve también el mensaje para el cliente."""
    filas = candidatas(caso)
    total = len(filas)
    opciones, descartadas, sin_verificar = [], [], []
    for p in filas[:max_verificar]:
        if len(opciones) >= n:
            break
        descartar, motivo = verificacion.revalidar(p)
        if descartar:
            marcar_estado(p["id"], "descartada")
            descartadas.append({"ref": p["id_externo"], "motivo": motivo})
            continue
        if motivo:  # cambió algo o no se pudo verificar: no se ofrece a ciegas
            sin_verificar.append({"ref": p["id_externo"], "motivo": motivo})
            continue
        opciones.append({
            "id": p["id"], "ref": p["id_externo"], "fuente": p["fuente"], "estado": p["estado"], "operacion": p.get("operacion"),
            "tipo": p.get("tipo"), "zona": p.get("zona"), "precio": _fmt_precio(p),
            "dormitorios": p.get("dormitorios"), "banos": p.get("banos"), "link": p.get("link"),
            "captador_nombre": p.get("captador_nombre"), "tel_captador": p.get("tel_captador"),
            "confirmada": p["confirmada"], "carpeta": p.get("carpeta"),
            # sin confirmar: link al captador con el mensaje de "tengo un cliente interesado"
            "link_captador": None if p["confirmada"] else link_whatsapp(p.get("tel_captador"), p["id_externo"]),
        })
    nombre = (caso.get("cliente_nombre") or "").split()[0] if caso.get("cliente_nombre") else ""
    if opciones:
        mensaje = (f"¡Hola{(' ' + nombre) if nombre else ''}! Te paso opciones que coinciden con lo que buscás:\n"
                   + "\n".join(_linea_cliente(i + 1, o) for i, o in enumerate(opciones))
                   + "\n¿Cuál te interesa? Te paso fotos y coordinamos una visita 😊")
    else:
        mensaje = ""
    return {
        "opciones": opciones,
        "mensaje_cliente": mensaje,
        "coincidencias_totales": total,
        "descartadas_por_inactivas": descartadas,
        "no_verificables": sin_verificar,
        "faltan_confirmar": [o["ref"] for o in opciones if not o["confirmada"]],
    }


def buscar_en_fuentes(caso, fuentes=("century21", "remax", "infocasas"), limite=15):
    """Mini-barrido EN VIVO con lo que busca el cliente, cuando el Historial no alcanza.
    Lo que encuentra entra al Historial como 'nueva' (hay que consultar al captador antes de
    ofrecerlo). Los scrapers ya traen solo fichas activas. Devuelve (cantidad_nuevas, errores)."""
    import db as _db
    from scrapers import century21, remax, infocasas, clasipar
    from comun import historial
    scrapers = {"century21": century21, "remax": remax, "infocasas": infocasas, "clasipar": clasipar}
    op = caso.get("busca_operacion")
    if op not in ("alquiler", "venta"):
        raise ValueError("Cargá primero si busca alquilar o comprar (campo 'Operación').")
    zonas = _zonas(caso.get("busca_zonas"))
    if not zonas:
        raise ValueError("Cargá al menos una zona o barrio para buscar en las fuentes.")
    cfg = _db.get_config()

    def zona_ok(estado, municipio):
        texto = _slug(f"{municipio or ''} {estado or ''}")
        return any(z in texto for z in zonas)

    pmin = int(caso["busca_precio_min"]) if caso.get("busca_precio_min") else None
    pmax = int(int(caso["busca_precio_max"]) * TOLERANCIA_PRECIO) if caso.get("busca_precio_max") else None
    dmin = int(caso["busca_dorm_min"]) if caso.get("busca_dorm_min") else None

    def filtro(item):
        if caso.get("busca_tipo") and item.get("tipo") != caso["busca_tipo"]:
            return False
        if dmin and (item.get("dormitorios") or 0) < dmin:
            return False
        if pmin and item["precio_gs"] < pmin:
            return False
        if pmax and item["precio_gs"] > pmax:
            return False
        return True

    nuevas, errores = 0, []
    for f in fuentes:
        try:
            res, _visto, _omit = scrapers[f].buscar(op, zona_ok, cfg, historial.ya_registrada,
                                                    limite=limite, filtro_fn=filtro)
        except Exception as e:
            errores.append(f"{f}: {e}")
            continue
        for c in res:
            historial.upsert_candidata({**c, "datos": {"fotos_urls": c["fotos_urls"], "descripcion": c["descripcion"],
                                                       "lat": c.get("lat"), "lon": c.get("lon")}})
            nuevas += 1
    return nuevas, errores
