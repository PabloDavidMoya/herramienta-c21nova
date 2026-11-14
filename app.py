import io
import json
import os
import re
import zipfile

from flask import Flask, Response, jsonify, render_template, request, send_file

from config import FOTOS_DIR, PUBLICACIONES_DIR
import db
from comun import historial, texto, zonas, dedupe, telefono, enlaces, tipos, captacion, maps
from comun.precios import convertir_a_gs
from comun.fotos import descargar_fotos
from scrapers import century21, remax, infocasas, clasipar

app = Flask(__name__)

SCRAPERS = {
    "century21": century21,
    "remax": remax,
    "infocasas": infocasas,
    "clasipar": clasipar,
}


_migrado = False

# El lote termina siendo nombre de carpeta y de ZIP: nada de "..", barras ni espacios raros.
_LOTE_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,60}$")


def _entero(valor):
    return int(valor) if valor not in (None, "") else None


def _en_rango(valor, minimo, maximo):
    """Sin rango pedido pasa todo; con rango, las que no informan el dato (terrenos, locales,
    o el -1 de "no aplica" de Infocasas) quedan afuera."""
    if minimo is None and maximo is None:
        return True
    if valor in (None, ""):
        return False
    valor = int(float(valor))
    return valor >= 0 and (minimo is None or valor >= minimo) and (maximo is None or valor <= maximo)


@app.before_request
def _asegurar_db():
    global _migrado
    if not os.path.exists(db.DB_PATH):
        db.init_db()
    if not _migrado:
        db.migrar()
        _migrado = True


@app.route("/")
def index():
    return render_template(
        "index.html",
        grupos_zona=zonas.grupos_con_zonas(),
        tipos_disponibles=tipos.TIPOS_DISPONIBLES,
        zonas_historial=historial.zonas_usadas(),
        rubros_captacion=captacion.RUBROS_SUGERIDOS,
    )


@app.route("/api/config", methods=["GET"])
def api_config_get():
    return jsonify(db.get_config())


@app.route("/api/config", methods=["POST"])
def api_config_set():
    cambios = request.get_json(force=True) or {}
    return jsonify(db.set_config(cambios))


@app.route("/api/barrido", methods=["POST"])
def api_barrido():
    body = request.get_json(force=True) or {}
    fuentes = [f for f in (body.get("fuentes") or []) if f in SCRAPERS]
    operacion = body.get("operacion", "alquiler")
    zonas_sel = body.get("zonas") or [z["clave"] for z in zonas.ZONAS]
    tipos_sel = [t for t in (body.get("tipos") or []) if t in tipos.TIPOS_DISPONIBLES]
    cantidad = int(body.get("cantidad") or 20)
    solo_nuevas_sin_ver = bool(body.get("solo_nuevas_sin_ver"))

    if not fuentes:
        return jsonify({"error": "Elegí al menos una fuente (Century21, RE/MAX, Infocasas o Clasipar)."}), 400

    cfg = db.get_config()
    cambio = float(cfg["cambio"])
    moneda_precio = "USD" if body.get("moneda_precio") == "USD" else "PYG"
    precio_min_raw = body.get("precio_min")
    precio_max_raw = body.get("precio_max")
    precio_min_gs = convertir_a_gs(float(precio_min_raw), moneda_precio, cambio) if precio_min_raw not in (None, "") else None
    precio_max_gs = convertir_a_gs(float(precio_max_raw), moneda_precio, cambio) if precio_max_raw not in (None, "") else None

    dorm_min, dorm_max = _entero(body.get("dorm_min")), _entero(body.get("dorm_max"))
    banos_min, banos_max = _entero(body.get("banos_min")), _entero(body.get("banos_max"))

    def filtro_ambientes(item):
        return (_en_rango(item.get("dormitorios"), dorm_min, dorm_max)
                and _en_rango(item.get("banos"), banos_min, banos_max))

    zona_ok = lambda estado, municipio: zonas.zona_permitida(estado, municipio, zonas_sel)
    excluir_fn = historial.ya_registrada

    todas = []
    errores = []
    total_visto = 0
    for f in fuentes:
        try:
            resultados, visto, _omitidos = SCRAPERS[f].buscar(
                operacion, zona_ok, cfg, excluir_fn, limite=cantidad * 2, filtro_fn=filtro_ambientes
            )
            todas.extend(resultados)
            total_visto += visto
        except Exception as e:
            detalle = getattr(e, "detalle", None)
            errores.append({"fuente": f, "mensaje": str(e), "detalle": detalle})

    if tipos_sel:
        todas = [c for c in todas if c["tipo"] in tipos_sel]
    if precio_min_gs is not None:
        todas = [c for c in todas if c["precio_gs"] >= precio_min_gs]
    if precio_max_gs is not None:
        todas = [c for c in todas if c["precio_gs"] <= precio_max_gs]

    # dedupe cruzado entre fuentes (coordenadas + dormitorios + precio similar)
    finales = []
    for item in todas:
        dup = next((f for f in finales if dedupe.es_duplicado_coordenadas(item, f)), None)
        if dup is None:
            finales.append(item)
        else:
            preferida = dedupe.elegir_preferida(item, dup)
            if preferida is item:
                finales.remove(dup)
                finales.append(item)

    # dedupe contra barridos anteriores (de cualquier fuente): si ya se publicó/gestionó la
    # misma propiedad real desde otro portal, no vuelve a aparecer como candidata nueva; con
    # "Solo nuevas, nunca vistas" tildado, también se excluyen las que quedaron sin acción.
    vistas_previas = historial.listar()
    finales = [c for c in finales if not dedupe.es_duplicado_de_historial(c, vistas_previas, incluir_nuevas=solo_nuevas_sin_ver)]

    finales.sort(key=lambda c: (zonas.zona_prioridad(c.get("estado_depto"), c.get("municipio")), -c["fotos_count"]))
    finales = finales[:cantidad]

    tope = int(cfg["tope_digitos_gs"])
    candidatas = []
    for c in finales:
        datos = {
            "fotos_urls": c["fotos_urls"],
            "descripcion": c["descripcion"],
            "lat": c.get("lat"),
            "lon": c.get("lon"),
        }
        pid = historial.upsert_candidata({**c, "datos": datos})
        excede = c["operacion"] == "venta" and c["precio_gs"] > tope
        candidatas.append({
            "id": pid,
            "fuente": c["fuente"],
            "id_externo": c["id_externo"],
            "tipo": c["tipo"],
            "zona": c["zona"],
            "operacion": c["operacion"],
            "precio_gs": c["precio_gs"],
            "moneda_original": c["moneda_original"],
            "precio_original": c["precio_original"],
            "dormitorios": c["dormitorios"],
            "banos": c["banos"],
            "fotos_count": c["fotos_count"],
            "nota_precio": c["nota_precio"],
            "campo_marketplace": min(c["precio_gs"], tope) if excede else c["precio_gs"],
            "excede_tope": excede,
            "link": c["link"],
            "foto_preview": c["fotos_urls"][0] if c["fotos_urls"] else None,
            "captador_nombre": c.get("captador_nombre"),
            "tel_captador": c.get("tel_captador"),
            "link_whatsapp_captador": telefono.link_whatsapp(c.get("tel_captador"), c["id_externo"]),
        })

    historial.registrar_barrido(fuentes, operacion, zonas_sel, cantidad, len(candidatas))
    return jsonify({
        "candidatas": candidatas,
        "total_encontradas": len(candidatas),
        "total_visto": total_visto,
        "lote_sugerido": historial.siguiente_nombre_lote(),
        "errores": errores,
    })


@app.route("/api/generar", methods=["POST"])
def api_generar():
    body = request.get_json(force=True) or {}
    ids = body.get("ids") or []
    lote = (body.get("lote") or historial.siguiente_nombre_lote()).strip()
    if not _LOTE_VALIDO.match(lote):
        return jsonify({"generadas": [], "lote": lote, "errores": [
            {"id": "-", "motivo": "nombre de lote inválido: usá solo letras, números, guion o guion bajo"}]}), 400
    cfg = db.get_config()
    # Vendedor que firma este lote: si no viene del formulario, se usan los datos de Config.
    vendedor_body = body.get("vendedor") or {}
    firma = (vendedor_body.get("firma") or "").strip() or cfg["firma"]
    wa = (vendedor_body.get("wa") or "").strip() or cfg["wa"]

    generadas = []
    errores = []
    for pid in ids:
        prop = historial.obtener(pid)
        if not prop:
            errores.append({"id": pid, "motivo": "no encontrada en el historial"})
            continue
        if enlaces.link_vivo(prop["link"]) is False:
            errores.append({
                "id": pid, "id_externo": prop["id_externo"],
                "motivo": f"el link ya no carga ({prop['link']}) -- revisá manualmente antes de subirla, puede estar caída o con un problema del lado de la fuente",
            })
            continue
        datos = json.loads(prop["datos_json"] or "{}")
        dest = os.path.join(FOTOS_DIR, lote, prop["id_externo"])
        try:
            bajadas, fallos_fotos = descargar_fotos(
                datos.get("fotos_urls") or [], dest, max_fotos=int(cfg.get("max_fotos") or 0)
            )
            texto_anuncio = texto.generar_texto(
                operacion=prop["operacion"],
                tipo_label=prop["tipo"] or "Propiedad",
                zona=prop["zona"] or "",
                precio_gs=prop["precio_gs"],
                precio_original=prop["precio_original"],
                moneda_original=prop["moneda_original"],
                dormitorios=prop["dormitorios"],
                banos=prop["banos"],
                m2=prop["m2"],
                descripcion=datos.get("descripcion", ""),
                id_externo=prop["id_externo"],
                wa=wa,
                firma=firma,
            )
            with open(os.path.join(dest, "texto.txt"), "w", encoding="utf-8") as f:
                f.write(texto_anuncio)
            historial.marcar_generada(pid, lote, dest)
            tope = int(cfg["tope_digitos_gs"])
            excede = prop["operacion"] == "venta" and prop["precio_gs"] > tope
            generadas.append({
                "id": pid, "id_externo": prop["id_externo"], "carpeta": dest,
                "fotos_bajadas": len(bajadas), "fotos_con_error": fallos_fotos,
                "texto_path": os.path.join(dest, "texto.txt"),
                "campo_marketplace": min(prop["precio_gs"], tope) if excede else prop["precio_gs"],
                "excede_tope": excede,
            })
        except Exception as e:
            errores.append({"id": pid, "motivo": str(e)})

    if generadas:
        _escribir_captadores_txt(lote)

    return jsonify({"generadas": generadas, "errores": errores, "lote": lote,
                    "vendedor": {"firma": firma, "wa": wa}})


@app.route("/api/lote/<lote>.zip", methods=["GET"])
def api_descargar_lote(lote):
    """ZIP del lote con las carpetas de fotos + texto.txt, para bajarlo desde el navegador
    (necesario cuando la herramienta corre en un servidor y no en esta PC). captadores.txt
    queda afuera: es interno y no debe llegar a otro vendedor."""
    if not _LOTE_VALIDO.match(lote):
        return jsonify({"error": "lote inválido"}), 400
    origen = os.path.join(FOTOS_DIR, lote)
    if not os.path.isdir(origen):
        return jsonify({"error": f"el lote {lote} no existe"}), 404
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for carpeta, _subdirs, archivos in os.walk(origen):
            for nombre in archivos:
                if nombre == "captadores.txt":
                    continue
                ruta = os.path.join(carpeta, nombre)
                zf.write(ruta, os.path.join(lote, os.path.relpath(ruta, origen)))
    buffer.seek(0)
    return send_file(buffer, mimetype="application/zip", as_attachment=True,
                     download_name=f"{lote}.zip")


def _escribir_captadores_txt(lote):
    """Reconstruye fotos\\<lote>\\captadores.txt con el captador de cada ficha ya generada
    de ese lote (no se pega en Marketplace, es solo para uso interno de Pablo)."""
    filas = historial.listar(lote=lote)
    lineas = []
    for p in filas:
        nombre = p.get("captador_nombre") or "Sin dato"
        tel = p.get("tel_captador") or "Sin dato"
        lineas.append(
            f"{p['id_externo']} ({p['fuente']}) · {p.get('zona') or '-'} · "
            f"Captador: {nombre} · Tel/WhatsApp: {tel} · {p.get('link') or ''}"
        )
    dest = os.path.join(FOTOS_DIR, lote)
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "captadores.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")


@app.route("/api/historial", methods=["GET"])
def api_historial():
    filtros = {
        "estado": request.args.get("estado") or None,
        "fuente": request.args.get("fuente") or None,
        "lote": request.args.get("lote") or None,
        "id_externo": request.args.get("id_externo") or None,
        "dorm_min": _entero(request.args.get("dorm_min")),
        "dorm_max": _entero(request.args.get("dorm_max")),
        "banos_min": _entero(request.args.get("banos_min")),
        "banos_max": _entero(request.args.get("banos_max")),
        "zona": request.args.get("zona") or None,
    }
    filas = historial.listar(**filtros)
    for p in filas:
        p["link_whatsapp_captador"] = telefono.link_whatsapp(p.get("tel_captador"), p.get("id_externo"))
    return jsonify(filas)


@app.route("/api/propiedades/<int:pid>/estado", methods=["POST"])
def api_marcar_estado(pid):
    body = request.get_json(force=True) or {}
    estado = body.get("estado")
    try:
        historial.marcar_estado(pid, estado)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(historial.obtener(pid))


# ---------- Captación (Google Maps) ----------
def _contactos_con_links(filas, cfg):
    plantilla = cfg.get("msg_captacion") or ""
    for f in filas:
        f["link_whatsapp"] = captacion.link_whatsapp(f.get("telefono"), f.get("nombre"), f.get("zona"), plantilla)
    return filas


@app.route("/api/captacion/buscar", methods=["POST"])
def api_captacion_buscar():
    body = request.get_json(force=True) or {}
    rubro = (body.get("rubro") or "").strip()
    claves = body.get("zonas") or []
    por_zona = min(max(int(body.get("por_zona") or 20), 1), 60)
    if not rubro:
        return jsonify({"error": "Escribí qué rubro buscar (ej. inmobiliaria, constructora)."}), 400
    nombres = {z["clave"]: z["nombre"] for z in zonas.ZONAS}
    claves = [c for c in claves if c in nombres]
    if not claves:
        return jsonify({"error": "Elegí al menos una zona."}), 400

    cfg = db.get_config()
    ids_ya_existentes = {f["id"] for f in captacion.listar()}
    ids, errores = [], []
    for clave in claves:
        zona = nombres[clave].replace(" (capital)", "")
        try:
            lugares = maps.buscar_lugares(cfg.get("google_maps_key"), f"{rubro} en {zona}, Paraguay", por_zona)
        except maps.ErrorMaps as e:
            errores.append({"zona": zona, "mensaje": str(e)})
            if "API key" in str(e) or " 40" in str(e):
                break  # key faltante o inválida: no tiene sentido seguir con las demás zonas
            continue
        except Exception as e:
            errores.append({"zona": zona, "mensaje": f"Fallo de red: {e}"})
            continue
        ids.extend(captacion.guardar(lugares, rubro, zona))

    ids = list(dict.fromkeys(ids))  # el mismo negocio puede salir en dos zonas vecinas
    filas = _contactos_con_links(captacion.listar(ids=ids), cfg)
    for f in filas:
        f["ya_estaba"] = f["id"] in ids_ya_existentes
    return jsonify({
        "contactos": filas,
        "nuevos": sum(1 for f in filas if not f["ya_estaba"]),
        "errores": errores,
    })


@app.route("/api/captacion", methods=["GET"])
def api_captacion_listar():
    filas = captacion.listar(
        estado=request.args.get("estado") or None,
        rubro=request.args.get("rubro") or None,
        zona=request.args.get("zona") or None,
    )
    return jsonify(_contactos_con_links(filas, db.get_config()))


@app.route("/api/captacion/<int:cid>", methods=["POST"])
def api_captacion_actualizar(cid):
    body = request.get_json(force=True) or {}
    try:
        captacion.actualizar(cid, estado=body.get("estado"), nota=body.get("nota"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@app.route("/api/captacion.csv", methods=["GET"])
def api_captacion_csv():
    filas = captacion.listar(
        estado=request.args.get("estado") or None,
        rubro=request.args.get("rubro") or None,
        zona=request.args.get("zona") or None,
    )
    return Response(
        captacion.a_csv(filas),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=captacion.csv"},
    )


@app.route("/api/propiedades/<int:pid>/telefono", methods=["POST"])
def api_guardar_telefono(pid):
    body = request.get_json(force=True) or {}
    tel = (body.get("telefono") or "").strip()
    if tel and not telefono.normalizar_wa(tel):
        return jsonify({"error": "Ese teléfono no tiene números."}), 400
    prop = historial.obtener(pid)
    if not prop:
        return jsonify({"error": "Propiedad no encontrada."}), 404
    historial.guardar_telefono(pid, tel)
    # Si la propiedad ya tiene carpeta generada, el captadores.txt del lote se rehace con el tel.
    if prop.get("lote"):
        _escribir_captadores_txt(prop["lote"])
    return jsonify({
        "tel_captador": tel or None,
        "link_whatsapp_captador": telefono.link_whatsapp(tel, prop["id_externo"]),
    })


if __name__ == "__main__":
    db.init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
