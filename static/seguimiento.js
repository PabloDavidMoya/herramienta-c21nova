// ---------- Seguimiento de clientes ----------
// Tablero por etapas + ficha del caso con línea de tiempo y mensajes listos (wa.me / copiar).
// Usa esc() de app.js.

let segMeta = null;          // {etapas: [...], acciones: {...}}
let segCasos = [];
let casoAbierto = null;      // caso completo (con eventos)
let accionPreparada = null;  // respuesta de GET /accion/<x>

const ACCIONES_POR_ETAPA = {
  nuevo: ["pedir_wa", "consultar_captador"],
  pedir_wa: ["pedir_wa", "consultar_captador"],
  consultar_captador: ["consultar_captador"],
  esperando_captador: ["recordar_captador", "enviar_ficha", "otras_opciones"],
  ficha_enviada: ["proponer_visita", "coordinar_visita", "otras_opciones"],
  visita: ["coordinar_visita", "recordar_visita", "post_visita"],
  cerrado: [],
  descartado: ["otras_opciones"],
};
const NOMBRE_QUIEN = { cliente: "Cliente", captador: "Captador", pablo: "Yo", amy: "Amy", sistema: "Sistema" };

async function segFetch(url, opts = {}) {
  const resp = await fetch(url, opts.body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(opts.body),
  } : opts);
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || "Error");
  return data;
}

function hace(iso) {
  if (!iso) return "";
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 1) return "recién";
  if (min < 60) return `hace ${min} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `hace ${h} h`;
  return `hace ${Math.round(h / 24)} días`;
}

function fmtFecha(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString("es-PY", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

async function cargarSeguimiento() {
  if (!segMeta) segMeta = await segFetch("/api/seguimiento/meta");
  const params = new URLSearchParams();
  if (document.getElementById("seg-cerrados").checked) params.set("todos", "1");
  const q = document.getElementById("seg-buscar").value.trim();
  if (q) params.set("q", q);
  segCasos = await segFetch("/api/casos?" + params.toString());
  pintarPendientes();
  pintarTablero();
  actualizarBadge(segCasos);
  const abiertos = segCasos.filter(c => !["cerrado", "descartado"].includes(c.etapa)).length;
  document.getElementById("seg-contador").textContent = `${abiertos} casos abiertos`;
}

function actualizarBadge(casos) {
  const n = casos.filter(c => c.alerta).length;
  const b = document.getElementById("badge-seg");
  b.hidden = !n;
  b.textContent = n;
}

function pintarPendientes() {
  const cont = document.getElementById("seg-pendientes");
  const con = segCasos.filter(c => c.alerta)
    .sort((a, b) => (a.alerta.nivel === "hoy" ? 0 : 1) - (b.alerta.nivel === "hoy" ? 0 : 1)
      || new Date(a.actualizado) - new Date(b.actualizado));
  if (!con.length) {
    cont.innerHTML = segCasos.length ? '<p class="msg-ok">Todo al día: nadie está esperando respuesta.</p>' : "";
    return;
  }
  cont.innerHTML = `<h2>Para hacer ahora <small>${con.length}</small></h2><ul>${con.map(c => `
    <li class="pend pend--${c.alerta.nivel}">
      <span class="pend__punto"></span>
      <button type="button" class="pend__nombre" data-abrir="${c.id}">${esc(c.cliente_nombre)}</button>
      <span class="pend__prop">${esc(c.ref ? "Ref. " + c.ref : (c.propiedad || ""))}</span>
      <span class="pend__texto">${esc(c.alerta.texto)}</span>
      ${c.alerta.accion ? `<button type="button" class="btn-sec btn-chico" data-abrir="${c.id}" data-accion="${c.alerta.accion}">${esc(segMeta.acciones[c.alerta.accion].label)}</button>` : ""}
    </li>`).join("")}</ul>`;
}

function pintarTablero() {
  const verCerrados = document.getElementById("seg-cerrados").checked;
  const etapas = segMeta.etapas.filter(e => verCerrados || !["cerrado", "descartado"].includes(e.clave));
  document.getElementById("seg-tablero").innerHTML = etapas.map(e => {
    const casos = segCasos.filter(c => c.etapa === e.clave);
    return `<div class="col" data-etapa="${e.clave}">
      <div class="col__cab"><span>${esc(e.label)}</span><i>${casos.length}</i></div>
      <div class="col__lista">${casos.map(tarjeta).join("") || '<p class="col__vacia">—</p>'}</div>
    </div>`;
  }).join("");
}

function tarjeta(c) {
  const ult = c.ultimo;
  return `<button type="button" class="tarjeta${c.alerta ? " tarjeta--" + c.alerta.nivel : ""}" data-abrir="${c.id}">
    <span class="tarjeta__nombre">${esc(c.cliente_nombre)}</span>
    <span class="tarjeta__prop">${c.ref ? `<b>${esc(c.ref)}</b> ` : ""}${esc((c.propiedad || "").slice(0, 60))}</span>
    ${c.captador_nombre ? `<span class="tarjeta__cap">Captador: ${esc(c.captador_nombre)}</span>` : ""}
    ${ult ? `<span class="tarjeta__ult"><em>${NOMBRE_QUIEN[ult.quien] || ult.quien}:</em> ${esc(ult.texto.replace(/^\[[^\]]*\]\s*/, "").slice(0, 70))}</span>` : ""}
    <span class="tarjeta__pie">${c.canal === "messenger" ? "Messenger" : c.canal === "whatsapp" ? "WhatsApp" : "Otro"}${c.cliente_wa ? " · tiene WA" : ""} · ${hace(c.actualizado)}</span>
  </button>`;
}

// ---------- Abrir ficha ----------
document.getElementById("tab-seguimiento").addEventListener("click", ev => {
  const b = ev.target.closest("[data-abrir]");
  if (b) abrirCaso(parseInt(b.dataset.abrir, 10), b.dataset.accion);
});

async function abrirCaso(id, accion) {
  casoAbierto = await segFetch(`/api/casos/${id}`);
  pintarCaso();
  const dlg = document.getElementById("dlg-caso");
  if (!dlg.open) dlg.showModal();
  if (accion) prepararAccion(accion);
}

function pintarCaso() {
  const c = casoAbierto;
  document.getElementById("caso-titulo").textContent = c.cliente_nombre;
  document.getElementById("caso-sub").textContent =
    `Caso #${c.id} · creado ${fmtFecha(c.creado)}${c.origen && c.origen !== "manual" ? " · desde " + c.origen : ""}`;
  document.getElementById("caso-etapa").innerHTML = segMeta.etapas
    .map(e => `<option value="${e.clave}"${e.clave === c.etapa ? " selected" : ""}>${esc(e.label)}</option>`).join("");
  document.getElementById("caso-alerta").innerHTML = c.alerta
    ? `<p class="aviso-caso aviso-caso--${c.alerta.nivel}">${esc(c.alerta.texto)}</p>` : "";

  const f = document.getElementById("form-caso");
  ["cliente_nombre", "cliente_wa", "canal", "ref", "propiedad", "captador_nombre", "captador_wa", "nota",
   ...CAMPOS_BUSCA].forEach(k => f.elements[k].value = c[k] ?? "");
  pintarOpcionesInicial();
  f.elements.visita_en.value = (c.visita_en || "").slice(0, 16);
  pintarInfoRef(document.getElementById("caso-info-ref"), c.info_ref);

  document.getElementById("caso-botones").innerHTML = (ACCIONES_POR_ETAPA[c.etapa] || []).concat(
    Object.keys(segMeta.acciones).filter(k => !(ACCIONES_POR_ETAPA[c.etapa] || []).includes(k))
  ).map((k, i) => {
    const a = segMeta.acciones[k];
    const sugerida = i < (ACCIONES_POR_ETAPA[c.etapa] || []).length;
    return `<button type="button" class="btn-accion${sugerida ? " btn-accion--sug" : ""}" data-accion="${k}"
      title="Para el ${a.destino}">${a.destino === "captador" ? "→ Captador" : "→ Cliente"} · ${esc(a.label)}</button>`;
  }).join("");
  document.getElementById("caso-preview").hidden = true;

  const tl = document.getElementById("caso-timeline");
  tl.innerHTML = c.eventos.map(e => `
    <div class="ev ev--${e.quien} ev--${e.tipo}">
      <div class="ev__meta">${NOMBRE_QUIEN[e.quien] || e.quien}${e.tipo === "nota" ? " · nota" : ""} · ${fmtFecha(e.fecha)}</div>
      <div class="ev__texto">${esc(e.texto)}</div>
    </div>`).join("");
  tl.scrollTop = tl.scrollHeight;
}

function pintarInfoRef(div, info) {
  if (!info || !Object.keys(info).length) { div.innerHTML = ""; return; }
  const partes = [];
  if (info.confirmado) partes.push(`<span class="ok">✓ Confirmada con el captador el ${esc(info.confirmado.confirmado)}</span>${info.confirmado.notas ? " — " + esc(info.confirmado.notas) : ""}${info.confirmado.fotos_carpeta ? `<br>Fotos: <code>${esc(info.confirmado.fotos_carpeta)}</code>` : ""}`);
  if (info.link) partes.push(`<a href="${esc(info.link)}" target="_blank" rel="noopener">Ver publicación</a>`);
  div.innerHTML = partes.join("<br>");
}

// Cerrar diálogos
document.querySelectorAll("dialog [data-cerrar]").forEach(b =>
  b.addEventListener("click", () => b.closest("dialog").close()));
document.getElementById("dlg-caso").addEventListener("close", () => { casoAbierto = null; cargarSeguimiento(); });

// Cambiar etapa
document.getElementById("caso-etapa").addEventListener("change", async ev => {
  casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}`, { body: { etapa: ev.target.value } });
  pintarCaso();
});

// Guardar datos
document.getElementById("form-caso").addEventListener("submit", async ev => {
  ev.preventDefault();
  const f = ev.target;
  const body = {};
  ["cliente_nombre", "cliente_wa", "canal", "ref", "propiedad", "captador_nombre", "captador_wa", "visita_en", "nota",
   ...CAMPOS_BUSCA].forEach(k => body[k] = f.elements[k].value.trim());
  try {
    casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}`, { body });
    pintarCaso();
  } catch (e) { alertaSeg(e.message); }
});

// Si cambian la Ref. en la ficha, completar captador/descripción vacíos
document.querySelector('#form-caso [name="ref"]').addEventListener("change", ev =>
  autocompletarRef(ev.target.value, document.getElementById("form-caso"), document.getElementById("caso-info-ref")));

async function autocompletarRef(ref, form, infoDiv) {
  ref = ref.trim();
  if (!ref) { infoDiv.innerHTML = ""; return; }
  const info = await segFetch("/api/ref/" + encodeURIComponent(ref));
  ["propiedad", "captador_nombre", "captador_wa"].forEach(k => {
    if (info[k] && !form.elements[k].value.trim()) form.elements[k].value = info[k];
  });
  pintarInfoRef(infoDiv, info);
  if (!Object.keys(info).length) infoDiv.innerHTML = '<span class="tenue">No encontré esa Ref. en la base: completá el captador a mano.</span>';
}

// ---------- Mensajes listos ----------
document.getElementById("caso-botones").addEventListener("click", ev => {
  const b = ev.target.closest("[data-accion]");
  if (b) prepararAccion(b.dataset.accion);
});

async function prepararAccion(accion) {
  accionPreparada = await segFetch(`/api/casos/${casoAbierto.id}/accion/${accion}`);
  const p = accionPreparada;
  document.getElementById("prev-label").textContent = p.label;
  document.getElementById("prev-destino").textContent = p.destino === "captador"
    ? `para ${casoAbierto.captador_nombre || "el captador"}` : `para ${casoAbierto.cliente_nombre}`;
  document.getElementById("prev-texto").value = p.texto;
  const btn = document.getElementById("prev-enviar");
  const aviso = document.getElementById("prev-aviso");
  aviso.innerHTML = "";
  btn.disabled = false;
  if (p.copiar_en) {
    btn.textContent = "Copiar para pegar en Messenger";
  } else if (p.falta_numero) {
    btn.textContent = "Falta el WhatsApp";
    btn.disabled = true;
    aviso.innerHTML = `<p class="msg-error">Cargá el WhatsApp del ${p.destino} en los datos del caso y guardá.</p>`;
  } else {
    btn.textContent = "Abrir en WhatsApp";
  }
  const prev = document.getElementById("caso-preview");
  prev.hidden = false;
  prev.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

document.getElementById("prev-cancelar").addEventListener("click", () => {
  document.getElementById("caso-preview").hidden = true;
});

document.getElementById("prev-enviar").addEventListener("click", async () => {
  const p = accionPreparada;
  const texto = document.getElementById("prev-texto").value;
  if (p.copiar_en) {
    try { await navigator.clipboard.writeText(texto); } catch (e) {
      document.getElementById("prev-texto").select();
      document.execCommand("copy");
    }
  } else {
    window.open(`https://wa.me/${p.wa}?text=${encodeURIComponent(texto)}`, "_blank", "noopener");
  }
  casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}/accion/${p.accion}`, { body: { texto } });
  pintarCaso();
  if (p.copiar_en) alertaSeg("Copiado. Pegalo en el chat de Messenger del cliente.", true);
});

function alertaSeg(msg, ok) {
  const div = document.getElementById("caso-alerta");
  div.innerHTML = `<p class="${ok ? "msg-ok" : "msg-error"}">${esc(msg)}</p>`;
}

// ---------- Anotar mensaje / nota ----------
document.getElementById("form-evento").addEventListener("submit", async ev => {
  ev.preventDefault();
  const texto = document.getElementById("evento-texto").value.trim();
  if (!texto) return;
  let quien = ev.target.elements.quien.value;
  const tipo = quien === "nota" ? "nota" : "mensaje";
  if (quien === "nota") quien = "pablo";
  casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}/eventos`, { body: { quien, texto, tipo } });
  document.getElementById("evento-texto").value = "";
  pintarCaso();
});

// ---------- Nuevo caso ----------
document.getElementById("btn-nuevo-caso").addEventListener("click", async () => {
  if (!segMeta) segMeta = await segFetch("/api/seguimiento/meta");
  const f = document.getElementById("form-nuevo");
  f.reset();
  document.getElementById("nuevo-info-ref").innerHTML = "";
  document.getElementById("dlg-nuevo").showModal();
});

document.getElementById("nuevo-ref").addEventListener("change", ev =>
  autocompletarRef(ev.target.value, document.getElementById("form-nuevo"), document.getElementById("nuevo-info-ref")));

document.getElementById("form-nuevo").addEventListener("submit", async ev => {
  ev.preventDefault();
  const body = Object.fromEntries(new FormData(ev.target).entries());
  try {
    const caso = await segFetch("/api/casos", { body });
    document.getElementById("dlg-nuevo").close();
    await cargarSeguimiento();
    abrirCaso(caso.id);
  } catch (e) {
    document.getElementById("nuevo-info-ref").innerHTML = `<p class="msg-error">${esc(e.message)}</p>`;
  }
});

// ---------- Filtros / importar ----------
let segBuscarTimer = null;
document.getElementById("seg-buscar").addEventListener("input", () => {
  clearTimeout(segBuscarTimer);
  segBuscarTimer = setTimeout(cargarSeguimiento, 250);
});
document.getElementById("seg-cerrados").addEventListener("change", cargarSeguimiento);

document.getElementById("btn-importar-leads").addEventListener("click", async () => {
  const est = document.getElementById("estado-seg");
  est.innerHTML = '<p class="msg-cargando">Importando base\\leads.csv...</p>';
  try {
    const r = await segFetch("/api/casos/importar-leads", { method: "POST" });
    est.innerHTML = `<p class="msg-ok">Importados ${r.creados} casos nuevos.${r.salteados.length
      ? ` Salteados ${r.salteados.length} (captadores, no-leads o filas con columnas corridas): ${esc(r.salteados.join(", "))}` : ""}</p>`;
    cargarSeguimiento();
  } catch (e) { est.innerHTML = `<p class="msg-error">${esc(e.message)}</p>`; }
});

// Badge de pendientes en la pestaña, aunque estés en otra (se refresca cada 2 min).
async function refrescarBadge() {
  try { actualizarBadge(await segFetch("/api/casos")); } catch (e) {}
}
refrescarBadge();
setInterval(() => {
  if (document.getElementById("tab-seguimiento").classList.contains("activo") && !casoAbierto) cargarSeguimiento();
  else refrescarBadge();
}, 120000);


// ============================================================
// QUÉ BUSCA + OPCIONES (Fase 0, 15/11/2026)
// ============================================================
const CAMPOS_BUSCA = ["busca_operacion", "busca_tipo", "busca_zonas", "busca_precio_min", "busca_precio_max", "busca_dorm_min", "busca_uso"];
let pollFuentes = null;

function pintarOpcionesInicial() {
  if (pollFuentes) { clearInterval(pollFuentes); pollFuentes = null; }
  const ofrecidas = (casoAbierto && casoAbierto.opciones_ofrecidas) || "";
  document.getElementById("opc-resultado").innerHTML = ofrecidas
    ? `<p class="cons-ayuda">Ya ofrecidas: Ref. ${esc(ofrecidas.split(",").join(", "))}. No se repiten.</p>`
    : '<p class="cons-vacio">Guardá "Qué busca" y tocá Buscar. Solo se ofrece lo verificado en vivo.</p>';
}

async function guardarBuscaSiCambio() {
  const f = document.getElementById("form-caso");
  const body = {};
  let cambio = false;
  CAMPOS_BUSCA.forEach(k => {
    const v = f.elements[k].value.trim();
    body[k] = v;
    if (String(casoAbierto[k] ?? "") !== v) cambio = true;
  });
  if (cambio) casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}`, { body });
}

async function buscarOpciones() {
  const div = document.getElementById("opc-resultado");
  div.innerHTML = '<p class="msg-cargando">Buscando y verificando en vivo cada opción...</p>';
  try {
    await guardarBuscaSiCambio();
    const d = await segFetch(`/api/casos/${casoAbierto.id}/opciones`);
    pintarOpciones(d);
  } catch (e) { div.innerHTML = `<p class="msg-error">${esc(e.message)}</p>`; }
}

function pintarOpciones(d) {
  const div = document.getElementById("opc-resultado");
  let html = "";
  const bf = d.busqueda_fuentes;
  if (bf) {
    html += `<p class="cons-ayuda">Búsqueda en fuentes: <b>${bf.estado === "buscando" ? "en curso" : "terminada"}</b> · ${bf.nuevas} nuevas · ` +
      Object.entries(bf.fuentes).map(([k, v]) => `${esc(k)}: ${esc(v)}`).join(" · ") + "</p>";
  }
  if (!d.opciones.length) {
    html += `<p class="cons-vacio">No hay opciones activas que coincidan (${d.coincidencias_totales} en el historial, ninguna verificada como activa). Probá "Buscar también en las fuentes" o ampliá zona/presupuesto.</p>`;
  } else {
    html += '<ol class="opc-lista">' + d.opciones.map(o => `
      <li class="${o.confirmada ? "ok" : "falta"}">
        <div><b>Ref. ${esc(o.ref)}</b> · ${esc(o.tipo || "")} · ${esc(o.zona || "")} · ${esc(o.precio)}
          ${o.dormitorios ? ` · ${o.dormitorios} dorm.` : ""}${o.banos ? ` · ${o.banos} baños` : ""}
          <a href="${esc(o.link || "#")}" target="_blank" rel="noopener">ver ficha</a></div>
        <div class="opc-estado">${o.confirmada
          ? "✓ Confirmada con el captador"
          : `Falta confirmar con el captador (${esc(o.captador_nombre || "sin nombre")})` +
            (o.link_captador ? ` · <a href="${esc(o.link_captador)}" target="_blank" rel="noopener">consultarle por WhatsApp</a>` : " · sin teléfono")}</div>
      </li>`).join("") + "</ol>";
    if (d.faltan_confirmar.length) {
      html += `<p class="msg-error">Antes de mandarle al cliente las Ref. ${esc(d.faltan_confirmar.join(", "))}, confirmá con el captador.</p>`;
    }
    html += `<pre class="cons-msg" id="opc-msg">${esc(d.mensaje_cliente)}</pre>
      <div class="cons-acciones">
        <button type="button" class="btn-sec btn-chico" id="opc-copiar">Copiar mensaje para el cliente</button>
        ${casoAbierto.cliente_wa ? `<a class="btn-descarga" target="_blank" rel="noopener" href="https://wa.me/${esc(normWa(casoAbierto.cliente_wa))}?text=${encodeURIComponent(d.mensaje_cliente)}">Abrir WhatsApp del cliente</a>` : ""}
        <button type="button" class="btn-chico" id="opc-ofrecidas">Marcar como ofrecidas</button>
      </div>`;
  }
  if (d.descartadas_por_inactivas.length) {
    html += `<p class="cons-ayuda">Descartadas al verificar (ya no activas): ${d.descartadas_por_inactivas.map(x => esc(x.ref)).join(", ")}.</p>`;
  }
  div.innerHTML = html;
  const bc = document.getElementById("opc-copiar");
  if (bc) bc.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(d.mensaje_cliente); bc.textContent = "Copiado"; }
    catch (e) { bc.textContent = "No se pudo copiar: seleccioná el texto"; }
  });
  const bo = document.getElementById("opc-ofrecidas");
  if (bo) bo.addEventListener("click", async () => {
    bo.disabled = true;
    try {
      casoAbierto = await segFetch(`/api/casos/${casoAbierto.id}/opciones/ofrecidas`,
        { body: { refs: d.opciones.map(o => o.ref), texto: "Opciones ofrecidas:\n" + d.mensaje_cliente } });
      pintarCaso();
      document.getElementById("opc-resultado").insertAdjacentHTML("afterbegin", '<p class="msg-ok">Registrado en el historial del caso.</p>');
    } catch (e) { bo.disabled = false; alertaSeg(e.message); }
  });
}

function normWa(n) {
  let d = String(n || "").replace(/\D/g, "");
  if (d.startsWith("0")) d = "595" + d.slice(1);
  else if (!d.startsWith("595")) d = "595" + d;
  return d;
}

document.getElementById("btn-opciones").addEventListener("click", buscarOpciones);
document.getElementById("btn-opciones-fuentes").addEventListener("click", async () => {
  const div = document.getElementById("opc-resultado");
  try {
    await guardarBuscaSiCambio();
    await segFetch(`/api/casos/${casoAbierto.id}/opciones/buscar-fuentes`, { body: {} });
    div.innerHTML = '<p class="msg-cargando">Buscando en RE/MAX, Infocasas y Century21... (unos minutos; podés cerrar la ficha, sigue en segundo plano)</p>';
    const id = casoAbierto.id;
    if (pollFuentes) clearInterval(pollFuentes);
    pollFuentes = setInterval(async () => {
      if (!casoAbierto || casoAbierto.id !== id) { clearInterval(pollFuentes); pollFuentes = null; return; }
      try {
        const d = await segFetch(`/api/casos/${id}/opciones`);
        pintarOpciones(d);
        if (!d.busqueda_fuentes || d.busqueda_fuentes.estado !== "buscando") { clearInterval(pollFuentes); pollFuentes = null; }
      } catch (e) {}
    }, 15000);
  } catch (e) { div.innerHTML = `<p class="msg-error">${esc(e.message)}</p>`; }
});
