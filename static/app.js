// Sin build step, sin frameworks -- fetch() + DOM plano.

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("activo"));
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("activo"));
    btn.classList.add("activo");
    document.getElementById("tab-" + btn.dataset.tab).classList.add("activo");
    if (btn.dataset.tab === "historial") cargarHistorial();
    if (btn.dataset.tab === "config") cargarConfig();
    if (btn.dataset.tab === "captacion" && !ultimosContactos.length) cargarCaptacion();
    if (btn.dataset.tab === "seguimiento") cargarSeguimiento();
    if (btn.dataset.tab === "bandeja") cargarBandeja();
  });
});

function fmtGs(n) {
  if (n == null) return "-";
  return "Gs. " + Number(n).toLocaleString("es-PY").replace(/,/g, ".");
}

// ---------- Barrido ----------
let ultimasCandidatas = [];
let seleccionIds = new Set();
let ordenActual = { key: null, asc: true };
let ultimaVistaRenderizada = [];
let cambioActual = 5880;

fetch("/api/config").then(r => r.json()).then(cfg => {
  if (cfg && cfg.cambio) cambioActual = parseFloat(cfg.cambio);
}).catch(() => {});

// Tildar/destildar todas las zonas de un grupo al tocar el checkbox del grupo.
function syncGrupoZona(grupo) {
  const todasDelGrupo = [...document.querySelectorAll(`input[name="zona"][data-grupo="${grupo}"]`)];
  const chkGrupo = document.querySelector(`.chk-grupo-zona[data-grupo="${grupo}"]`);
  if (chkGrupo) chkGrupo.checked = todasDelGrupo.every(t => t.checked);
}
function barriosDe(zona) {
  return [...document.querySelectorAll(`input[name="barrio"][data-zona="${zona}"]`)];
}
function limpiarBarrios(zona) {
  barriosDe(zona).forEach(b => b.checked = false);
  contarBarrios(zona);
}
function contarBarrios(zona) {
  const n = barriosDe(zona).filter(b => b.checked).length;
  const span = document.querySelector(`.barrios-contador[data-zona="${zona}"]`);
  if (span) span.textContent = n ? `(${n} tildado${n === 1 ? "" : "s"})` : "";
}
document.querySelectorAll(".chk-grupo-zona").forEach(chk => {
  chk.addEventListener("change", () => {
    document.querySelectorAll(`.zonas-del-grupo[data-grupo="${chk.dataset.grupo}"] input[name="zona"]`)
      .forEach(z => { z.checked = chk.checked; limpiarBarrios(z.value); });
  });
});
document.querySelectorAll('input[name="zona"]').forEach(z => {
  z.addEventListener("change", () => {
    // Zona entera tildada = toda la zona: los barrios sueltos sobran.
    if (z.checked) limpiarBarrios(z.value);
    syncGrupoZona(z.dataset.grupo);
  });
});
// Barrios: tildar uno restringe la búsqueda a los barrios tildados (destilda la zona entera).
document.querySelectorAll('input[name="barrio"]').forEach(b => {
  b.addEventListener("change", () => {
    if (b.checked) {
      const chkZona = document.querySelector(`input[name="zona"][value="${b.dataset.zona}"]`);
      if (chkZona) chkZona.checked = false;
      syncGrupoZona(b.dataset.grupo);
    }
    contarBarrios(b.dataset.zona);
  });
});
document.querySelectorAll(".barrios-limpiar").forEach(btn => {
  btn.addEventListener("click", () => limpiarBarrios(btn.dataset.zona));
});
document.querySelectorAll(".barrios-buscar").forEach(inp => {
  inp.addEventListener("input", () => {
    const sinAcentos = t => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
    const q = sinAcentos(inp.value).trim();
    barriosDe(inp.dataset.zona).forEach(b => {
      const txt = sinAcentos(b.parentElement.textContent);
      b.parentElement.style.display = !q || txt.includes(q) ? "" : "none";
    });
  });
  inp.addEventListener("keydown", ev => { if (ev.key === "Enter") ev.preventDefault(); });
});

// "Todos" los tipos de propiedad.
document.getElementById("chk-todos-tipos").addEventListener("change", (ev) => {
  document.querySelectorAll('input[name="tipo"]').forEach(t => t.checked = ev.target.checked);
});
document.querySelectorAll('input[name="tipo"]').forEach(t => {
  t.addEventListener("change", () => {
    const todos = [...document.querySelectorAll('input[name="tipo"]')];
    document.getElementById("chk-todos-tipos").checked = todos.every(x => x.checked);
  });
});

document.getElementById("form-barrido").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const fuentes = [...document.querySelectorAll('input[name="fuente"]:checked')].map(i => i.value);
  const operacion = document.querySelector('input[name="operacion"]:checked').value;
  // Zonas enteras + barrios sueltos ("asuncion:villa_morra") en la misma lista.
  const zonas = [...document.querySelectorAll('input[name="zona"]:checked, input[name="barrio"]:checked')].map(i => i.value);
  const tipos = [...document.querySelectorAll('input[name="tipo"]:checked')].map(i => i.value);
  const cantidad = parseInt(document.getElementById("cantidad").value, 10);
  const solo_nuevas_sin_ver = document.getElementById("chk-solo-nuevas").checked;
  const moneda_precio = document.getElementById("moneda-precio").value;
  const precioMinVal = document.getElementById("precio-min").value;
  const precioMaxVal = document.getElementById("precio-max").value;
  const precio_min = precioMinVal !== "" ? parseFloat(precioMinVal) : null;
  const precio_max = precioMaxVal !== "" ? parseFloat(precioMaxVal) : null;
  const enteroONull = id => {
    const v = document.getElementById(id).value;
    return v !== "" ? parseInt(v, 10) : null;
  };
  const dorm_min = enteroONull("dorm-min");
  const dorm_max = enteroONull("dorm-max");
  const banos_min = enteroONull("banos-min");
  const banos_max = enteroONull("banos-max");

  const estadoDiv = document.getElementById("estado-barrido");
  const erroresDiv = document.getElementById("errores-barrido");
  erroresDiv.innerHTML = "";
  estadoDiv.innerHTML = '<p class="msg-cargando">Buscando candidatas, puede tardar unos segundos...</p>';
  document.getElementById("btn-buscar").disabled = true;
  document.getElementById("resultado-barrido").style.display = "none";

  try {
    const resp = await fetch("/api/barrido", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        fuentes, operacion, zonas, tipos, cantidad, solo_nuevas_sin_ver,
        moneda_precio, precio_min, precio_max,
        dorm_min, dorm_max, banos_min, banos_max,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      estadoDiv.innerHTML = `<p class="msg-error">${data.error || "Error desconocido"}</p>`;
      return;
    }
    estadoDiv.innerHTML = `<p class="msg-ok">${data.total_encontradas} candidatas (de ${data.total_visto} revisadas).</p>`;
    const desc = Object.entries(data.descartes || {});
    if (desc.length) {
      estadoDiv.innerHTML += `<p class="msg-nota">Descartadas: ${desc.map(([k, v]) => `${k} (${v})`).join(" · ")}</p>`;
    }
    if (data.errores && data.errores.length) {
      erroresDiv.innerHTML = data.errores.map(e =>
        `<p class="msg-error">${e.fuente}: ${e.mensaje}</p>`).join("");
    }
    ultimasCandidatas = data.candidatas;
    seleccionIds = new Set(data.candidatas.map(c => c.id));
    ordenActual = { key: null, asc: true };
    document.querySelectorAll("#tabla-candidatas thead th").forEach(h => h.classList.remove("asc", "desc"));
    poblarFiltrosResultado();
    renderTabla();
    document.getElementById("input-lote").value = data.lote_sugerido;
    document.getElementById("resultado-barrido").style.display = data.candidatas.length ? "block" : "none";
  } catch (e) {
    estadoDiv.innerHTML = `<p class="msg-error">Fallo de red: ${e}</p>`;
  } finally {
    document.getElementById("btn-buscar").disabled = false;
  }
});

function pintarCandidatas(candidatas) {
  const tbody = document.querySelector("#tabla-candidatas tbody");
  tbody.innerHTML = "";
  candidatas.forEach(c => {
    const tr = document.createElement("tr");
    if (c.nota_precio || c.excede_tope) tr.classList.add("nota");
    const notaTope = c.excede_tope
      ? ` ⚠️ EXCEDE 9 DÍGITOS: cargar ${fmtGs(c.campo_marketplace)} en el formulario, el total real va en el texto`
      : "";
    const notas = [c.nota_precio, notaTope].filter(Boolean).join(" | ");
    const precioCelda = notas
      ? `${fmtGs(c.precio_gs)}<br><small class="aviso-precio" title="${notas.replace(/"/g, '&quot;')}">${notas}</small>`
      : fmtGs(c.precio_gs);
    const tel = c.link_whatsapp_captador
      ? `<a href="${c.link_whatsapp_captador}" target="_blank" title="Escribir al captador por WhatsApp">${c.tel_captador}</a>`
      : (c.tel_captador || celdaCargarTel(c));
    tr.innerHTML = `
      <td><input type="checkbox" class="chk-cand" data-id="${c.id}" ${seleccionIds.has(c.id) ? "checked" : ""}></td>
      <td>${c.fuente}</td>
      <td>${c.id_externo}</td>
      <td>${c.tipo || ""}</td>
      <td>${c.zona || ""}</td>
      <td>${precioCelda}</td>
      <td>${c.dormitorios ?? "-"}d / ${c.banos ?? "-"}b</td>
      <td>${c.fotos_count}</td>
      <td>${tel}</td>
      <td>${c.link ? `<a href="${c.link}" target="_blank">ver</a>` : ""}</td>
    `;
    tbody.appendChild(tr);
  });
}

// ---------- Teléfono del captador cargado a mano (Clasipar lo oculta tras un botón) ----------
function celdaCargarTel(p) {
  const ver = p.link ? `<a href="${p.link}" target="_blank" title="Abrí la ficha, tocá 'Mostrar datos de contacto' y pegá el número acá">ver tel.</a>` : "";
  return `${ver} <input type="text" class="input-tel" data-id="${p.id}" placeholder="pegar tel." size="11">`;
}

async function guardarTelManual(input) {
  const id = parseInt(input.dataset.id, 10);
  const valor = input.value.trim();
  if (!valor) return;
  const resp = await fetch(`/api/propiedades/${id}/telefono`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ telefono: valor }),
  });
  const data = await resp.json();
  if (!resp.ok) {
    input.style.borderColor = "red";
    input.title = data.error || "No se pudo guardar";
    return;
  }
  // Actualiza la fila en memoria en ambas tablas y repinta: queda el link directo a WhatsApp.
  [ultimasCandidatas, ultimoHistorial].forEach(lista => {
    const fila = lista.find(x => x.id === id);
    if (fila) Object.assign(fila, data);
  });
  if (input.closest("#tabla-candidatas")) renderTabla();
  else pintarHistorial(ultimoHistorial);
}

document.addEventListener("change", (ev) => {
  if (ev.target.classList && ev.target.classList.contains("input-tel")) guardarTelManual(ev.target);
});
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && ev.target.classList && ev.target.classList.contains("input-tel")) {
    ev.preventDefault();
    ev.target.blur();  // dispara "change"
  }
});

// Delegación: un solo listener para todos los checkboxes de fila, sobrevive a los re-renders.
document.querySelector("#tabla-candidatas tbody").addEventListener("change", (ev) => {
  if (!ev.target.classList.contains("chk-cand")) return;
  const id = parseInt(ev.target.dataset.id, 10);
  if (ev.target.checked) seleccionIds.add(id);
  else seleccionIds.delete(id);
});

document.getElementById("chk-todas").addEventListener("change", (ev) => {
  seleccionIds = ev.target.checked ? new Set(ultimasCandidatas.map(c => c.id)) : new Set();
  renderTabla();
});

// ---------- Filtro de resultados (no solo ordenar -- recortar un listado grande a lo que importa) ----------
function poblarFiltrosResultado() {
  const zonas = [...new Set(ultimasCandidatas.map(c => c.zona).filter(Boolean))].sort((a, b) => a.localeCompare(b, "es"));
  const tipos = [...new Set(ultimasCandidatas.map(c => c.tipo).filter(Boolean))].sort((a, b) => a.localeCompare(b, "es"));
  const selZona = document.getElementById("fr-zona");
  const selTipo = document.getElementById("fr-tipo");
  selZona.innerHTML = '<option value="">Todas</option>' + zonas.map(z => `<option value="${z}">${z}</option>`).join("");
  selTipo.innerHTML = '<option value="">Todos</option>' + tipos.map(t => `<option value="${t}">${t}</option>`).join("");
  document.getElementById("fr-precio-min").value = "";
  document.getElementById("fr-precio-max").value = "";
  document.getElementById("fr-moneda").value = "PYG";
}

function candidatasFiltradas() {
  const zona = document.getElementById("fr-zona").value;
  const tipo = document.getElementById("fr-tipo").value;
  const moneda = document.getElementById("fr-moneda").value;
  const minVal = document.getElementById("fr-precio-min").value;
  const maxVal = document.getElementById("fr-precio-max").value;
  const factor = moneda === "USD" ? cambioActual : 1;
  const min = minVal !== "" ? parseFloat(minVal) * factor : null;
  const max = maxVal !== "" ? parseFloat(maxVal) * factor : null;
  return ultimasCandidatas.filter(c => {
    if (zona && c.zona !== zona) return false;
    if (tipo && c.tipo !== tipo) return false;
    if (min != null && c.precio_gs < min) return false;
    if (max != null && c.precio_gs > max) return false;
    return true;
  });
}

function renderTabla() {
  let lista = candidatasFiltradas();
  if (ordenActual.key) {
    lista = [...lista].sort((a, b) => {
      const r = compararValores(a[ordenActual.key], b[ordenActual.key]);
      return ordenActual.asc ? r : -r;
    });
  }
  ultimaVistaRenderizada = lista;
  pintarCandidatas(lista);
  document.getElementById("fr-contador").textContent = `Mostrando ${lista.length} de ${ultimasCandidatas.length}`;
}

document.getElementById("fr-zona").addEventListener("change", renderTabla);
document.getElementById("fr-tipo").addEventListener("change", renderTabla);
document.getElementById("fr-moneda").addEventListener("change", renderTabla);
document.getElementById("fr-precio-min").addEventListener("input", renderTabla);
document.getElementById("fr-precio-max").addEventListener("input", renderTabla);
document.getElementById("fr-limpiar").addEventListener("click", () => {
  document.getElementById("fr-zona").value = "";
  document.getElementById("fr-tipo").value = "";
  document.getElementById("fr-moneda").value = "PYG";
  document.getElementById("fr-precio-min").value = "";
  document.getElementById("fr-precio-max").value = "";
  renderTabla();
});

document.getElementById("btn-tildar-visibles").addEventListener("click", () => {
  ultimaVistaRenderizada.forEach(c => seleccionIds.add(c.id));
  renderTabla();
});
document.getElementById("btn-destildar-visibles").addEventListener("click", () => {
  ultimaVistaRenderizada.forEach(c => seleccionIds.delete(c.id));
  renderTabla();
});
document.getElementById("btn-tildar-solo-visibles").addEventListener("click", () => {
  seleccionIds = new Set(ultimaVistaRenderizada.map(c => c.id));
  renderTabla();
});

// Vendedor del lote: se recuerda en este navegador; si no hay nada guardado, arranca con Config.
const inpFirma = document.getElementById("input-vendedor-firma");
const inpTel = document.getElementById("input-vendedor-tel");
let cfgVendedor = { firma: "", wa: "" };
function leerLocal(clave) { try { return localStorage.getItem(clave); } catch (e) { return null; } }
function guardarLocal(clave, valor) { try { localStorage.setItem(clave, valor); } catch (e) {} }
fetch("/api/config").then(r => r.json()).then(cfg => {
  cfgVendedor = { firma: cfg.firma || "", wa: cfg.wa || "" };
  inpFirma.value = leerLocal("vendedor_firma") ?? cfgVendedor.firma;
  inpTel.value = leerLocal("vendedor_tel") ?? cfgVendedor.wa;
});
inpFirma.addEventListener("input", () => guardarLocal("vendedor_firma", inpFirma.value));
inpTel.addEventListener("input", () => guardarLocal("vendedor_tel", inpTel.value));
document.getElementById("btn-vendedor-default").addEventListener("click", () => {
  inpFirma.value = cfgVendedor.firma;
  inpTel.value = cfgVendedor.wa;
  guardarLocal("vendedor_firma", inpFirma.value);
  guardarLocal("vendedor_tel", inpTel.value);
});

document.getElementById("btn-generar").addEventListener("click", async () => {
  const ids = [...document.querySelectorAll(".chk-cand:checked")].map(c => parseInt(c.dataset.id, 10));
  const lote = document.getElementById("input-lote").value.trim();
  const vendedor = { firma: inpFirma.value.trim(), wa: inpTel.value.trim() };
  const resDiv = document.getElementById("resultado-generar");
  if (!ids.length) {
    resDiv.innerHTML = '<p class="msg-error">Elegí al menos una candidata.</p>';
    return;
  }
  resDiv.innerHTML = '<p class="msg-cargando">Generando carpetas y bajando fotos...</p>';
  document.getElementById("btn-generar").disabled = true;
  try {
    const resp = await fetch("/api/generar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, lote, vendedor, forzar: document.getElementById("chk-forzar").checked }),
    });
    const data = await resp.json();
    let html = `<p class="msg-ok">Lote "${data.lote}": ${data.generadas.length} carpetas generadas` +
      (data.vendedor ? ` a nombre de ${data.vendedor.firma} (${data.vendedor.wa})` : "") + `.</p>`;
    if (data.generadas.length) {
      html += `<p><a class="btn-descarga" href="/api/lote/${encodeURIComponent(data.lote)}.zip">⬇ Descargar lote "${data.lote}" (ZIP)</a></p>`;
    }
    html += "<ul>" + data.generadas.map(g => {
      const aviso = g.excede_tope
        ? ` ⚠️ cargar ${fmtGs(g.campo_marketplace)} en el campo precio del formulario (precio real en el texto)`
        : "";
      return `<li>${g.id_externo} → ${g.carpeta} (${g.fotos_bajadas} fotos)${aviso}</li>`;
    }).join("") + "</ul>";
    if (data.errores && data.errores.length) {
      html += data.errores.map(e => `<p class="msg-error">${e.id}: ${e.motivo}</p>`).join("");
    }
    resDiv.innerHTML = html;
  } catch (e) {
    resDiv.innerHTML = `<p class="msg-error">Fallo de red: ${e}</p>`;
  } finally {
    document.getElementById("btn-generar").disabled = false;
  }
});

// ---------- Historial ----------
let ultimoHistorial = [];

async function cargarHistorial() {
  const estado = document.getElementById("f-estado").value;
  const fuente = document.getElementById("f-fuente").value;
  const lote = document.getElementById("f-lote").value.trim();
  const idExterno = document.getElementById("f-id").value.trim();
  const params = new URLSearchParams();
  if (estado) params.set("estado", estado);
  if (fuente) params.set("fuente", fuente);
  if (lote) params.set("lote", lote);
  if (idExterno) params.set("id_externo", idExterno);
  const zonaHist = document.getElementById("f-zona").value.trim();
  if (zonaHist) params.set("zona", zonaHist);
  [["f-dorm-min", "dorm_min"], ["f-dorm-max", "dorm_max"], ["f-banos-min", "banos_min"], ["f-banos-max", "banos_max"]]
    .forEach(([id, clave]) => {
      const v = document.getElementById(id).value;
      if (v !== "") params.set(clave, v);
    });
  const resp = await fetch("/api/historial?" + params.toString());
  const filas = await resp.json();
  ultimoHistorial = filas;
  pintarHistorial(filas);
}

// ---------- Logo chico de cada fuente (mismos dibujos que las fichas de Barrido) ----------
const GLOBO = "M12 1C6.2 1 2 5.3 2 10.6c0 4.6 4.2 8.3 7.3 10.6h5.4C17.8 18.9 22 15.2 22 10.6 22 5.3 17.8 1 12 1z";
const LOGOS_FUENTE = {
  century21: { nombre: "Century 21", clase: "c21", html: "C21" },
  remax: { nombre: "RE/MAX", clase: "remax", html:
    `<svg viewBox="0 0 24 28" width="15" height="18" aria-hidden="true"><defs><clipPath id="globo-mini"><path d="${GLOBO}"/></clipPath></defs>` +
    `<g clip-path="url(#globo-mini)"><rect width="24" height="8.4" fill="#d6262e"/><rect y="8.4" width="24" height="4.6" fill="#fff"/><rect y="13" width="24" height="9" fill="#1f4fa3"/></g>` +
    `<path d="${GLOBO}" fill="none" stroke="rgba(0,0,0,.18)" stroke-width=".8"/><path d="M9.6 21.4l.9 2.6M14.4 21.4l-.9 2.6" stroke="#6b5a45" stroke-width=".9"/><rect x="9.9" y="23.8" width="4.2" height="3.2" rx=".7" fill="#8a6a45"/></svg>` },
  infocasas: { nombre: "Infocasas", clase: "infocasas", html:
    `<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true" fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 11 12 4l8.5 7" stroke-width="2.2"/><path d="M5.8 9.6V19.5h12.4V9.6" stroke-width="2"/><circle cx="11.4" cy="13.6" r="2.6" stroke-width="1.8"/><path d="M13.3 15.5l2.2 2.2" stroke-width="2"/></svg>` },
  clasipar: { nombre: "Clasipar", clase: "clasipar", html: "CP" },
};
function celdaFuente(fuente) {
  const f = LOGOS_FUENTE[fuente];
  if (!f) return fuente || "";
  return `<span class="fuente-celda" title="${f.nombre}"><span class="logo-mini logo-mini--${f.clase}">${f.html}</span>${f.nombre}</span>`;
}

function pintarHistorial(filas) {
  const tbody = document.querySelector("#tabla-historial tbody");
  const n = filas.length;
  document.getElementById("hist-contador").textContent = `${n.toLocaleString("es-PY")} ${n === 1 ? "propiedad" : "propiedades"}`;
  tbody.innerHTML = "";
  filas.forEach(p => {
    const tr = document.createElement("tr");
    const captador = p.link_whatsapp_captador
      ? `<a href="${p.link_whatsapp_captador}" target="_blank" title="Escribir al captador por WhatsApp">${p.captador_nombre || p.tel_captador}</a>`
      : (p.tel_captador ? (p.captador_nombre || p.tel_captador)
         : `${p.captador_nombre || ""} ${celdaCargarTel(p)}`);
    const publicacion = p.link ? `<a href="${p.link}" target="_blank">ver</a>` : "-";
    tr.innerHTML = `
      <td>${celdaFuente(p.fuente)}</td><td>${p.id_externo}</td><td>${p.tipo || ""}</td><td>${p.zona || ""}</td>
      <td>${fmtGs(p.precio_gs)}</td>
      <td>${p.dormitorios != null && p.dormitorios >= 0 ? p.dormitorios : "-"}d / ${p.banos ?? "-"}b</td>
      <td>${p.lote || ""}</td><td>${p.estado}</td>
      <td>${(p.actualizado || "").slice(0, 16).replace("T", " ")}</td>
      <td>${captador}</td>
      <td>${publicacion}</td>
    `;
    tbody.appendChild(tr);
  });
}
document.getElementById("btn-filtrar-historial").addEventListener("click", cargarHistorial);
// Los desplegables filtran solos al elegir una opción, sin apretar "Filtrar".
["f-fuente", "f-estado", "f-zona"].forEach(id => document.getElementById(id).addEventListener("change", cargarHistorial));
["f-lote", "f-id", "f-dorm-min", "f-dorm-max", "f-banos-min", "f-banos-max"].forEach(id => {
  document.getElementById(id).addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") cargarHistorial();
  });
});

// ---------- Config ----------
async function cargarConfig() {
  const resp = await fetch("/api/config");
  const cfg = await resp.json();
  if (cfg && cfg.cambio) cambioActual = parseFloat(cfg.cambio);
  const form = document.getElementById("form-config");
  Object.entries(cfg).forEach(([k, v]) => {
    const input = form.elements[k];
    if (input) input.value = v;
  });
}

document.getElementById("form-config").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const cambios = {};
  ["wa", "firma", "cambio", "min_fotos", "max_fotos", "tope_digitos_gs", "rango_min_mult", "rango_max_mult",
   "google_maps_key", "msg_captacion", "tope_captadores_dia", "msg_consulta_captador"].forEach(k => {
    cambios[k] = form.elements[k].value;
  });
  const resp = await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cambios),
  });
  const nuevaCfg = await resp.json();
  if (nuevaCfg && nuevaCfg.cambio) cambioActual = parseFloat(nuevaCfg.cambio);
  document.getElementById("estado-config").innerHTML = '<p class="msg-ok">Guardado.</p>';
});

// ---------- Captación (Google Maps) ----------
let ultimosContactos = [];

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function paramsFiltroCaptacion() {
  const params = new URLSearchParams();
  const estado = document.getElementById("cap-f-estado").value;
  const rubro = document.getElementById("cap-f-rubro").value.trim();
  const zona = document.getElementById("cap-f-zona").value.trim();
  if (estado) params.set("estado", estado);
  if (rubro) params.set("rubro", rubro);
  if (zona) params.set("zona", zona);
  return params;
}

async function cargarCaptacion() {
  const resp = await fetch("/api/captacion?" + paramsFiltroCaptacion().toString());
  ultimosContactos = await resp.json();
  pintarCaptacion(ultimosContactos);
}

function pintarCaptacion(filas) {
  const tbody = document.querySelector("#tabla-captacion tbody");
  tbody.innerHTML = "";
  filas.forEach(c => {
    const tr = document.createElement("tr");
    if (c.ya_estaba === false) tr.classList.add("nota");  // resalta los recién encontrados
    const tel = c.link_whatsapp
      ? `<a href="${esc(c.link_whatsapp)}" target="_blank" title="Abrir WhatsApp con el mensaje de captación">${esc(c.telefono)}</a>`
      : (c.telefono ? `${esc(c.telefono)} <small title="Parece fijo: llamar, no WhatsApp">☎</small>` : "-");
    const web = c.web ? `<a href="${esc(c.web)}" target="_blank">web</a>` : "-";
    const rating = c.rating != null ? `${c.rating} ⭐ (${c.resenas ?? 0})` : "-";
    tr.innerHTML = `
      <td>${esc(c.nombre)}</td><td>${esc(c.rubro)}</td><td>${esc(c.zona)}</td>
      <td><small>${esc(c.direccion)}</small></td><td>${tel}</td><td>${web}</td><td>${rating}</td>
      <td>${c.maps_url ? `<a href="${esc(c.maps_url)}" target="_blank">ver</a>` : "-"}</td>
      <td>${esc(c.estado)}</td>
      <td><input type="text" class="cap-nota" data-id="${c.id}" value="${esc(c.nota)}" placeholder="nota..."></td>
      <td>
        <button class="btn-cap-estado" data-id="${c.id}" data-estado="contactado">Contactado</button>
        <button class="btn-cap-estado" data-id="${c.id}" data-estado="interesado">Interesado</button>
        <button class="btn-cap-estado" data-id="${c.id}" data-estado="descartado">Descartado</button>
      </td>
    `;
    tbody.appendChild(tr);
  });
  document.getElementById("cap-contador").textContent = `${filas.length} contactos`;
}

async function actualizarContacto(id, cambios) {
  await fetch(`/api/captacion/${id}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cambios),
  });
}

// Delegación: sobrevive a los re-renders de la tabla.
document.querySelector("#tabla-captacion tbody").addEventListener("click", async (ev) => {
  const btn = ev.target.closest(".btn-cap-estado");
  if (!btn) return;
  const id = parseInt(btn.dataset.id, 10);
  await actualizarContacto(id, { estado: btn.dataset.estado });
  const c = ultimosContactos.find(x => x.id === id);
  if (c) c.estado = btn.dataset.estado;
  pintarCaptacion(ultimosContactos);
});
document.querySelector("#tabla-captacion tbody").addEventListener("change", async (ev) => {
  if (!ev.target.classList.contains("cap-nota")) return;
  const id = parseInt(ev.target.dataset.id, 10);
  await actualizarContacto(id, { nota: ev.target.value });
  const c = ultimosContactos.find(x => x.id === id);
  if (c) c.nota = ev.target.value;
});

document.getElementById("form-captacion").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const rubro = document.getElementById("cap-rubro").value.trim();
  const zonas = [...document.querySelectorAll('input[name="cap-zona"]:checked')].map(i => i.value);
  const por_zona = parseInt(document.getElementById("cap-por-zona").value, 10);
  const estadoDiv = document.getElementById("estado-captacion");
  estadoDiv.innerHTML = `<p class="msg-cargando">Buscando "${esc(rubro)}" en ${zonas.length} zona(s) de Google Maps...</p>`;
  document.getElementById("btn-captacion").disabled = true;
  try {
    const resp = await fetch("/api/captacion/buscar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rubro, zonas, por_zona }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      estadoDiv.innerHTML = `<p class="msg-error">${esc(data.error || "Error desconocido")}</p>`;
      return;
    }
    let html = `<p class="msg-ok">${data.contactos.length} contactos (${data.nuevos} nuevos, resaltados). Ya quedaron guardados.</p>`;
    html += (data.errores || []).map(e => `<p class="msg-error">${esc(e.zona)}: ${esc(e.mensaje)}</p>`).join("");
    estadoDiv.innerHTML = html;
    ultimosContactos = data.contactos;
    pintarCaptacion(ultimosContactos);
  } catch (e) {
    estadoDiv.innerHTML = `<p class="msg-error">Fallo de red: ${esc(e)}</p>`;
  } finally {
    document.getElementById("btn-captacion").disabled = false;
  }
});

document.getElementById("btn-cap-filtrar").addEventListener("click", cargarCaptacion);
document.getElementById("btn-cap-csv").addEventListener("click", () => {
  window.location.href = "/api/captacion.csv?" + paramsFiltroCaptacion().toString();
});
["cap-f-rubro", "cap-f-zona"].forEach(id => {
  document.getElementById(id).addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") cargarCaptacion();
  });
});

// ---------- Orden de columnas (clic en encabezado) ----------
function compararValores(a, b) {
  if (a == null) a = "";
  if (b == null) b = "";
  const na = parseFloat(a), nb = parseFloat(b);
  const esNumA = typeof a === "number" || (String(a).trim() !== "" && !isNaN(na));
  const esNumB = typeof b === "number" || (String(b).trim() !== "" && !isNaN(nb));
  if (esNumA && esNumB) return na - nb;
  return String(a).localeCompare(String(b), "es", { sensitivity: "base" });
}

function activarOrdenamiento(tablaId, obtenerDatos, pintarFn) {
  const tabla = document.getElementById(tablaId);
  const estado = { key: null, asc: true };
  tabla.querySelectorAll("thead th[data-key]").forEach(th => {
    th.addEventListener("click", () => {
      const key = th.dataset.key;
      estado.asc = (estado.key === key) ? !estado.asc : true;
      estado.key = key;
      tabla.querySelectorAll("thead th").forEach(h => h.classList.remove("asc", "desc"));
      th.classList.add(estado.asc ? "asc" : "desc");
      const datos = [...obtenerDatos()].sort((a, b) => {
        const r = compararValores(a[key], b[key]);
        return estado.asc ? r : -r;
      });
      pintarFn(datos);
    });
  });
}

// La tabla de candidatas usa su propio manejo de orden (vía ordenActual + renderTabla) porque
// el click en encabezado tiene que ordenar sobre lo ya filtrado, no sobre la lista completa.
document.querySelectorAll('#tabla-candidatas thead th[data-key]').forEach(th => {
  th.addEventListener("click", () => {
    const key = th.dataset.key;
    ordenActual.asc = (ordenActual.key === key) ? !ordenActual.asc : true;
    ordenActual.key = key;
    document.querySelectorAll("#tabla-candidatas thead th").forEach(h => h.classList.remove("asc", "desc"));
    th.classList.add(ordenActual.asc ? "asc" : "desc");
    renderTabla();
  });
});

activarOrdenamiento("tabla-historial", () => ultimoHistorial, pintarHistorial);
activarOrdenamiento("tabla-captacion", () => ultimosContactos, pintarCaptacion);

// ---------- Buscador global por Ref./ID ----------
document.getElementById("form-buscar-ref").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const valor = document.getElementById("input-buscar-ref").value.trim();
  if (!valor) return;
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("activo"));
  document.querySelectorAll(".tab").forEach(t => t.classList.remove("activo"));
  document.querySelector('.tab-btn[data-tab="historial"]').classList.add("activo");
  document.getElementById("tab-historial").classList.add("activo");
  document.getElementById("f-id").value = valor;
  document.getElementById("f-estado").value = "";
  document.getElementById("f-fuente").value = "";
  ["f-lote", "f-zona", "f-dorm-min", "f-dorm-max", "f-banos-min", "f-banos-max"]
    .forEach(id => document.getElementById(id).value = "");
  cargarHistorial();
});

// ---------- Tema claro/oscuro ----------
function aplicarTema(tema) {
  document.documentElement.setAttribute("data-theme", tema);
  document.getElementById("btn-tema").textContent = tema === "claro" ? "☀️" : "🌙";
  try { localStorage.setItem("tema", tema); } catch (e) {}
}

document.getElementById("btn-tema").addEventListener("click", () => {
  const actual = document.documentElement.getAttribute("data-theme") || "oscuro";
  aplicarTema(actual === "claro" ? "oscuro" : "claro");
});

(function initTema() {
  let guardado = null;
  try { guardado = localStorage.getItem("tema"); } catch (e) {}
  aplicarTema(guardado || "claro");
})();
