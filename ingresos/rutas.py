"""Seccion Ingresos con IA (27/11/2026): los 6 prompts del video "6 prompts de IA para descubrir tus
habilidades ocultas" como un recorrido guiado. El perfil y las respuestas se guardan en ingresos_kv."""
from flask import Blueprint, jsonify, request

from db import get_db

bp = Blueprint("ingresos", __name__)

CAMPOS = ["trayectoria", "salario", "meta", "horas", "plazo"]
MAX = 20000

# Textos reconstruidos de la transcripcion del video (que salio con errores de dictado).
PASOS = [
    dict(n=1, titulo="Descubrir tus habilidades ocultas",
         para="Que la IA encuentre lo que sabés hacer y subestimás.",
         prompt="Basándote en mi trayectoria profesional, que te comparto a continuación, identifica las cinco habilidades más "
                "valiosas que tengo y que suelen ser subestimadas. Explica por qué son valiosas, quién estaría dispuesto a pagar "
                "por ellas y cómo la IA me puede ayudar a monetizar estas capacidades."),
    dict(n=2, titulo="Aumentar tus ingresos",
         para="Diez formas realistas de ganar dinero extra cada mes.",
         prompt="Basándote en mi experiencia, dame diez formas realistas de generar ingresos adicionales cada mes. Escribe cuánto "
                "se puede ganar (ajusta la cifra a mi meta mensual). Incluye el costo de inicio, el tiempo requerido, el nivel de "
                "dificultad y el potencial de ganancias de cada una."),
    dict(n=3, titulo="Crear productos y servicios a tu medida",
         para="Qué podés vender con lo que ya sabés.",
         prompt="Actúa como consultor estratégico empresarial. Basándote en mi trayectoria profesional, identifica qué servicios de "
                "consultoría, productos digitales u oportunidades de trabajo independiente puedo crear con las habilidades que ya poseo."),
    dict(n=4, titulo="Encontrar tu mayor palanca",
         para="Dónde enfocarte primero para ganar más rápido.",
         prompt="Quiero aumentar mis ingresos lo más rápido posible usando mis capacidades actuales. Dime en qué debo enfocarme "
                "primero y por qué."),
    dict(n=5, titulo="Explorar puestos mejor pagados",
         para="Trabajos y sectores donde tu perfil vale más.",
         prompt="Con base en mi experiencia, identifica puestos, sectores y oportunidades con salarios mucho mayores que mi trabajo "
                "actual. Explica por qué estoy cualificado para ocuparlos."),
    dict(n=6, titulo="Diseñar un plan de acción",
         para="Un plan concreto con tu tiempo y tu realidad.",
         prompt="Mi objetivo es generar mayor seguridad laboral e ingresos extra en el plazo indicado en mi perfil. Con base en mi "
                "trayectoria, disponibilidad, salario y experiencia, elabora un plan de acción preliminar, mes a mes y con tareas "
                "concretas para cada semana."),
]


@bp.route("/api/ingresos", methods=["GET"])
def leer():
    con = get_db()
    kv = {r["clave"]: r["valor"] for r in con.execute("SELECT clave, valor FROM ingresos_kv")}
    con.close()
    return jsonify({
        "perfil": {c: kv.get("perfil_" + c, "") for c in CAMPOS},
        "pasos": [dict(p, respuesta=kv.get(f"paso{p['n']}_resp", ""), hecho=kv.get(f"paso{p['n']}_hecho") == "1") for p in PASOS],
    })


def _guardar(con, clave, valor):
    con.execute("INSERT INTO ingresos_kv (clave, valor) VALUES (?, ?) "
                "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor", (clave, str(valor)[:MAX]))


@bp.route("/api/ingresos/perfil", methods=["POST"])
def guardar_perfil():
    d = request.get_json(force=True) or {}
    con = get_db()
    for c in CAMPOS:
        if c in d:
            _guardar(con, "perfil_" + c, d[c])
    con.commit()
    con.close()
    return jsonify({"ok": True})


@bp.route("/api/ingresos/paso/<int:n>", methods=["POST"])
def guardar_paso(n):
    if not 1 <= n <= len(PASOS):
        return jsonify({"error": "paso inexistente"}), 404
    d = request.get_json(force=True) or {}
    con = get_db()
    if "respuesta" in d:
        _guardar(con, f"paso{n}_resp", d["respuesta"])
    if "hecho" in d:
        _guardar(con, f"paso{n}_hecho", "1" if d["hecho"] else "0")
    con.commit()
    con.close()
    return jsonify({"ok": True})
