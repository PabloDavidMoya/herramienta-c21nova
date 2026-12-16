"""Consulta de disponibilidad a captadores ANTES de generar/publicar (Fase 0, 15/11/2026).

Nuevo orden del lote, pedido de Pablo:
  barrido (solo datos) -> verificación en vivo en la fuente -> consulta AGRUPADA por captador
  -> solo las que el captador confirma se generan (fotos + texto) y se publican.

Estados de `propiedades` que agrega este flujo:
  nueva -> consultando (mensaje enviado al captador) -> confirmada (dijo que sí) -> generada ...
                                                     -> descartada (no disponible)
Una confirmación vale DIAS_VIGENCIA días; pasado eso hay que volver a preguntar.
"""
import json
import os
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from config import FOTOS_DIR
from db import get_db, get_config
from comun.telefono import normalizar_wa

DIAS_VIGENCIA = 7
HORAS_SIN_RESPUESTA = 48
CONFIRMADOS_PATH = os.path.normpath(os.path.join(FOTOS_DIR, "..", "base", "confirmados.json"))


def _ahora():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _ahora()).isoformat()


def _parse(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fmt_precio(p):
    if p.get("moneda_original") == "USD" and p.get("precio_original"):
        return f"US$ {float(p['precio_original']):,.0f}".replace(",", ".")
    return f"Gs. {int(p.get('precio_gs') or 0):,}".replace(",", ".")


def _linea_ref(p):
    partes = [f"Ref. {p['id_externo']}", p.get("tipo") or "", p.get("zona") or "", _fmt_precio(p)]
    return " · ".join(x for x in partes if x)


_EMPRESA = ("inmo", "inmobiliaria", "inmuebles", "real estate", "propiedades", "bienes raices",
            "bienes raíces", " s.a", " sa", " srl", "negocios", "group", "grupo")


def _saludo(captador_nombre):
    """Nombre de pila para el saludo; 'colega' si es una empresa o no hay nombre."""
    n = (captador_nombre or "").strip()
    bajo = f" {n.lower()} "
    # " sa"/" srl" solo como palabra suelta: "Sanabria" no es una S.A. (18/11/2026)
    if not n or any((w + " ") in bajo if w.startswith(" ") else w in bajo for w in _EMPRESA):
        return "colega"
    primero = n.split()[0]
    return primero.capitalize() if primero.isupper() or primero.islower() else primero


def armar_mensaje(captador_nombre, props, plantilla):
    nombre = _saludo(captador_nombre)
    lineas = "\n".join(f"- {_linea_ref(p)}" for p in props)
    return plantilla.format(nombre=nombre, lista=lineas, cantidad=len(props))


# ---------------- confirmados.json ----------------
def _leer_confirmados():
    try:
        with open(CONFIRMADOS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def confirmacion_vigente(id_externo):
    """Fecha (str) de la confirmación en confirmados.json si tiene menos de DIAS_VIGENCIA días."""
    c = _leer_confirmados().get(str(id_externo))
    if not c:
        return None
    fecha = _parse(c.get("confirmado"))
    if fecha and _ahora() - fecha <= timedelta(days=DIAS_VIGENCIA):
        return c.get("confirmado")
    return None


def _guardar_en_confirmados(p, nota):
    datos = _leer_confirmados()
    clave = str(p["id_externo"])
    previo = datos.get(clave, {})
    previo.update({
        "propiedad": _linea_ref(p),
        "captador": p.get("captador_nombre"),
        "wa_captador": p.get("tel_captador"),
        "confirmado": _ahora().astimezone().strftime("%Y-%m-%d"),
        "fuente": "herramienta_web: consulta previa a publicar",
    })
    if nota:
        previo["notas"] = nota
    datos[clave] = previo
    tmp = CONFIRMADOS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIRMADOS_PATH)


# ---------------- consultas ----------------
def captadores_consultados_hoy():
    hoy = _ahora().astimezone().date()
    con = get_db()
    rows = con.execute(
        "SELECT DISTINCT tel_captador, consulta_fecha FROM propiedades WHERE consulta_fecha IS NOT NULL"
    ).fetchall()
    con.close()
    tels = set()
    for r in rows:
        f = _parse(r["consulta_fecha"])
        if f and f.astimezone().date() == hoy:
            tels.add(normalizar_wa(r["tel_captador"]) or r["tel_captador"])
    return len(tels)


def preparar(ids):
    """Agrupa las propiedades elegidas por captador y arma un mensaje por grupo.
    No cambia estados: eso pasa al marcar el grupo como enviado."""
    cfg = get_config()
    tope = int(cfg.get("tope_captadores_dia") or 15)
    plantilla = cfg.get("msg_consulta_captador")
    con = get_db()
    marcas = ",".join("?" * len(ids)) or "NULL"
    props = [dict(r) for r in con.execute(f"SELECT * FROM propiedades WHERE id IN ({marcas})", ids)]
    con.close()

    grupos, sin_tel, ya_confirmadas, no_aptas = OrderedDict(), [], [], []
    for p in props:
        if p["estado"] not in ("nueva", "consultando"):
            no_aptas.append({"id": p["id"], "id_externo": p["id_externo"], "motivo": f"estado {p['estado']}"})
            continue
        vig = confirmacion_vigente(p["id_externo"])
        if vig:
            ya_confirmadas.append({"id": p["id"], "id_externo": p["id_externo"], "confirmado": vig})
            continue
        wa = normalizar_wa(p.get("tel_captador"))
        if not wa:
            sin_tel.append({"id": p["id"], "id_externo": p["id_externo"], "link": p.get("link"),
                            "captador_nombre": p.get("captador_nombre")})
            continue
        grupos.setdefault(wa, {"wa": wa, "captador_nombre": p.get("captador_nombre"), "props": []})["props"].append(p)

    usados = captadores_consultados_hoy()
    disponibles = max(tope - usados, 0)
    salida = []
    for i, g in enumerate(grupos.values()):
        msg = armar_mensaje(g["captador_nombre"], g["props"], plantilla)
        salida.append({
            "wa": g["wa"],
            "captador_nombre": g["captador_nombre"] or "Sin nombre",
            "ids": [p["id"] for p in g["props"]],
            "refs": [_linea_ref(p) for p in g["props"]],
            "mensaje": msg,
            "link": f"https://wa.me/{g['wa']}?text={quote(msg)}",
            "dentro_del_tope": i < disponibles,
        })
    return {
        "grupos": salida,
        "sin_telefono": sin_tel,
        "ya_confirmadas": ya_confirmadas,
        "no_aptas": no_aptas,
        "tope_dia": tope,
        "consultados_hoy": usados,
        "quedan_hoy": disponibles,
    }


def marcar_enviada(ids):
    ahora = _iso()
    con = get_db()
    marcas = ",".join("?" * len(ids))
    con.execute(
        f"UPDATE propiedades SET estado='consultando', consulta_fecha=?, actualizado=? "
        f"WHERE id IN ({marcas}) AND estado IN ('nueva','consultando')",
        [ahora, ahora, *ids],
    )
    con.commit()
    con.close()


def registrar_respuesta(pid, disponible, nota=""):
    con = get_db()
    row = con.execute("SELECT * FROM propiedades WHERE id=?", (pid,)).fetchone()
    if not row:
        con.close()
        raise ValueError("propiedad no encontrada")
    p = dict(row)
    ahora = _iso()
    estado = "confirmada" if disponible else "descartada"
    con.execute(
        "UPDATE propiedades SET estado=?, respuesta_captador=?, confirmada_fecha=?, actualizado=? WHERE id=?",
        (estado, (nota or "").strip() or None, ahora if disponible else None, ahora, pid),
    )
    con.commit()
    con.close()
    if disponible:
        _guardar_en_confirmados(p, nota)
    p.update(estado=estado, respuesta_captador=nota, confirmada_fecha=ahora if disponible else None)
    return p


def listar_pendientes():
    """Consultas enviadas sin respuesta (agrupadas por captador) + confirmadas listas para generar."""
    con = get_db()
    consultando = [dict(r) for r in con.execute(
        "SELECT * FROM propiedades WHERE estado='consultando' ORDER BY consulta_fecha")]
    confirmadas = [dict(r) for r in con.execute(
        "SELECT * FROM propiedades WHERE estado='confirmada' ORDER BY confirmada_fecha DESC")]
    con.close()
    ahora = _ahora()
    grupos = OrderedDict()
    for p in consultando:
        f = _parse(p.get("consulta_fecha"))
        horas = int((ahora - f).total_seconds() // 3600) if f else None
        clave = normalizar_wa(p.get("tel_captador")) or p.get("tel_captador") or "?"
        g = grupos.setdefault(clave, {"wa": clave, "captador_nombre": p.get("captador_nombre") or "Sin nombre",
                                      "horas": horas, "props": []})
        g["props"].append({"id": p["id"], "id_externo": p["id_externo"], "fuente": p["fuente"],
                           "ref": _linea_ref(p), "link": p.get("link")})
    for g in grupos.values():
        g["vencida"] = g["horas"] is not None and g["horas"] >= HORAS_SIN_RESPUESTA
    for p in confirmadas:
        f = _parse(p.get("confirmada_fecha"))
        p["dias"] = (ahora - f).days if f else None
        p["vencida"] = p["dias"] is not None and p["dias"] > DIAS_VIGENCIA
        p["ref"] = _linea_ref(p)
        p.pop("datos_json", None)
    return {"consultando": list(grupos.values()), "confirmadas": confirmadas,
            "horas_sin_respuesta": HORAS_SIN_RESPUESTA, "dias_vigencia": DIAS_VIGENCIA}


def motivo_no_generar(prop):
    """None si se puede generar: confirmada por el captador hace <= DIAS_VIGENCIA días
    (en la herramienta o en confirmados.json). Si no, el motivo."""
    f = _parse(prop.get("confirmada_fecha"))
    if prop.get("estado") == "confirmada" and f:
        if _ahora() - f <= timedelta(days=DIAS_VIGENCIA):
            return None
        return f"la confirmación del captador tiene más de {DIAS_VIGENCIA} días: volvé a consultarle"
    if confirmacion_vigente(prop["id_externo"]):
        return None
    return "el captador todavía no confirmó que está disponible: consultale primero (Consultas a captadores)"
