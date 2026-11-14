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
    "msg_captacion": (
        "Hola, ¿qué tal {nombre}? Soy Pablo David, asesor de CENTURY 21 Nova. Trabajo la zona de "
        "{zona} y me gustaría que podamos compartir cartera y trabajar en conjunto. "
        "¿Te puedo contar brevemente cómo trabajamos?"
    ),
}


def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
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
    nuevas = {"captador_nombre": "TEXT", "tel_captador": "TEXT"}
    for col, tipo in nuevas.items():
        if col not in cols:
            con.execute(f"ALTER TABLE propiedades ADD COLUMN {col} {tipo}")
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
