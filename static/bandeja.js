// ---------- Bandeja (15/11/2026) ----------
// Vista tipo chat de todas las conversaciones de los casos. Los mensajes los copia el barrido
// (lead-sweep) desde Messenger/WhatsApp; lo que se escribe acá abre WhatsApp (wa.me) y queda anotado.
// Usa esc() de app.js y segFetch/hace/fmtFecha/normWa/abrirCaso/NOMBRE_QUIEN de seguimiento.js.

let banFilas = [];
let banFiltro = "todos";
let banSel = null;        // id del caso abierto en el chat
let banCaso = null;       // caso completo (con eventos)
let banTimer = null;

const PREFIJO_CAP = "→ Captador: ";

async function cargarBandeja() {
  const todos = document.getElementById("ban-cerrados").checked ? "?todos=1" : "";
  try {
    banFilas = await segFetch("/api/bandeja" + todos);
  } catch (e) {
    document.getElementById("ban-lista").innerHTML = `<li class="ban-vacio">${esc(e.message)}</li>`;
    return;
  }
  pintarListaBandeja();
  badgeBandeja();
  if (banSel) await abrirChat(banSel, true);
  if (!banTimer) banTimer = setInterval(() => {
    if (document.getElementById("tab-bandeja").classList.contains("activo") && !document.getElementById("dlg-caso").open) cargarBandeja();
  }, 60000);
}

function badgeBandeja() {
  const n = banFilas.filter(f => f.pendiente || f.revision).length;
  const b = document.getElementById("badge-ban");
  b.textContent = n;
  b.hidden = !n;
}

function filtrarBandeja() {
  const q = document.getElementById("ban-buscar").value.trim().toLowerCase();
  return banFilas.filter(f => {
    if (banFiltro === "pendiente" && !f.pendiente) return false;
    if (banFiltro === "revision" && !f.revision) return false;
    if (banFiltro === "captador" && !f.con_captador) return false;
    if ((banFiltro === "whatsapp" || banFiltro === "messenger") && f.canal !== banFiltro) return false;
    if (q && ![f.cliente_nombre, f.ref, f.captador_nombre, f.propiedad].some(v => (v || "").toLowerCase().includes(q))) return false;
    return true;
  });
}

function pintarListaBandeja() {
  const filas = filtrarBandeja();
  document.getElementById("ban-contador").textContent =
    `${filas.length} conversaciones · ${banFilas.filter(f => f.pendiente).length} sin responder`;
  const ul = document.getElementById("ban-lista");
  if (!filas.length) { ul.innerHTML = '<li class="ban-vacio">Nada con este filtro.</li>'; return; }
  ul.innerHTML = filas.map(f => {
    const u = f.ultimo;
    const quien = u ? (u.quien === "pablo" || u.quien === "amy" ? "Vos" : NOMBRE_QUIEN[u.quien]) : "";
    return `<li><button type="button" class="ban-item${f.id === banSel ? " sel" : ""}${f.pendiente ? " pend" : ""}" data-ban="${f.id}">
      <span class="ban-item__av ban-av--${f.canal}" aria-hidden="true">${esc((f.cliente_nombre || "?").trim().charAt(0).toUpperCase())}</span>
      <span class="ban-item__cuerpo">
        <span class="ban-item__fila"><b>${esc(f.cliente_nombre)}</b><time>${hace(f.ultima_fecha)}</time></span>
        <span class="ban-item__fila ban-item__ult">${u ? `<em>${esc(quien)}:</em> ${esc(limpiarTexto(u.texto).slice(0, 80))}` : "<em>Sin mensajes</em>"}
          ${f.no_leidos ? `<span class="ban-num" title="${f.pendiente === "captador" ? "Respondió el captador" : "Respondió el cliente"}">${f.no_leidos}</span>` : ""}</span>
        <span class="ban-item__tags">
          <span>${f.canal === "whatsapp" ? "WhatsApp" : f.canal === "messenger" ? "Messenger" : "Otro"}</span>
          ${f.ref ? `<span>Ref. ${esc(f.ref)}</span>` : ""}
          <span>${esc(f.etapa_label)}</span>
          ${f.pendiente === "captador" ? '<span class="t-cap">Cap respondió</span>' : ""}
          ${f.revision ? '<span class="t-rev">Revisar</span>' : ""}
        </span>
      </span>
    </button></li>`;
  }).join("");
}

function limpiarTexto(t) {
  return String(t || "").replace(/^\[[^\]]*\]\s*/, "").replace(/^PENDIENTE REVISI[OÓ]N HUMANA[^:]*:\s*/i, "");
}

async function abrirChat(id, silencioso) {
  banSel = id;
  try {
    banCaso = await segFetch(`/api/casos/${id}`);
  } catch (e) {
    if (!silencioso) document.getElementById("ban-chat").innerHTML = `<p class="msg-error">${esc(e.message)}</p>`;
    return;
  }
  const borrador = document.getElementById("ban-texto")?.value || "";
  const destino = document.querySelector('input[name="ban-destino"]:checked')?.value;
  pintarChat(borrador, destino);
  document.querySelectorAll(".ban-item").forEach(b => b.classList.toggle("sel", +b.dataset.ban === id));
}

function pintarChat(borrador = "", destino) {
  const c = banCaso;
  const waCli = c.cliente_wa ? normWa(c.cliente_wa) : null;
  const waCap = c.captador_wa ? normWa(c.captador_wa) : null;
  destino = destino || (banFilas.find(f => f.id === c.id)?.pendiente === "captador" ? "captador" : "cliente");
  const div = document.getElementById("ban-chat");
  div.innerHTML = `
    <div class="ban-cab">
      <div>
        <h3>${esc(c.cliente_nombre)}</h3>
        <p>${c.ref ? `Ref. ${esc(c.ref)} · ` : ""}${esc((c.propiedad || "").slice(0, 70))}${c.captador_nombre ? ` · Captador: ${esc(c.captador_nombre)}` : ""}</p>
      </div>
      <div class="ban-cab__btns">
        ${waCli ? `<a class="btn-sec btn-chico" href="https://wa.me/${waCli}" target="_blank" rel="noopener">WhatsApp cliente</a>`
                : c.canal === "messenger" ? `<a class="btn-sec btn-chico" href="https://www.facebook.com/messages/" target="_blank" rel="noopener">Messenger</a>` : ""}
        ${waCap ? `<a class="btn-sec btn-chico" href="https://wa.me/${waCap}" target="_blank" rel="noopener">WhatsApp captador</a>` : ""}
        <button type="button" class="btn-chico" id="ban-ficha">Abrir ficha</button>
      </div>
    </div>
    ${c.alerta ? `<p class="aviso-caso aviso-caso--${c.alerta.nivel}">${esc(c.alerta.texto)}</p>` : ""}
    <div class="ban-hilo" id="ban-hilo">${c.eventos.map(burbuja).join("") || '<p class="ban-vacio">Sin mensajes todavía.</p>'}</div>
    <form class="ban-redactar" id="ban-form">
      <div class="ban-destino" role="radiogroup" aria-label="Para quién">
        <label><input type="radio" name="ban-destino" value="cliente"${destino === "cliente" ? " checked" : ""}> Al cliente</label>
        <label><input type="radio" name="ban-destino" value="captador"${destino === "captador" ? " checked" : ""}${c.captador_nombre || waCap ? "" : " disabled"}> Al captador</label>
      </div>
      <textarea id="ban-texto" rows="3" placeholder="Escribí el mensaje..."></textarea>
      <div class="ban-acciones">
        <button type="submit" data-modo="wa">Abrir WhatsApp y anotar</button>
        <button type="submit" class="btn-sec" data-modo="enviado" title="Ya lo mandaste por otro lado (Messenger, llamada)">Anotar como enviado</button>
        <button type="submit" class="btn-sec" data-modo="recibido" title="Pegá lo que te respondieron">Anotar respuesta recibida</button>
        <button type="submit" class="btn-sec" data-modo="nota">Nota interna</button>
      </div>
      <p id="ban-msg" class="ban-msg" role="status"></p>
    </form>`;
  document.getElementById("ban-texto").value = borrador;
  const hilo = document.getElementById("ban-hilo");
  hilo.scrollTop = hilo.scrollHeight;
}

function burbuja(e) {
  if (e.tipo === "etapa") return `<div class="bb bb--etapa">${esc(e.texto)} · ${fmtFecha(e.fecha)}</div>`;
  const nuestro = e.quien === "pablo" || e.quien === "amy";
  const lado = e.tipo === "nota" || e.quien === "sistema" ? "nota" : nuestro ? "yo" : e.quien;
  const quien = e.tipo === "nota" ? `Nota${e.quien === "amy" ? " del barrido" : ""}` : NOMBRE_QUIEN[e.quien] || e.quien;
  return `<div class="bb bb--${lado}${_REV_RE.test(e.texto) ? " bb--rev" : ""}">
    <div class="bb__meta">${esc(quien)} · ${fmtFecha(e.fecha)}</div>
    <div class="bb__texto">${esc(e.texto)}</div>
  </div>`;
}
const _REV_RE = /PENDIENTE REVISI[OÓ]N HUMANA/i;

document.getElementById("ban-lista").addEventListener("click", ev => {
  const b = ev.target.closest("[data-ban]");
  if (b) abrirChat(+b.dataset.ban);
});

document.querySelector(".ban-filtros").addEventListener("click", ev => {
  const b = ev.target.closest("[data-f]");
  if (!b) return;
  banFiltro = b.dataset.f;
  document.querySelectorAll(".ban-f").forEach(x => x.classList.toggle("activo", x === b));
  pintarListaBandeja();
});
document.getElementById("ban-buscar").addEventListener("input", pintarListaBandeja);
document.getElementById("ban-cerrados").addEventListener("change", cargarBandeja);

document.getElementById("ban-chat").addEventListener("click", ev => {
  if (ev.target.id === "ban-ficha" && banCaso) abrirCaso(banCaso.id);
});

document.getElementById("ban-chat").addEventListener("submit", async ev => {
  ev.preventDefault();
  if (!banCaso) return;
  const modo = ev.submitter?.dataset.modo || "wa";
  const msg = document.getElementById("ban-msg");
  const texto = document.getElementById("ban-texto").value.trim();
  if (!texto) { msg.textContent = "Escribí algo primero."; return; }
  const destino = document.querySelector('input[name="ban-destino"]:checked')?.value || "cliente";
  let body;
  if (modo === "nota") body = { quien: "pablo", tipo: "nota", texto };
  else if (modo === "recibido") body = { quien: destino, tipo: "mensaje", texto };
  else body = { quien: "pablo", tipo: "mensaje", texto: destino === "captador" ? PREFIJO_CAP + texto : texto };

  if (modo === "wa") {
    const num = destino === "captador" ? banCaso.captador_wa : banCaso.cliente_wa;
    if (!num) { msg.textContent = `No hay WhatsApp del ${destino}. Cargalo en la ficha o usá "Anotar como enviado".`; return; }
    window.open(`https://wa.me/${normWa(num)}?text=${encodeURIComponent(texto)}`, "_blank", "noopener");
  }
  try {
    banCaso = await segFetch(`/api/casos/${banCaso.id}/eventos`, { body });
    pintarChat("", destino);
    document.getElementById("ban-msg").textContent = modo === "wa" ? "Se abrió WhatsApp con el texto; quedó anotado." : "Anotado.";
    banFilas = await segFetch("/api/bandeja" + (document.getElementById("ban-cerrados").checked ? "?todos=1" : ""));
    pintarListaBandeja();
    badgeBandeja();
  } catch (e) {
    msg.textContent = e.message;
  }
});

document.getElementById("dlg-caso").addEventListener("close", () => {
  if (document.getElementById("tab-bandeja").classList.contains("activo")) cargarBandeja();
});

// badge al abrir la herramienta
segFetch("/api/bandeja").then(f => { banFilas = f; badgeBandeja(); }).catch(() => {});
