import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE_DIR)  # century21nova/

FOTOS_DIR = os.path.join(ROOT, "fotos")
PUBLICACIONES_DIR = os.path.join(ROOT, "publicaciones")
LISTADOS_DIR = os.path.join(ROOT, "listados")
DB_PATH = os.path.join(BASE_DIR, "data", "herramienta.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
