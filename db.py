import sqlite3
import os
from config import DB_PATH, SCHEMA_PATH

DEFAULTS = {
    "wa": "+595 971 853291",
    "firma": "Pablo David Moya – Asesor Inmobiliario, CENTURY 21 Nova",
    "cambio": "5880",
    "min_fotos": "4",
    "max_fotos": "0",  # 0 = todas
    "tope_digitos_gs": "999999999",
    "rango_min_mult": "1.05",
    "rango_max_mult": "3.0",
    "google_maps_key": "",
    # Fase 0 (15/11/2026): consulta de disponibilidad a captadores ANTES de publicar.
    "tope_captadores_dia": "15",
    "ultima_reverificacion": "",  # la escribe comun.reverificar (corre sola cada 24 h)  # cuidar el WhatsApp personal: no escribir a demasiados números nuevos por día
    "msg_consulta_captador": (
        "Hola {nombre}, ¿qué tal? Soy Pablo David, asesor de CENTURY 21 Nova. Quiero promocionar "
        "estas propiedades tuyas en mis canales y antes de publicarlas quería confirmar con vos "
        "si siguen disponibles:\n{lista}\n¿Me confirmás cuáles siguen? ¡Muchas gracias!"
    ),
    "msg_captacion": (
        "Hola, ¿qué tal {nombre}? Soy Pablo David, asesor de CENTURY 21 Nova. Trabajo la zona de "
        "{zona} y me gustaría que podamos compartir cartera y trabajar en conjunto. "
        "¿Te puedo contar brevemente cómo trabajamos?"
    ),
}


def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = get_db()
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        con.executescript(f.read())
    for clave, valor in DEFAULTS.items():
        con.execute(
            "INSERT INTO config (clave, valor) VALUES (?, ?) "
            "ON CONFLICT(clave) DO NOTHING",
            (clave, valor),
        )
    con.commit()
    con.close()


def migrar():
    """ALTER TABLE idempotente para bases ya creadas antes de que existiera una columna
    (ej. captador_nombre/tel_captador, agregadas el 26/10 -- ver CONTEXTO.md)."""
    con = get_db()
    cols = {r["name"] for r in con.execute("PRAGMA table_info(propiedades)")}
    nuevas = {"captador_nombre": "TEXT", "tel_captador": "TEXT",
              # Fase 0 (15/11/2026): consulta previa al captador
              "consulta_fecha": "TEXT", "confirmada_fecha": "TEXT", "respuesta_captador": "TEXT"}
    for col, tipo in nuevas.items():
        if col not in cols:
            con.execute(f"ALTER TABLE propiedades ADD COLUMN {col} {tipo}")
    # Casos: qué busca el cliente (Fase 0, 15/11/2026).
    cols_casos = {r["name"] for r in con.execute("PRAGMA table_info(casos)")}
    if cols_casos:
        for col, tipo in {"busca_operacion": "TEXT", "busca_tipo": "TEXT", "busca_zonas": "TEXT",
                          "busca_precio_min": "INTEGER", "busca_precio_max": "INTEGER",
                          "busca_dorm_min": "INTEGER", "busca_uso": "TEXT",
                          "opciones_ofrecidas": "TEXT"}.items():
            if col not in cols_casos:
                con.execute(f"ALTER TABLE casos ADD COLUMN {col} {tipo}")
    # Tablas nuevas (ej. contactos de captación, 12/11/2026) y claves de config nuevas: el
    # schema usa CREATE TABLE IF NOT EXISTS, así que re-ejecutarlo es seguro.
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        con.executescript(f.read())
    for clave, valor in DEFAULTS.items():
        con.execute("INSERT INTO config (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO NOTHING", (clave, valor))
    con.commit()
    con.close()


def get_config():
    con = get_db()
    rows = con.execute("SELECT clave, valor FROM config").fetchall()
    con.close()
    return {r["clave"]: r["valor"] for r in rows}


def set_config(cambios: dict):
    con = get_db()
    for clave, valor in cambios.items():
        if clave not in DEFAULTS:
            continue
        con.execute(
            "INSERT INTO config (clave, valor) VALUES (?, ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
            (clave, str(valor)),
        )
    con.commit()
    con.close()
    return get_config()
