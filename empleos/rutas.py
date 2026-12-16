"""Rutas /api/empleos/* (27/11/2026). Se registra como Blueprint desde app.py."""
import re
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from db import get_db
from empleos import fuentes, navegador, portales

bp = Blueprint("empleos", __name__)

_AUTO = list(fuentes.REMOTAS) + list(fuentes.FREELANCE) + ["computrabajo"] + list(portales.PORTALES)  # el resto llega por /api/empleos/importar
ESTADOS = ["nuevo", "interesa", "postulado", "entrevista", "oferta", "descartado"]

# Ubicaciones que aceptan gente de Paraguay / LatAm (heuristica sobre el texto de ubicacion).
_ABIERTO = re.compile(
    r"worldwide|anywhere|global|world|latam|latin|south america|americas|argentina|paraguay|"
    r"brazil|brasil|chile|uruguay|colombia|mexico|\bemea\b.*\bamericas\b|any ?where|remote$", re.I)


def _sin_acentos(s):
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


_RE_HIB = re.compile(r"hibrid|hybrid")
_RE_PRES = re.compile(r"presencial|on-?site|in[- ]office")
_RE_REM = re.compile(r"remot|home ?office|teletrabaj|work from home|wfh|anywhere|worldwide")
_RE_PART = re.compile(r"part[- ]?time|medio tiempo|media jornada|jornada parcial|tiempo parcial|jornada reducida")
_ES = set("de la el y en con para los las del un una se por que al es su sus nuestro nuestra buscamos empresa trabajo experiencia requisitos conocimientos oferta puesto".split())
_EN = set("the and of to in for with we you our is are will your team experience work job role skills about join looking".split())
_FUENTES_ES = {"computrabajo", "bumeran", "zonajobs"}


def _modalidad(e):
    """remoto (total) | hibrido | presencial, a partir de lo que declara el aviso."""
    corto = _sin_acentos(" ".join([e.get("titulo") or "", e.get("ubicacion") or "", e.get("tipo") or ""]))
    if _RE_HIB.search(corto):
        return "hibrido"
    if _RE_PRES.search(corto):
        return "presencial"
    if e.get("remoto") or _RE_REM.search(corto):
        return "remoto"
    desc = _sin_acentos((e.get("descripcion") or "")[:1500])
    if _RE_REM.search(desc) and not _RE_HIB.search(desc) and not _RE_PRES.search(desc):
        return "remoto"
    return "presencial"


def _jornada(e):
    t = _sin_acentos(" ".join([e.get("titulo") or "", e.get("tipo") or "", (e.get("descripcion") or "")[:1500]]))
    return "part" if _RE_PART.search(t) else "full"


def _idioma(e):
    t = _sin_acentos(" ".join([e.get("titulo") or "", (e.get("descripcion") or "")[:800]]))
    pal = re.findall(r"[a-z]+", t)
    es, en = sum(p in _ES for p in pal), sum(p in _EN for p in pal)
    if es != en:
        return "es" if es > en else "en"
    return "es" if e.get("fuente") in _FUENTES_ES else "en"


def _terminos(txt):
    return [t.strip() for t in re.split(r"[;,\n]", _sin_acentos(txt)) if t.strip()]


def _coincide(emp, incluir, excluir):
    pajar = _sin_acentos(" ".join([emp["titulo"] or "", emp["categoria"] or "", emp["empresa"] or "",
                                   (emp["descripcion"] or "")[:2500]]))
    if any(x in pajar for x in excluir):
        return False
    if not incluir:
        return True
    # Un termino acierta si todas sus palabras aparecen (OR entre terminos).
    return any(all(p in pajar for p in t.split()) for t in incluir)


def _abierto_latam(ubic):
    u = (ubic or "").strip()
    return not u or bool(_ABIERTO.search(u))


class Progreso:
    """Estado de un barrido en curso, que la pantalla consulta cada tanto."""

    def __init__(self):
        self.lock = threading.Lock()
        self.fuentes = {}      # nombre -> {estado: pendiente|leyendo|ok|error, n, error}
        self.etapa = "Preparando…"
        self.hecho = False
        self.resultado = None
        self.error = None
        self.t0 = time.time()

    def registrar(self, nombres):
        with self.lock:
            for n in nombres:
                self.fuentes.setdefault(n, {"estado": "pendiente", "n": 0, "error": ""})
            self.etapa = "Leyendo portales…"

    def estado(self, nombre, estado, n=0, error=""):
        with self.lock:
            self.fuentes[nombre] = {"estado": estado, "n": n, "error": error}

    def paso(self, texto):
        with self.lock:
            self.etapa = texto

    def a_dict(self):
        with self.lock:
            return {"fuentes": [dict(nombre=k, **v) for k, v in self.fuentes.items()], "etapa": self.etapa,
                    "hecho": self.hecho, "error": self.error, "segundos": int(time.time() - self.t0),
                    "resultado": self.resultado if self.hecho else None}


_JOBS = {}


def _recorrer(prog, nombre, fn, *args):
    prog.estado(nombre, "leyendo")
    try:
        lista = fn(*args)
        prog.estado(nombre, "ok", len(lista))
        return nombre, lista, None
    except Exception as e:  # una fuente caida no tumba el barrido
        err = f"{type(e).__name__}: {e}"[:200]
        prog.estado(nombre, "error", 0, err)
        return nombre, [], err


@bp.route("/api/empleos/buscar", methods=["POST"])
def buscar():
    d = request.get_json(force=True) or {}
    if not d.get("asincrono"):
        return jsonify(_ejecutar(d, Progreso()))
    for k in [k for k, j in _JOBS.items() if j.hecho and time.time() - j.t0 > 600]:
        _JOBS.pop(k, None)  # limpiar barridos viejos
    jid = uuid.uuid4().hex[:12]
    prog = _JOBS[jid] = Progreso()

    def correr():
        try:
            prog.resultado = _ejecutar(d, prog)
        except Exception as e:
            prog.error = f"{type(e).__name__}: {e}"[:300]
        finally:
            prog.hecho = True
    threading.Thread(target=correr, daemon=True).start()
    return jsonify({"job": jid})


@bp.route("/api/empleos/progreso/<jid>", methods=["GET"])
def progreso(jid):
    prog = _JOBS.get(jid)
    if not prog:
        return jsonify({"error": "barrido inexistente (se reinició el servidor?)"}), 404
    return jsonify(prog.a_dict())


def _ejecutar(d, prog):
    modo = d.get("modo", "remoto")  # remoto | vaca_muerta
    consulta = (d.get("consulta") or "").strip()
    incluir = _terminos(consulta)
    excluir = _terminos(d.get("excluir"))
    dias = int(d.get("dias") or 0)
    solo_latam = bool(d.get("solo_latam"))
    solo_salario = bool(d.get("solo_salario"))
    ver_descartados = bool(d.get("ver_descartados"))
    elegidas = d.get("fuentes") or []
    f_modalidad = d.get("modalidad") or ""   # remoto | hibrido | presencial | "" (cualquiera)
    f_jornada = d.get("jornada") or ""       # part | full | ""
    f_idioma = d.get("idioma") or ""         # es | en | ""

    tareas = []
    if modo == "vaca_muerta":
        busquedas = incluir or ["vaca muerta"]
        if not elegidas or "computrabajo" in elegidas:
            for b in busquedas[:6]:
                tareas.append((f"computrabajo ({b})", fuentes.computrabajo_ar, b, "neuquen", 3))
    elif modo == "freelance":
        busquedas = incluir or [""]
        for clave, (nombre, fn) in fuentes.FREELANCE.items():
            if not elegidas or clave in elegidas:
                for b in busquedas[:6]:
                    tareas.append((f"{nombre} ({b})" if b else nombre, fn, b))
    else:
        for clave, (nombre, fn) in fuentes.REMOTAS.items():
            if not elegidas or clave in elegidas:
                tareas.append((nombre, fn))

    resultados, errores, conteo = [], [], {}
    prog.registrar([t[0] for t in tareas] + [portales.NOMBRES[c] for c in elegidas if c in portales.PORTALES])
    with ThreadPoolExecutor(max_workers=8) as ex:
        for nombre, lista, err in ex.map(lambda t: _recorrer(prog, *t), tareas):
            conteo[nombre] = len(lista)
            if err:
                errores.append({"fuente": nombre, "error": err})
            resultados.extend(lista)

    # Portales con navegador propio (LinkedIn, Indeed, Bumeran, ZonaJobs, Glassdoor), uno tras otro.
    sel = [c for c in elegidas if c in portales.PORTALES] if modo != "freelance" else []
    if sel:
        terminos = [t.strip() for t in re.split(r"[;,]", consulta) if t.strip()][:3] or [""]

        def hacer(c, fn):
            def correr(page):
                nom = portales.NOMBRES[c]
                prog.estado(nom, "leyendo")
                acum = []
                for t in terminos:
                    acum.extend(fn(page, t, modo, dias))
                    navegador.pausa()
                prog.estado(nom, "ok", len(acum))
                return acum
            return correr
        try:
            datos, errs = navegador.barrer([(c, hacer(c, portales.PORTALES[c])) for c in sel])
            for c, lista in datos.items():
                conteo[portales.NOMBRES[c]] = len(lista)
                resultados.extend(lista)
            for c, msg in errs.items():
                errores.append({"fuente": portales.NOMBRES[c], "error": msg})
                prog.estado(portales.NOMBRES[c], "error", 0, str(msg)[:200])
        except Exception as e:
            msg = str(e) if isinstance(e, navegador.Ocupado) else f"{type(e).__name__}: {e}"[:240]
            errores.append({"fuente": "Navegador", "error": msg})
            for c in sel:
                prog.estado(portales.NOMBRES[c], "error", 0, msg[:200])

    prog.paso("Filtrando y guardando…")
    # Lo importado a mano desde portales con sesion (LinkedIn, Indeed, ...) tambien entra en la busqueda.
    con0 = get_db()
    for r in ([] if modo == "freelance" else con0.execute(
            "SELECT * FROM empleos WHERE fuente NOT IN (%s)" % ",".join("?" * len(_AUTO)), _AUTO)):
        e = dict(r)
        if modo == "vaca_muerta" and "neuqu" not in _sin_acentos(e["ubicacion"]) and "vaca muerta" not in _sin_acentos(e["titulo"]):
            continue
        if modo == "remoto" and not e["remoto"]:
            continue
        resultados.append(e)
    con0.close()

    corte = None
    if dias:
        corte = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()

    candidatos = []
    for e in resultados:
        # En vaca_muerta la busqueda ya la hizo el portal; localmente solo se aplica "excluir".
        if not _coincide(e, [] if modo in ("vaca_muerta", "freelance") else incluir, excluir):
            continue
        if modo == "remoto" and solo_latam and not _abierto_latam(e["ubicacion"]):
            continue
        if solo_salario and not e["salario"]:
            continue
        if f_modalidad and _modalidad(e) != f_modalidad:
            continue
        if f_jornada and _jornada(e) != f_jornada:
            continue
        if f_idioma and _idioma(e) != f_idioma:
            continue
        if corte and e["fecha_pub"] and _norm_fecha(e["fecha_pub"]) < corte:
            continue
        candidatos.append(e)

    # Guardar (sin pisar el estado de los ya conocidos) y devolver con su estado.
    ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con = get_db()
    salida, vistos = [], set()
    for e in candidatos:
        clave = (e["fuente"], str(e["id_externo"]))
        if clave in vistos or not e["id_externo"]:
            continue
        vistos.add(clave)
        con.execute(
            """INSERT INTO empleos (fuente, id_externo, titulo, empresa, ubicacion, remoto, categoria, tipo, salario,
                                    url, descripcion, fecha_pub, primer_visto, actualizado)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(fuente, id_externo) DO UPDATE SET titulo=excluded.titulo, salario=excluded.salario,
                 ubicacion=excluded.ubicacion, descripcion=excluded.descripcion, actualizado=excluded.actualizado""",
            (e["fuente"], str(e["id_externo"]), e["titulo"], e["empresa"], e["ubicacion"], e["remoto"],
             e["categoria"], e["tipo"], e["salario"], e["url"], e["descripcion"], _norm_fecha(e["fecha_pub"]) or None,
             ahora, ahora))
        fila = con.execute("SELECT * FROM empleos WHERE fuente=? AND id_externo=?", clave).fetchone()
        if fila["estado"] == "descartado" and not ver_descartados:
            continue
        salida.append(_fila(fila))
    con.commit()
    con.close()
    salida.sort(key=lambda x: x["fecha_pub"] or "", reverse=True)
    total = len(salida)
    prog.paso("Listo")
    return ({
        "empleos": salida[:400], "total": total, "recortado": total > 400,
        "errores": errores, "por_fuente": conteo,
        "links": [{"nombre": n, "url": u} for n, u in fuentes.links_busqueda(consulta, modo == "vaca_muerta", modo == "freelance")],
    })


def _norm_fecha(f):
    """ISO comparable en UTC (las fuentes mezclan 'Z', offsets y fechas sin zona)."""
    if not f:
        return ""
    try:
        dt = datetime.fromisoformat(str(f).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        return ""


def _fila(r, con_desc=False):
    d = {k: r[k] for k in ("id", "fuente", "titulo", "empresa", "ubicacion", "remoto", "categoria", "tipo",
                           "salario", "url", "fecha_pub", "estado", "nota", "primer_visto")}
    fila = dict(r)  # sqlite3.Row no tiene .get
    d["modalidad"], d["jornada"], d["idioma"] = _modalidad(fila), _jornada(fila), _idioma(fila)
    d["descripcion"] = r["descripcion"] if con_desc else (r["descripcion"] or "")[:600]
    return d


@bp.route("/api/empleos", methods=["GET"])
def listar():
    estado = request.args.get("estado", "")
    con = get_db()
    if estado:
        filas = con.execute("SELECT * FROM empleos WHERE estado=? ORDER BY actualizado DESC", (estado,)).fetchall()
    else:
        filas = con.execute("SELECT * FROM empleos WHERE estado!='nuevo' ORDER BY actualizado DESC").fetchall()
    con.close()
    return jsonify({"empleos": [_fila(r) for r in filas]})


@bp.route("/api/empleos/<int:eid>", methods=["GET"])
def detalle(eid):
    con = get_db()
    r = con.execute("SELECT * FROM empleos WHERE id=?", (eid,)).fetchone()
    con.close()
    if not r:
        return jsonify({"error": "no existe"}), 404
    return jsonify(_fila(r, con_desc=True))


@bp.route("/api/empleos/<int:eid>", methods=["POST"])
def actualizar(eid):
    d = request.get_json(force=True) or {}
    sets, vals = [], []
    if "estado" in d:
        if d["estado"] not in ESTADOS:
            return jsonify({"error": "estado invalido"}), 400
        sets.append("estado=?")
        vals.append(d["estado"])
    if "nota" in d:
        sets.append("nota=?")
        vals.append(str(d["nota"])[:2000])
    if not sets:
        return jsonify({"error": "nada que actualizar"}), 400
    sets.append("actualizado=?")
    vals.append(datetime.now(timezone.utc).isoformat(timespec="seconds"))
    con = get_db()
    con.execute(f"UPDATE empleos SET {', '.join(sets)} WHERE id=?", vals + [eid])
    con.commit()
    r = con.execute("SELECT * FROM empleos WHERE id=?", (eid,)).fetchone()
    con.close()
    return jsonify(_fila(r)) if r else (jsonify({"error": "no existe"}), 404)


@bp.route("/api/empleos/fuentes", methods=["GET"])
def lista_fuentes():
    out = [{"clave": k, "nombre": v[0], "grupo": "remoto", "sesion": False} for k, v in fuentes.REMOTAS.items()]
    out += [{"clave": k, "nombre": v[0], "grupo": "freelance", "sesion": False} for k, v in fuentes.FREELANCE.items()]
    out.append({"clave": "computrabajo", "nombre": "Computrabajo AR", "grupo": "local", "sesion": False})
    for k, n in portales.NOMBRES.items():
        out.append({"clave": k, "nombre": n, "grupo": "sesion", "sesion": True})
    return jsonify(out)


@bp.route("/api/empleos/sesion/<portal>", methods=["POST"])
def abrir_sesion(portal):
    try:
        navegador.abrir_login(portal)
    except navegador.Ocupado as e:
        return jsonify({"error": str(e)}), 409
    except ValueError:
        return jsonify({"error": "portal desconocido"}), 404
    return jsonify({"ok": True})
