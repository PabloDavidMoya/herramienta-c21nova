r"""Migración única: carga en la base SQLite nueva todas las propiedades que ya tienen carpeta
bajo fotos\ (generadas por los scripts viejos herramientas\lote*.py), marcadas como 'publicada',
para que el barrido nuevo no las vuelva a sugerir. Correr una sola vez."""
import os
import re
from datetime import datetime, timezone

from config import FOTOS_DIR
from db import get_db, init_db

AHORA = datetime.now(timezone.utc).isoformat()


def main():
    init_db()
    con = get_db()
    insertadas = 0
    saltadas = 0
    for lote in sorted(os.listdir(FOTOS_DIR)):
        ruta_lote = os.path.join(FOTOS_DIR, lote)
        if not os.path.isdir(ruta_lote):
            continue
        # Caso 1: fotos\<ID>\ directo (sin agrupar por lote), ej. fotos\42968\
        if lote.isdigit() and any(f.lower().endswith((".jpg", ".jpeg")) for f in os.listdir(ruta_lote)):
            _insertar(con, "century21", lote, "legacy")
            insertadas += 1
            continue
        if not os.path.isdir(ruta_lote):
            continue
        for sub in sorted(os.listdir(ruta_lote)):
            ruta_sub = os.path.join(ruta_lote, sub)
            if not os.path.isdir(ruta_sub):
                continue
            if sub.isdigit():
                _insertar(con, "century21", sub, lote)
                insertadas += 1
            elif re.match(r"^\d+-\d+$", sub):
                _insertar(con, "remax", sub, lote)
                insertadas += 1
            else:
                saltadas += 1  # carpetas descriptivas sin ID numérico (ej. lote11, arturo_skytower)
    con.commit()
    con.close()
    print(f"insertadas: {insertadas} | saltadas (sin ID numérico): {saltadas}")


def _insertar(con, fuente, id_externo, lote):
    con.execute(
        """INSERT INTO propiedades (fuente, id_externo, operacion, estado, lote, primer_visto, actualizado)
           VALUES (?, ?, 'desconocida', 'publicada', ?, ?, ?)
           ON CONFLICT(fuente, id_externo) DO NOTHING""",
        (fuente, id_externo, lote, AHORA, AHORA),
    )


if __name__ == "__main__":
    main()
