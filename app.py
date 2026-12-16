import io
import json
import os
import re
import threading
import zipfile

from flask import Flask, Response, jsonify, render_template, request, send_file

from config import FOTOS_DIR, PUBLICACIONES_DIR
import db
from comun import historial, texto, zonas, dedupe, telefono, enlaces, tipos, captacion, maps, seguimiento, verificacion, consultas, opciones, reverificar
from comun.precios import convertir_a_gs
from comun.fotos import descargar_fotos
from scrapers import century21, remax, infocasas, clasipar

app = Flask(__name__)
from empleos.rutas import bp as empleos_bp
app.register_blueprint(empleos_bp)
from ingresos.rutas import bp as ingresos_bp
app.register_blueprint(ingresos_bp)

SCRAPERS = {
    "century21": century21,
    "remax": remax,
    "infocasas": infocasas,
    "clasipar": clasipar,
}


_migrado = False
_lock_migrar = threading.Lock()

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
        with _lock_migrar:  # al cargar la página llegan varias consultas juntas: migrar una sola vez
            if not _migrado:
                db.migrar()
                _migrado = True
                # Re-verificación diaria de lo publicado (Fase 0): en segundo plano, si pasaron 24 h.
                try:
                    reverificar.lanzar()
                except Exception:
                    pass


@app.route("/")
def index():
    return render_template(
        "index.html",
        grupos_zona=zonas.grupos_con_zonas(),
        tipos_disponibles=tipos.TIPOS_DISPONIBLES,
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

    # zonas_sel mezcla zonas enteras ('luque') y barrios ('asuncion:villa_morra').
    zona_ok = lambda estado, municipio, parcial=False: zonas.zona_permitida(estado, municipio, zonas_sel, parcial=parcial)
    excluir_fn = historial.ya_registrada

    todas = []
    errores = []
    descartes = {}
    total_visto = 0
    for f in fuentes:
        try:
            resultados, visto, omitidos = SCRAPERS[f].buscar(
                operacion, zona_ok, cfg, excluir_fn, limite=cantidad * 2, filtro_fn=filtro_ambientes
            )
            for _id, motivo in omitidos:
                clave = f"{f}: {str(motivo).split('(')[0].strip()}"
                descartes[clave] = descartes.get(clave, 0) + 1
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
    antes_hist = len(finales)
    finales = [c for c in finales if not dedupe.es_duplicado_de_historial(c, vistas_previas, incluir_nuevas=solo_nuevas_sin_ver)]
    dup_historial = antes_hist - len(finales)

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
        "descartes": {**descartes, **({"ya gestionadas en otro portal": dup_historial} if dup_historial else {})},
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
    # Re-chequeo EN VIVO contra la fuente justo antes de generar (15/11/2026): se colaban fichas
    # canceladas/reservadas/alquiladas y datos viejos de precio o dormitorios. RE/MAX se consulta
    # en bloque; las demás fuentes ficha por ficha (comun.verificacion.revalidar).
    ids_remax = []
    for pid in ids:
        p0 = historial.obtener(pid)
        if p0 and p0["fuente"] == "remax":
            ids_remax.append(p0["id_externo"])
    try:
        vivos_remax = remax.verificar_en_vivo(ids_remax) if ids_remax else {}
    except Exception as e:
        vivos_remax = {"__error__": str(e)}
    errores = []
    for pid in ids:
        prop = historial.obtener(pid)
        if not prop:
            errores.append({"id": pid, "motivo": "no encontrada en el historial"})
            continue
        # Fase 0 (15/11/2026): solo se genera lo que el captador confirmó (salvo forzar).
        if not body.get("forzar"):
            motivo = consultas.motivo_no_generar(prop)
            if motivo:
                errores.append({"id": pid, "id_externo": prop["id_externo"], "motivo": motivo})
                continue
        descartar, problema = verificacion.revalidar(prop, vivos_remax if prop["fuente"] == "remax" else None)
        if descartar:
            historial.marcar_estado(pid, "descartada")
            errores.append({"id": pid, "id_externo": prop["id_externo"], "motivo": f"{problema} -- descartada, no se generó"})
            continue
        if problema:
            errores.append({"id": pid, "id_externo": prop["id_externo"], "motivo": problema})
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


@app.route("/api/reverificar", methods=["GET", "POST"])
def api_reverificar():
    if request.method == "POST":
        return jsonify(reverificar.lanzar(forzar=True))
    return jsonify({**reverificar.ESTADO, "ultima": db.get_config().get("ultima_reverificacion")})


# ---------- Consultas a captadores (Fase 0) ----------
@app.route("/api/consultas/preparar", methods=["POST"])
def api_consultas_preparar():
    ids = [int(i) for i in ((request.get_json(force=True) or {}).get("ids") or [])]
    if not ids:
        return jsonify({"error": "Elegí al menos una candidata."}), 400
    return jsonify(consultas.preparar(ids))


@app.route("/api/consultas/enviada", methods=["POST"])
def api_consultas_enviada():
    ids = [int(i) for i in ((request.get_json(force=True) or {}).get("ids") or [])]
    if not ids:
        return jsonify({"error": "sin ids"}), 400
    consultas.marcar_enviada(ids)
    return jsonify({"ok": True, "consultados_hoy": consultas.captadores_consultados_hoy()})


@app.route("/api/consultas", methods=["GET"])
def api_consultas_listar():
    return jsonify(consultas.listar_pendientes())


@app.route("/api/propiedades/<int:pid>/respuesta", methods=["POST"])
def api_respuesta_captador(pid):
    body = request.get_json(force=True) or {}
    if "disponible" not in body:
        return jsonify({"error": "falta 'disponible' (true/false)"}), 400
    try:
        p = consultas.registrar_respuesta(pid, bool(body["disponible"]), body.get("nota") or "")
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    p.pop("datos_json", None)
    return jsonify(p)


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


# ---------- Seguimiento de clientes ----------
# También los usa el agente lead-sweep (curl a 127.0.0.1:5000) para anotar lo que ve en los chats.
def _error(e):
    codigo = 404 if isinstance(e, LookupError) else 400
    return jsonify({"error": str(e).strip("'\"")}), codigo


@app.route("/api/seguimiento/meta", methods=["GET"])
def api_seg_meta():
    return jsonify({
        "etapas": [{"clave": c, "label": l} for c, l, _, _ in seguimiento.ETAPAS],
        "acciones": {k: {"label": a["label"], "destino": a["destino"]} for k, a in seguimiento.ACCIONES.items()},
    })


@app.route("/api/casos", methods=["GET"])
def api_casos_listar():
    return jsonify(seguimiento.listar(
        incluir_cerrados=request.args.get("todos") == "1",
        wa=request.args.get("wa") or None,
        q=(request.args.get("q") or "").strip() or None,
    ))


@app.route("/api/bandeja", methods=["GET"])
def api_bandeja():
    return jsonify(seguimiento.bandeja(incluir_cerrados=request.args.get("todos") == "1"))


@app.route("/api/casos", methods=["POST"])
def api_casos_crear():
    body = request.get_json(force=True) or {}
    try:
        cid = seguimiento.crear(body, origen=body.get("origen") or "manual")
    except (ValueError, LookupError) as e:
        return _error(e)
    return jsonify(seguimiento.obtener(cid))


@app.route("/api/casos/<int:cid>", methods=["GET"])
def api_caso(cid):
    caso = seguimiento.obtener(cid)
    return jsonify(caso) if caso else (jsonify({"error": "Caso no encontrado."}), 404)


@app.route("/api/casos/<int:cid>", methods=["POST"])
def api_caso_actualizar(cid):
    body = request.get_json(force=True) or {}
    try:
        seguimiento.actualizar(cid, body, quien=body.get("quien") or "pablo")
    except (ValueError, LookupError) as e:
        return _error(e)
    return jsonify(seguimiento.obtener(cid))


@app.route("/api/casos/<int:cid>/opciones", methods=["GET"])
def api_caso_opciones(cid):
    """Hasta 3 propiedades activas (verificadas en vivo) que coinciden con lo que busca el cliente."""
    caso = seguimiento.obtener(cid)
    if not caso:
        return jsonify({"error": "Caso no encontrado."}), 404
    try:
        n = int(request.args.get("n") or 3)
        res = opciones.buscar(caso, n=n)
        res["busqueda_fuentes"] = _BUSQUEDAS_FUENTES.get(cid)
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


# Búsqueda en vivo en las fuentes, en segundo plano (Infocasas y Century21 tardan minutos).
_BUSQUEDAS_FUENTES = {}


@app.route("/api/casos/<int:cid>/opciones/buscar-fuentes", methods=["POST"])
def api_caso_buscar_fuentes(cid):
    import threading
    from datetime import datetime
    caso = seguimiento.obtener(cid)
    if not caso:
        return jsonify({"error": "Caso no encontrado."}), 404
    actual = _BUSQUEDAS_FUENTES.get(cid)
    if actual and actual["estado"] == "buscando":
        return jsonify(actual)
    estado = {"estado": "buscando", "inicio": datetime.now().isoformat(timespec="seconds"),
              "fuentes": {}, "nuevas": 0}
    _BUSQUEDAS_FUENTES[cid] = estado

    def trabajo():
        for f in ("remax", "infocasas", "century21"):
            estado["fuentes"][f] = "buscando"
            try:
                nuevas, errores = opciones.buscar_en_fuentes(caso, fuentes=(f,))
                estado["nuevas"] += nuevas
                estado["fuentes"][f] = f"{nuevas} nuevas" + (f" ({'; '.join(errores)})" if errores else "")
            except Exception as e:
                estado["fuentes"][f] = f"error: {e}"
        estado["estado"] = "listo"
        estado["fin"] = datetime.now().isoformat(timespec="seconds")
        seguimiento.agregar_evento(cid, "sistema", f"Búsqueda en fuentes terminada: {estado['nuevas']} propiedades nuevas que coinciden "
                                   f"({', '.join(f'{k}: {v}' for k, v in estado['fuentes'].items())}).", tipo="nota")

    threading.Thread(target=trabajo, daemon=True).start()
    return jsonify(estado)


@app.route("/api/casos/<int:cid>/opciones/ofrecidas", methods=["POST"])
def api_caso_opciones_ofrecidas(cid):
    """Registra que se le ofrecieron estas Refs (no se le vuelven a ofrecer)."""
    body = request.get_json(force=True) or {}
    refs = [str(r).strip() for r in (body.get("refs") or []) if str(r).strip()]
    caso = seguimiento.obtener(cid)
    if not caso or not refs:
        return jsonify({"error": "Caso o refs faltantes."}), 400
    previas = [r for r in (caso.get("opciones_ofrecidas") or "").split(",") if r.strip()]
    seguimiento.actualizar(cid, {"opciones_ofrecidas": ",".join(dict.fromkeys(previas + refs))},
                           quien=body.get("quien") or "pablo")
    seguimiento.agregar_evento(cid, body.get("quien") or "pablo",
                               body.get("texto") or ("Opciones ofrecidas: Ref. " + ", ".join(refs)))
    return jsonify(seguimiento.obtener(cid))


@app.route("/api/casos/<int:cid>/eventos", methods=["POST"])
def api_caso_evento(cid):
    body = request.get_json(force=True) or {}
    try:
        seguimiento.agregar_evento(cid, body.get("quien") or "pablo", body.get("texto"),
                                   body.get("tipo") or "mensaje", body.get("fecha") or None)
    except (ValueError, LookupError) as e:
        return _error(e)
    return jsonify(seguimiento.obtener(cid))


@app.route("/api/casos/<int:cid>/accion/<accion>", methods=["GET"])
def api_caso_accion_preparar(cid, accion):
    caso = seguimiento.obtener(cid)
    if not caso:
        return jsonify({"error": "Caso no encontrado."}), 404
    try:
        return jsonify(seguimiento.preparar_accion(caso, accion))
    except ValueError as e:
        return _error(e)


@app.route("/api/casos/<int:cid>/accion/<accion>", methods=["POST"])
def api_caso_accion_registrar(cid, accion):
    try:
        texto = (request.get_json(silent=True) or {}).get("texto")
        return jsonify(seguimiento.registrar_accion(cid, accion, texto))
    except (ValueError, LookupError) as e:
        return _error(e)


@app.route("/api/ref/<path:ref>", methods=["GET"])
def api_buscar_ref(ref):
    return jsonify(seguimiento.buscar_ref(ref))


@app.route("/api/casos/importar-leads", methods=["POST"])
def api_importar_leads():
    try:
        return jsonify(seguimiento.importar_leads_csv())
    except LookupError as e:
        return _error(e)


if __name__ == "__main__":
    db.init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
