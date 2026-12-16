// ============================================================
// CONSULTAS A CAPTADORES (Fase 0, 15/11/2026)
// barrido -> consulta agrupada por captador -> solo lo confirmado se genera
// ============================================================
(function () {
  const $ = (id) => document.getElementById(id);
  const escH = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  async function postJSON(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }

  function irAConsultas() {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("activo"));
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("activo"));
    document.querySelector('.tab-btn[data-tab="consultas"]').classList.add("activo");
    $("tab-consultas").classList.add("activo");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function copiar(texto, btn) {
    try { await navigator.clipboard.writeText(texto); btn.textContent = "Copiado"; }
    catch (e) { btn.textContent = "No se pudo copiar"; }
    setTimeout(() => { btn.textContent = "Copiar mensaje"; }, 1800);
  }

  // ---------- Paso 1: preparar mensajes desde el Barrido ----------
  $("btn-consultar").addEventListener("click", async () => {
    const ids = [...document.querySelectorAll(".chk-cand:checked")].map(c => parseInt(c.dataset.id, 10));
    const res = $("resultado-consultar");
    if (!ids.length) { res.innerHTML = '<p class="msg-error">Tildá al menos una candidata.</p>'; return; }
    res.innerHTML = '<p class="msg-cargando">Agrupando por captador...</p>';
    try {
      const d = await postJSON("/api/consultas/preparar", { ids });
      pintarPreparados(d);
      res.innerHTML = `<p class="msg-ok">${d.grupos.length} mensaje(s) listos en la pestaña Consultas.</p>`;
      irAConsultas();
    } catch (e) {
      res.innerHTML = `<p class="msg-error">${escH(e.message)}</p>`;
    }
  });

  function pintarPreparados(d) {
    const cont = $("cons-preparados");
    let html = `<h3>Mensajes listos para enviar</h3>
      <p class="cons-ayuda">Hoy ya consultaste a ${d.consultados_hoy} de ${d.tope_dia} captadores. Te quedan <b>${d.quedan_hoy}</b>.
      Abrí cada WhatsApp, enviá el mensaje y tocá <b>Marcar enviado</b>.</p>`;
    if (!d.grupos.length) html += '<p class="cons-vacio">No hay mensajes para armar con lo que tildaste.</p>';
    html += '<div class="cons-grupos">' + d.grupos.map((g, i) => `
      <article class="cons-grupo ${g.dentro_del_tope ? "" : "fuera-tope"}" data-i="${i}">
        <header><b>${escH(g.captador_nombre)}</b> <span class="cons-tel">+${escH(g.wa)}</span>
          <span class="cons-chip">${g.ids.length} Ref.</span>
          ${g.dentro_del_tope ? "" : '<span class="cons-chip alerta">Pasa el tope de hoy: dejalo para mañana</span>'}</header>
        <pre class="cons-msg">${escH(g.mensaje)}</pre>
        <div class="cons-acciones">
          <a class="btn-descarga" href="${escH(g.link)}" target="_blank" rel="noopener">Abrir WhatsApp</a>
          <button type="button" class="btn-sec btn-chico" data-copiar="${i}">Copiar mensaje</button>
          <button type="button" class="btn-chico" data-enviado="${i}" ${g.dentro_del_tope ? "" : "disabled"}>Marcar enviado</button>
        </div>
      </article>`).join("") + "</div>";
    if (d.ya_confirmadas.length) {
      html += `<p class="msg-ok">Ya confirmadas hace menos de 7 días (no hace falta consultar): ${d.ya_confirmadas.map(x => escH(x.id_externo)).join(", ")}. Podés generarlas directo.</p>`;
    }
    if (d.sin_telefono.length) {
      html += `<p class="msg-error">Sin teléfono del captador (cargalo en Historial o consultá a mano): ${d.sin_telefono.map(x => `<a href="${escH(x.link)}" target="_blank" rel="noopener">${escH(x.id_externo)}</a>`).join(", ")}</p>`;
    }
    if (d.no_aptas.length) {
      html += `<p class="cons-ayuda">No se consultan (ya están en otro estado): ${d.no_aptas.map(x => `${escH(x.id_externo)} (${escH(x.motivo)})`).join(", ")}</p>`;
    }
    cont.innerHTML = html;
    cont.querySelectorAll("[data-copiar]").forEach(b => b.addEventListener("click", () => copiar(d.grupos[+b.dataset.copiar].mensaje, b)));
    cont.querySelectorAll("[data-enviado]").forEach(b => b.addEventListener("click", async () => {
      const g = d.grupos[+b.dataset.enviado];
      b.disabled = true;
      try {
        await postJSON("/api/consultas/enviada", { ids: g.ids });
        b.closest(".cons-grupo").classList.add("hecho");
        b.textContent = "Enviado ✓";
        cargar();
      } catch (e) { b.disabled = false; alertaEn(cont, e.message); }
    }));
  }

  function alertaEn(cont, msg) {
    const p = document.createElement("p");
    p.className = "msg-error"; p.textContent = msg;
    cont.prepend(p);
  }

  // ---------- Esperando respuesta + confirmadas ----------
  async function cargar() {
    let d;
    try { d = await (await fetch("/api/consultas")).json(); } catch (e) { return; }
    pintarEsperando(d);
    pintarConfirmadas(d);
    const pend = d.consultando.reduce((n, g) => n + g.props.length, 0);
    const badge = $("badge-cons");
    badge.textContent = pend + d.confirmadas.length;
    badge.hidden = !(pend + d.confirmadas.length);
    try {
      const cfg = await (await fetch("/api/config")).json();
      $("cons-tope").textContent = `Tope: ${cfg.tope_captadores_dia || 15} captadores por día (se cambia en Config).`;
    } catch (e) {}
  }

  function pintarEsperando(d) {
    const cont = $("cons-esperando");
    if (!d.consultando.length) { cont.innerHTML = '<p class="cons-vacio">No hay consultas esperando respuesta.</p>'; return; }
    cont.innerHTML = '<div class="cons-grupos">' + d.consultando.map(g => `
      <article class="cons-grupo ${g.vencida ? "vencida" : ""}">
        <header><b>${escH(g.captador_nombre)}</b> <span class="cons-tel">+${escH(g.wa)}</span>
          <span class="cons-chip ${g.vencida ? "alerta" : ""}">${g.horas ?? "?"} h ${g.vencida ? "· sin respuesta, no se publica" : "esperando"}</span>
          <a class="cons-wa" href="https://wa.me/${escH(g.wa)}" target="_blank" rel="noopener">abrir chat</a></header>
        <ul class="cons-refs">${g.props.map(p => `
          <li data-id="${p.id}">
            <span><a href="${escH(p.link)}" target="_blank" rel="noopener">${escH(p.ref)}</a></span>
            <input type="text" class="cons-nota" placeholder="nota (opcional): condiciones, mascotas..." aria-label="Nota de la respuesta">
            <button type="button" class="btn-chico" data-resp="1">Disponible</button>
            <button type="button" class="btn-sec btn-chico" data-resp="0">No disponible</button>
          </li>`).join("")}</ul>
      </article>`).join("") + "</div>";
    cont.querySelectorAll("[data-resp]").forEach(b => b.addEventListener("click", async () => {
      const li = b.closest("li");
      const nota = li.querySelector(".cons-nota").value;
      li.querySelectorAll("button").forEach(x => x.disabled = true);
      try {
        await postJSON(`/api/propiedades/${li.dataset.id}/respuesta`, { disponible: b.dataset.resp === "1", nota });
        cargar();
      } catch (e) {
        li.querySelectorAll("button").forEach(x => x.disabled = false);
        alertaEn(cont, e.message);
      }
    }));
  }

  function pintarConfirmadas(d) {
    const cont = $("cons-confirmadas");
    $("cons-generar-bar").hidden = !d.confirmadas.length;
    if (!d.confirmadas.length) { cont.innerHTML = '<p class="cons-vacio">Todavía no hay confirmadas.</p>'; return; }
    cont.innerHTML = `<div class="tabla-scroll"><table class="cons-tabla"><thead><tr>
        <th><input type="checkbox" id="cons-chk-todas" checked aria-label="Tildar todas"></th>
        <th>Ref.</th><th>Captador</th><th>Confirmada</th><th>Nota</th></tr></thead><tbody>` +
      d.confirmadas.map(p => `<tr class="${p.vencida ? "vencida" : ""}">
        <td><input type="checkbox" class="cons-chk" data-id="${p.id}" ${p.vencida ? "" : "checked"} aria-label="Tildar ${escH(p.id_externo)}"></td>
        <td><a href="${escH(p.link)}" target="_blank" rel="noopener">${escH(p.ref)}</a></td>
        <td>${escH(p.captador_nombre || "-")}</td>
        <td>${p.dias === 0 ? "hoy" : `hace ${p.dias} día(s)`}${p.vencida ? " · vencida, volvé a consultar" : ""}</td>
        <td>${escH(p.respuesta_captador || "")}</td></tr>`).join("") + "</tbody></table></div>";
    $("cons-chk-todas").addEventListener("change", (ev) => cont.querySelectorAll(".cons-chk").forEach(c => c.checked = ev.target.checked));
  }

  $("cons-btn-generar").addEventListener("click", async () => {
    const ids = [...document.querySelectorAll(".cons-chk:checked")].map(c => parseInt(c.dataset.id, 10));
    const res = $("cons-resultado-generar");
    if (!ids.length) { res.innerHTML = '<p class="msg-error">Tildá al menos una confirmada.</p>'; return; }
    const lote = $("cons-lote").value.trim();
    const btn = $("cons-btn-generar");
    btn.disabled = true;
    res.innerHTML = '<p class="msg-cargando">Verificando en la fuente, bajando fotos y armando textos...</p>';
    try {
      const vendedor = { firma: ($("input-vendedor-firma") || {}).value?.trim() || "", wa: ($("input-vendedor-tel") || {}).value?.trim() || "" };
      const data = await postJSON("/api/generar", { ids, lote, vendedor });
      let html = `<p class="msg-ok">Lote "${escH(data.lote)}": ${data.generadas.length} carpetas generadas.</p>`;
      if (data.generadas.length) html += `<p><a class="btn-descarga" href="/api/lote/${encodeURIComponent(data.lote)}.zip">Descargar lote "${escH(data.lote)}" (ZIP)</a></p>`;
      html += (data.errores || []).map(e => `<p class="msg-error">${escH(e.id_externo || e.id)}: ${escH(e.motivo)}</p>`).join("");
      res.innerHTML = html;
      cargar();
    } catch (e) {
      res.innerHTML = `<p class="msg-error">${escH(e.message)}</p>`;
    } finally { btn.disabled = false; }
  });

  // nombre de lote sugerido = el mismo que propone el Barrido
  const loteBarrido = $("input-lote");
  document.querySelector('.tab-btn[data-tab="consultas"]').addEventListener("click", () => {
    if (!$("cons-lote").value && loteBarrido && loteBarrido.value) $("cons-lote").value = loteBarrido.value;
    cargar();
  });
  cargar();
})();

// ---------- Re-verificación diaria (Historial) ----------
(function () {
  const btn = document.getElementById("btn-reverificar");
  const span = document.getElementById("reverif-estado");
  if (!btn) return;
  let timer = null;
  function texto(d) {
    if (d.estado === "corriendo") return `Verificando en las fuentes: ${d.revisadas || 0} de ${d.total || "?"}...`;
    if (d.estado === "listo") return `Última: ${d.fin || d.ultima} · ${d.descartadas} ya no activas, ${d.cambiaron} con datos distintos` + (d.archivo ? ` · lista en ${d.archivo}` : "");
    if (d.estado === "error") return `Error: ${d.error}`;
    return d.ultima ? `Última re-verificación: ${d.ultima.replace("T", " ")} (corre sola cada 24 h)` : "Todavía no corrió.";
  }
  async function estado() {
    try {
      const d = await (await fetch("/api/reverificar")).json();
      span.textContent = texto(d);
      btn.disabled = d.estado === "corriendo";
      if (d.estado === "corriendo" && !timer) timer = setInterval(estado, 10000);
      if (d.estado !== "corriendo" && timer) { clearInterval(timer); timer = null; }
    } catch (e) {}
  }
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    await fetch("/api/reverificar", { method: "POST" });
    estado();
  });
  estado();
})();
