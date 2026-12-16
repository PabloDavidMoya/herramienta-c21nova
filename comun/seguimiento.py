"""Seguimiento de clientes: cada consulta es un "caso" (cliente + propiedad + captador) que
avanza por etapas, con su línea de tiempo de eventos, mensajes listos para mandar y alertas
de lo que se está enfriando.

WhatsApp NO está conectado (opción C, decisión de Pablo 15/11/2026): los mensajes salen como
links wa.me desde el WhatsApp de Pablo, y lo que responden el cliente/captador se anota a mano
o lo anota el agente lead-sweep vía la API (/api/casos...)."""
import csv
import io
import json
import os
import re
from datetime import datetime, timedelta
from urllib.parse import quote

from config import ROOT
from db import get_db
from comun.telefono import normalizar_wa, MENSAJE_CAPTADOR

# (clave, etiqueta, horas sin movimiento antes de alertar, qué hacer)
ETAPAS = [
    ("nuevo", "Nuevo", 2, "Responder e identificar la propiedad"),
    ("pedir_wa", "Pidiendo WhatsApp", 24, "Insistir: todavía no pasó su WhatsApp"),
    ("consultar_captador", "Consultar captador", 2, "Escribirle al captador por disponibilidad"),
    ("esperando_captador", "Esperando captador", 4, "El captador no responde: recordarle"),
    ("ficha_enviada", "Ficha enviada", 24, "Preguntar qué le pareció y proponer visita"),
    ("visita", "Visita agendada", None, None),
    ("cerrado", "Cerrado", None, None),
    ("descartado", "Descartado", None, None),
]
CLAVES_ETAPA = [e[0] for e in ETAPAS]
CANALES = {"messenger", "whatsapp", "otro"}
QUIENES = {"cliente", "captador", "pablo", "amy", "sistema"}
CAMPOS_EDITABLES = {"cliente_nombre", "cliente_wa", "canal", "ref", "propiedad",
                    "captador_nombre", "captador_wa", "visita_en", "nota",
                    # qué busca el cliente (Fase 0)
                    "busca_operacion", "busca_tipo", "busca_zonas", "busca_precio_min",
                    "busca_precio_max", "busca_dorm_min", "busca_uso", "opciones_ofrecidas"}

CTA = ("Te cuento que este tipo de propiedad se {verbo} rápido por la zona, así que te recomiendo "
       "que coordinemos la visita cuanto antes para que no se te escape 😊 ¿Te parece hoy o mañana?")

# Mensajes listos. destino: a quién va. etapa: a qué etapa pasa el caso al usarlo (None = queda).
ACCIONES = {
    "pedir_wa": {
        "label": "Pedir WhatsApp", "destino": "cliente", "etapa": "pedir_wa",
        "texto": "¡Hola {nombre}! 👋 Soy Pablo David, asesor inmobiliario de CENTURY 21 Nova. Gracias "
                 "por escribir 😊 Para pasarte fotos, ubicación, requisitos y coordinar una visita, "
                 "¿me compartís tu número de WhatsApp? Te escribo enseguida por ahí.",
    },
    "consultar_captador": {
        "label": "Consultar al captador", "destino": "captador", "etapa": "esperando_captador",
        "texto": MENSAJE_CAPTADOR.replace("{id_externo}", "{ref}"),
    },
    "recordar_captador": {
        "label": "Recordarle al captador", "destino": "captador", "etapa": None,
        "texto": "Hola {captador}, ¿pudiste ver lo de la Ref. {ref}? Mi cliente sigue muy interesado, "
                 "cualquier dato que tengas me sirve 🙏",
    },
    "enviar_ficha": {
        "label": "Enviar ficha al cliente", "destino": "cliente", "etapa": "ficha_enviada",
        "texto": "¡Hola {nombre}! Soy Pablo David de CENTURY 21 Nova 😊 Te escribo por la propiedad "
                 "que consultaste{ref_txt}. Ya confirmé que está disponible, te paso fotos, ubicación "
                 "y todos los detalles.\n\n" + CTA,
    },
    "proponer_visita": {
        "label": "Proponer visita", "destino": "cliente", "etapa": None,
        "texto": "{nombre}, ¿qué día y horario te queda bien para ir a verla? Yo me encargo de "
                 "coordinar con el propietario 😊",
    },
    "coordinar_visita": {
        "label": "Coordinar visita con captador/dueño", "destino": "captador", "etapa": "visita",
        "texto": "Hola {captador}! Mi cliente {nombre} quiere visitar la Ref. {ref} {visita_txt}. "
                 "¿Se puede coordinar con el propietario? Gracias 🙌",
    },
    "recordar_visita": {
        "label": "Recordarle la visita al cliente", "destino": "cliente", "etapa": None,
        "texto": "¡Hola {nombre}! Te recuerdo la visita {visita_txt} 😊 ¿Seguimos en pie?",
    },
    "post_visita": {
        "label": "¿Qué le pareció la visita?", "destino": "cliente", "etapa": None,
        "texto": "¡Hola {nombre}! ¿Qué te pareció la propiedad? Si te gustó avanzamos con los "
                 "requisitos, y si no, contame qué no te convenció y te busco otras opciones 😊",
    },
    "otras_opciones": {
        "label": "Ofrecer otras opciones", "destino": "cliente", "etapa": None,
        "texto": "{nombre}, esa propiedad ya no está disponible 😔 pero tengo otras parecidas. "
                 "Contame zona, cantidad de dormitorios y presupuesto, y te paso las mejores opciones.",
    },
}


def ahora():
    return datetime.now().replace(microsecond=0).isoformat()


def _parse(fecha):
    try:
        return datetime.fromisoformat(fecha) if fecha else None
    except ValueError:
        return None


# ---------- Propiedad / captador a partir de la Ref. ----------
def _json_base(nombre):
    ruta = os.path.join(ROOT, "base", nombre)
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def buscar_ref(ref):
    """Busca la Ref. en el historial de la herramienta, en base\\captadores.json (C21) y en
    base\\confirmados.json. Devuelve lo que encuentre (puede venir vacío)."""
    ref = (ref or "").strip()
    if not ref:
        return {}
    limpio = re.sub(r"^(RM|IC|CP|C21)-", "", ref, flags=re.I)
    out = {}
    con = get_db()
    fila = con.execute(
        "SELECT * FROM propiedades WHERE id_externo IN (?, ?) ORDER BY actualizado DESC LIMIT 1",
        (ref, limpio),
    ).fetchone()
    con.close()
    if fila:
        partes = [fila["tipo"], fila["zona"]]
        if fila["dormitorios"]:
            partes.append(f"{fila['dormitorios']}d/{fila['banos'] or '-'}b")
        if fila["precio_gs"]:
            partes.append("Gs. " + f"{fila['precio_gs']:,}".replace(",", "."))
        out.update({
            "propiedad": " · ".join(p for p in partes if p),
            "captador_nombre": fila["captador_nombre"],
            "captador_wa": fila["tel_captador"],
            "operacion": fila["operacion"],
            "link": fila["link"],
        })
    c21 = _json_base("captadores.json").get(limpio)
    if c21:
        out.setdefault("propiedad", c21.get("encabezado"))
        if not out.get("captador_nombre"):
            out["captador_nombre"] = c21.get("asesor")
        if not out.get("captador_wa"):
            out["captador_wa"] = c21.get("wa_asesor")
        out.setdefault("operacion", "alquiler" if c21.get("operacion") == "renta" else "venta")
        out.setdefault("link", c21.get("url"))
    conf = _json_base("confirmados.json").get(limpio)
    if conf:
        out["confirmado"] = {k: conf.get(k) for k in ("confirmado", "propiedad", "notas", "fotos_carpeta")}
        out.setdefault("propiedad", conf.get("propiedad"))
        if not out.get("captador_nombre"):
            out["captador_nombre"] = conf.get("captador")
        if not out.get("captador_wa"):
            out["captador_wa"] = conf.get("wa_captador")
    return {k: v for k, v in out.items() if v}


# ---------- Casos ----------
def _evento(con, caso_id, quien, tipo, texto, fecha=None):
    con.execute("INSERT INTO eventos (caso_id, fecha, quien, tipo, texto) VALUES (?,?,?,?,?)",
                (caso_id, fecha or ahora(), quien, tipo, texto))


def crear(datos: dict, origen="manual") -> int:
    nombre = (datos.get("cliente_nombre") or "").strip()
    if not nombre:
        raise ValueError("Falta el nombre del cliente.")
    canal = datos.get("canal") or "messenger"
    if canal not in CANALES:
        raise ValueError("Canal inválido.")
    etapa = datos.get("etapa") or "nuevo"
    if etapa not in CLAVES_ETAPA:
        raise ValueError("Etapa inválida.")
    # Completa propiedad/captador desde la Ref. si no vinieron.
    info = buscar_ref(datos.get("ref"))
    for campo in ("propiedad", "captador_nombre", "captador_wa"):
        if not datos.get(campo) and info.get(campo):
            datos[campo] = info[campo]
    t = ahora()
    con = get_db()
    cur = con.execute(
        """INSERT INTO casos (cliente_nombre, cliente_wa, canal, ref, propiedad, captador_nombre,
           captador_wa, etapa, visita_en, nota, origen, creado, actualizado, etapa_desde)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (nombre, datos.get("cliente_wa") or None, canal, (datos.get("ref") or "").strip() or None,
         datos.get("propiedad"), datos.get("captador_nombre"), datos.get("captador_wa"), etapa,
         datos.get("visita_en") or None, datos.get("nota") or "", origen, t, t, t),
    )
    cid = cur.lastrowid
    _evento(con, cid, "sistema", "etapa", f"Caso creado ({origen}) en «{_etiqueta(etapa)}».")
    if datos.get("mensaje"):
        _evento(con, cid, "cliente", "mensaje", datos["mensaje"])
    con.commit()
    con.close()
    return cid


def _etiqueta(etapa):
    return next((e[1] for e in ETAPAS if e[0] == etapa), etapa)


def obtener(cid, con=None):
    propio = con is None
    con = con or get_db()
    fila = con.execute("SELECT * FROM casos WHERE id=?", (cid,)).fetchone()
    if not fila:
        if propio:
            con.close()
        return None
    caso = dict(fila)
    caso["eventos"] = [dict(e) for e in con.execute(
        "SELECT * FROM eventos WHERE caso_id=? ORDER BY fecha, id", (cid,))]
    if propio:
        con.close()
    mensajes = [e for e in caso["eventos"] if e["tipo"] != "etapa"]
    caso["ultimo"] = mensajes[-1] if mensajes else None
    caso["alerta"] = alerta(caso)
    caso["info_ref"] = buscar_ref(caso.get("ref"))
    return caso


def listar(incluir_cerrados=False, wa=None, q=None) -> list[dict]:
    con = get_db()
    sql = "SELECT * FROM casos WHERE 1=1"
    args = []
    if not incluir_cerrados:
        sql += " AND etapa NOT IN ('cerrado','descartado')"
    if q:
        sql += " AND (cliente_nombre LIKE ? OR ref LIKE ? OR propiedad LIKE ? OR captador_nombre LIKE ?)"
        args += [f"%{q}%"] * 4
    sql += " ORDER BY actualizado DESC"
    filas = [dict(f) for f in con.execute(sql, args)]
    # último evento de cada caso, para mostrar en la tarjeta
    for f in filas:
        ult = con.execute(
            "SELECT quien, texto, fecha FROM eventos WHERE caso_id=? AND tipo!='etapa' "
            "ORDER BY fecha DESC, id DESC LIMIT 1", (f["id"],)).fetchone()
        f["ultimo"] = dict(ult) if ult else None
        f["alerta"] = alerta(f)
    con.close()
    if wa:
        objetivo = normalizar_wa(wa)
        filas = [f for f in filas if objetivo and objetivo in
                 (normalizar_wa(f.get("cliente_wa")), normalizar_wa(f.get("captador_wa")))]
    return filas


def actualizar(cid, cambios: dict, quien="pablo"):
    con = get_db()
    caso = con.execute("SELECT * FROM casos WHERE id=?", (cid,)).fetchone()
    if not caso:
        con.close()
        raise LookupError("Caso no encontrado.")
    t = ahora()
    sets, args = [], []
    for campo, valor in cambios.items():
        if campo in CAMPOS_EDITABLES:
            if campo == "canal" and valor not in CANALES:
                raise ValueError("Canal inválido.")
            sets.append(f"{campo}=?")
            args.append(valor if valor != "" else None)
    etapa = cambios.get("etapa")
    if etapa and etapa != caso["etapa"]:
        if etapa not in CLAVES_ETAPA:
            con.close()
            raise ValueError("Etapa inválida.")
        sets += ["etapa=?", "etapa_desde=?"]
        args += [etapa, t]
        _evento(con, cid, quien if quien in QUIENES else "pablo", "etapa",
                f"«{_etiqueta(caso['etapa'])}» → «{_etiqueta(etapa)}»", t)
    if cambios.get("visita_en") and cambios["visita_en"] != caso["visita_en"]:
        _evento(con, cid, "sistema", "nota", f"Visita: {_fmt_fecha(cambios['visita_en'])}", t)
    sets.append("actualizado=?")
    args.append(t)
    con.execute(f"UPDATE casos SET {', '.join(sets)} WHERE id=?", (*args, cid))
    con.commit()
    con.close()


def agregar_evento(cid, quien, texto, tipo="mensaje", fecha=None):
    if quien not in QUIENES:
        raise ValueError("'quien' tiene que ser cliente, captador, pablo, amy o sistema.")
    if tipo not in {"mensaje", "nota"}:
        raise ValueError("'tipo' tiene que ser mensaje o nota.")
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("El texto está vacío.")
    con = get_db()
    if not con.execute("SELECT 1 FROM casos WHERE id=?", (cid,)).fetchone():
        con.close()
        raise LookupError("Caso no encontrado.")
    _evento(con, cid, quien, tipo, texto, fecha)
    # Un mensaje que llega reinicia el reloj de la alerta; una nota interna no.
    if tipo == "mensaje":
        con.execute("UPDATE casos SET actualizado=? WHERE id=?", (ahora(), cid))
    con.commit()
    con.close()


# ---------- Mensajes listos ----------
_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _fmt_fecha(iso):
    d = _parse(iso)
    if not d:
        return iso or ""
    return f"el {_DIAS[d.weekday()]} {d.day} de {_MESES[d.month - 1]} a las {d:%H:%M}"


def preparar_accion(caso: dict, accion: str) -> dict:
    """Arma el texto (y el link wa.me si hay número) de un mensaje listo. No registra nada."""
    a = ACCIONES.get(accion)
    if not a:
        raise ValueError("Acción desconocida.")
    info = caso.get("info_ref") or buscar_ref(caso.get("ref"))
    verbo = "vende" if info.get("operacion") == "venta" else "alquila"
    nombre = (caso.get("cliente_nombre") or "").split(" (")[0].split()[0] if caso.get("cliente_nombre") else ""
    captador = (caso.get("captador_nombre") or "colega").split()[0]
    ref = caso.get("ref") or "(sin Ref.)"
    texto = a["texto"].format(
        nombre=nombre, captador=captador, ref=ref, verbo=verbo, id_externo=ref,
        ref_txt=f" (Ref. {caso['ref']})" if caso.get("ref") else "",
        visita_txt=_fmt_fecha(caso.get("visita_en")) if caso.get("visita_en") else "(día y hora a confirmar)",
    ).replace("{verbo}", verbo)
    numero = caso.get("cliente_wa") if a["destino"] == "cliente" else caso.get("captador_wa")
    wa = normalizar_wa(numero)
    # A un cliente que solo escribió por Messenger, el mensaje se copia y se pega allá.
    por_messenger = a["destino"] == "cliente" and (accion == "pedir_wa" or not wa)
    return {
        "accion": accion,
        "label": a["label"],
        "destino": a["destino"],
        "texto": texto,
        "wa": None if por_messenger else wa,
        "link": None if por_messenger or not wa else f"https://wa.me/{wa}?text={quote(texto)}",
        "copiar_en": "Messenger" if por_messenger else None,
        "falta_numero": not wa and not por_messenger,
        "etapa_siguiente": a["etapa"],
    }


def registrar_accion(cid, accion, texto=None):
    """Se llama cuando Pablo efectivamente abrió/copió el mensaje: lo anota en la línea de tiempo
    (con el texto tal como lo dejó, si lo editó) y mueve la etapa si corresponde."""
    caso = obtener(cid)
    if not caso:
        raise LookupError("Caso no encontrado.")
    prep = preparar_accion(caso, accion)
    via = "Messenger (copiado)" if prep["copiar_en"] else "WhatsApp"
    enviado = (texto or "").strip() or prep["texto"]
    agregar_evento(cid, "pablo", f"[{prep['label']} · {via}]\n{enviado}")
    sig = prep["etapa_siguiente"]
    # No retroceder: si ya está más adelante (ej. ya tiene visita), no lo mandamos para atrás.
    if sig and CLAVES_ETAPA.index(sig) > CLAVES_ETAPA.index(caso["etapa"]) and caso["etapa"] not in ("cerrado", "descartado"):
        actualizar(cid, {"etapa": sig})
    return obtener(cid)


# ---------- Alertas ----------
def alerta(caso: dict):
    """Devuelve {'nivel': 'atrasado'|'hoy', 'texto': ...} o None."""
    etapa = caso.get("etapa")
    t = datetime.now()
    if etapa in ("cerrado", "descartado"):
        return None
    ult = caso.get("ultimo")
    if ult and ult.get("quien") in ("cliente", "captador"):
        quien = "El cliente" if ult["quien"] == "cliente" else "El captador"
        return {"nivel": "hoy", "texto": f"{quien} respondió y falta contestarle", "accion": None}
    if etapa == "visita":
        v = _parse(caso.get("visita_en"))
        if not v:
            return {"nivel": "hoy", "texto": "Visita sin fecha: cargá día y hora", "accion": None}
        if v < t:
            return {"nivel": "atrasado", "texto": "Ya pasó la visita: ¿cómo le fue?", "accion": "post_visita"}
        if v - t < timedelta(hours=24):
            return {"nivel": "hoy", "texto": f"Visita {_fmt_fecha(caso['visita_en'])}: confirmá con el dueño y el cliente", "accion": "recordar_visita"}
        return None
    regla = next((e for e in ETAPAS if e[0] == etapa), None)
    if not regla or regla[2] is None:
        return None
    desde = _parse(caso.get("actualizado"))
    if not desde:
        return None
    horas = (t - desde).total_seconds() / 3600
    if horas < regla[2]:
        return None
    sugerida = {"nuevo": None, "pedir_wa": "pedir_wa", "consultar_captador": "consultar_captador",
                "esperando_captador": "recordar_captador", "ficha_enviada": "proponer_visita"}[etapa]
    hace = f"{int(horas)} h" if horas < 48 else f"{int(horas // 24)} días"
    return {"nivel": "atrasado", "texto": f"{regla[3]} (sin movimiento hace {hace})", "accion": sugerida}


# ---------- Importar base\leads.csv ----------
# Filas que no son clientes: captadores, colegas, amigos, spam comercial.
_NO_LEAD_NOMBRE = re.compile(r"no lead|comercial|\(captador|captadora \d|asesora C21|asesor inmobiliario", re.I)
_NO_LEAD_TEXTO = re.compile(r"NO ES LEAD")


def _leer_csv_mezclado(ruta):
    """leads.csv tiene filas en UTF-8 y otras en latin-1 (lo escribieron distintas herramientas)."""
    with open(ruta, "rb") as f:
        crudo = f.read()
    lineas = []
    for linea in crudo.split(b"\n"):
        try:
            lineas.append(linea.decode("utf-8"))
        except UnicodeDecodeError:
            lineas.append(linea.decode("latin-1"))
    return "\n".join(lineas).lstrip("﻿")


def _etapa_por_texto(wa, captador, texto):
    t = texto.lower()
    if any(p in t for p in ("ya no disponible", "reservado", "alquilado", "declina", "ya tiene agente")):
        return "descartado"
    if not wa:
        return "pedir_wa"
    if "visita" in t and ("coordin" in t or "agend" in t):
        return "visita"
    if "ficha" in t or "resuelto" in t or "reenviad" in t:
        return "ficha_enviada"
    if captador:
        return "esperando_captador"
    return "nuevo"


def importar_leads_csv():
    ruta = os.path.join(ROOT, "base", "leads.csv")
    if not os.path.exists(ruta):
        raise LookupError("No existe base\\leads.csv")
    lector = csv.DictReader(io.StringIO(_leer_csv_mezclado(ruta)))
    con = get_db()
    ya = {(r["cliente_nombre"], r["ref"] or "") for r in
          con.execute("SELECT cliente_nombre, ref FROM casos WHERE origen='leads.csv'")}
    con.close()
    vistos = {}
    salteados = []
    for fila in lector:
        nombre = (fila.get("interesado") or "").strip()
        texto = (fila.get("propiedad") or "").strip()
        if not nombre or None in fila:  # fila con columnas corridas: no adivinamos
            salteados.append(nombre or "(sin nombre)")
            continue
        if _NO_LEAD_NOMBRE.search(nombre) or _NO_LEAD_TEXTO.search(texto):
            salteados.append(nombre)
            continue
        wa_txt = fila.get("whatsapp") or ""
        m = re.match(r"\s*(\+?\d[\d \-]{5,}\d)", wa_txt)
        wa = normalizar_wa(m.group(1)) if m else None
        ref = (fila.get("id_propiedad") or "").strip()
        ref = ref if re.match(r"^[A-Za-z]{0,3}-?[0-9][0-9-]*$", ref) else ""
        captador = (fila.get("captador") or "").strip()
        captador = "" if captador.startswith("(") else captador
        nombre_limpio = re.sub(r"\s*\(.*$", "", nombre).strip() or nombre
        clave = (wa or nombre_limpio.lower(), ref)
        vistos[clave] = {  # una fila posterior del mismo cliente+propiedad pisa a la anterior
            "cliente_nombre": nombre_limpio,
            "cliente_wa": wa,
            "canal": "messenger" if "messenger" in (nombre + texto).lower() else "whatsapp",
            "ref": ref,
            "propiedad": texto.split(" -- ")[0][:120],
            "captador_nombre": captador or None,
            "captador_wa": fila.get("wa_captador") or None,
            "etapa": _etapa_por_texto(wa, captador, texto),
            "nota": texto,
        }
    creados = 0
    for datos in vistos.values():
        if (datos["cliente_nombre"], datos["ref"] or "") in ya:
            continue
        crear(datos, origen="leads.csv")
        creados += 1
    return {"creados": creados, "salteados": salteados}


# ---------- Bandeja (vista tipo chat de todas las conversaciones, 15/11/2026) ----------
_REVISION = re.compile(r"PENDIENTE REVISI[OÓ]N HUMANA", re.I)


def bandeja(incluir_cerrados=False) -> list[dict]:
    """Una fila por caso, ordenada por el último movimiento de la conversación.
    pendiente: 'cliente'/'captador' si el último mensaje es de ellos y no se les contestó.
    revision: hay una nota 'PENDIENTE REVISION HUMANA' posterior a nuestro último mensaje."""
    con = get_db()
    sql = "SELECT * FROM casos"
    if not incluir_cerrados:
        sql += " WHERE etapa NOT IN ('cerrado','descartado')"
    casos = {f["id"]: dict(f) for f in con.execute(sql)}
    evs = {}
    for e in con.execute("SELECT caso_id, fecha, quien, tipo, texto FROM eventos ORDER BY fecha, id"):
        if e["caso_id"] in casos:
            evs.setdefault(e["caso_id"], []).append(dict(e))
    con.close()
    filas = []
    for cid, c in casos.items():
        lista = evs.get(cid, [])
        msgs = [e for e in lista if e["tipo"] == "mensaje"]
        ult = msgs[-1] if msgs else None
        nuestro = max((e["fecha"] for e in msgs if e["quien"] in ("pablo", "amy")), default="")
        pendiente = ult["quien"] if ult and ult["quien"] in ("cliente", "captador") else None
        no_leidos = sum(1 for e in msgs if e["quien"] in ("cliente", "captador") and e["fecha"] > nuestro)
        revision = any(e["tipo"] == "nota" and _REVISION.search(e["texto"]) and e["fecha"] >= nuestro for e in lista)
        movs = [e for e in lista if e["tipo"] != "etapa"]
        filas.append({
            "id": cid, "cliente_nombre": c["cliente_nombre"], "cliente_wa": c.get("cliente_wa"),
            "captador_nombre": c.get("captador_nombre"), "captador_wa": c.get("captador_wa"),
            "canal": c["canal"], "etapa": c["etapa"], "etapa_label": _etiqueta(c["etapa"]),
            "ref": c.get("ref"), "propiedad": c.get("propiedad"),
            "ultimo": ult, "ultima_fecha": (movs[-1]["fecha"] if movs else c["actualizado"]),
            "pendiente": pendiente, "no_leidos": no_leidos, "revision": revision,
            "con_captador": any(e["quien"] == "captador" for e in lista) or bool(c.get("captador_wa")),
        })
    filas.sort(key=lambda f: f["ultima_fecha"] or "", reverse=True)
    return filas
