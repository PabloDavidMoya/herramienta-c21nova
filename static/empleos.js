// Sección Empleos (27/11/2026). Sin frameworks, igual que el resto.
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NOMBRES = { remoteok: "RemoteOK", remotive: "Remotive", weworkremotely: "We Work Remotely", himalayas: "Himalayas",
    jobicy: "Jobicy", workingnomads: "Working Nomads", arbeitnow: "Arbeitnow", computrabajo: "Computrabajo AR",
    linkedin: "LinkedIn", indeed: "Indeed", bumeran: "Bumeran", zonajobs: "ZonaJobs", glassdoor: "Glassdoor",
    workana: "Workana", freelancer: "Freelancer.com" };
  const MODAL = { remoto: "Remoto total", hibrido: "Híbrido", presencial: "Presencial" };
  const ESTADOS = [["nuevo", "Nuevo"], ["interesa", "Me interesa"], ["postulado", "Postulado"], ["entrevista", "Entrevista"], ["oferta", "Oferta"], ["descartado", "Descartado"]];

  // ---------- Selector Propiedades / Empleos ----------
  function setModo(modo, activarTab) {
    document.body.classList.toggle("modo-empleos", modo === "empleos");
    document.body.classList.toggle("modo-ingresos", modo === "ingresos");
    document.querySelectorAll(".modo-btn").forEach(b => b.classList.toggle("activo", b.dataset.modo === modo));
    try { localStorage.setItem("modo_app", modo); } catch (e) {}
    if (activarTab) {
      const nav = document.querySelector(modo === "empleos" ? "nav.solo-emp" : modo === "ingresos" ? "nav.solo-ing" : "nav.solo-prop");
      const previo = nav.querySelector(".tab-btn.activo") || nav.querySelector(".tab-btn");
      previo.click();
    }
  }
  document.querySelectorAll(".modo-btn").forEach(b => b.addEventListener("click", () => setModo(b.dataset.modo, true)));
  let guardado = null;
  try { guardado = localStorage.getItem("modo_app"); } catch (e) {}
  if (guardado === "empleos" || guardado === "ingresos") setModo(guardado, true);

  // ---------- Formulario ----------
  const modoActual = () => document.querySelector('input[name="emp-modo"]:checked').value;
  function aplicarModoForm() {
    const m = modoActual(), vm = m === "vaca_muerta", fl = m === "freelance";
    document.querySelectorAll(".solo-remoto-emp").forEach(e => e.style.display = vm || fl ? "none" : "");
    $("emp-modalidad").value = m === "remoto" ? "remoto" : "";  // en modo remoto, por defecto solo remoto total
    if (typeof pintarFuentes === "function") pintarFuentes();
    $("emp-consulta").placeholder = vm ? "ej. vaca muerta, petroleo, gas, soldador (una búsqueda por término)"
      : fl ? "ej. automatización, python, landing page (una búsqueda por término, máx. 6)" : "ej. python, marketing, copywriter";
  }
  document.querySelectorAll('input[name="emp-modo"]').forEach(r => r.addEventListener("change", aplicarModoForm));
  const SIGLAS = { remoteok: "RO", remotive: "RV", weworkremotely: "WW", himalayas: "HI", jobicy: "JB", workingnomads: "WN", arbeitnow: "AN",
    computrabajo: "CT", linkedin: "in", indeed: "iD", bumeran: "BU", zonajobs: "ZJ", glassdoor: "GD", workana: "WK", freelancer: "FL" };
  let fuentesDef = [];
  function visibles() {
    const m = modoActual();
    if (m === "freelance") return f => f.grupo === "freelance";
    return f => f.grupo === "sesion" || (m === "vaca_muerta" ? f.grupo === "local" : f.grupo === "remoto");
  }
  function pintarFuentes() {
    const marcadas = new Set([...document.querySelectorAll('input[name="emp-fuente"]:checked')].map(c => c.value));
    const primera = !document.querySelector('input[name="emp-fuente"]');
    const ver = fuentesDef.filter(visibles());
    $("emp-fuentes").innerHTML = ver.map(f => `
      <div class="fuente-wrap">
        <label class="fuente fuente--emp fuente--${f.clave}">
          <input type="checkbox" name="emp-fuente" value="${f.clave}" ${primera || marcadas.has(f.clave) ? "checked" : ""}>
          <span class="fuente__logo">${SIGLAS[f.clave] || f.nombre.slice(0, 2)}</span>
          <span class="fuente__nombre">${esc(f.nombre)}${f.sesion ? " 🔒" : ""}</span>
        </label>
        ${f.sesion ? `<button type="button" class="emp-login" data-portal="${f.clave}">Iniciar sesión</button>` : ""}
      </div>`).join("");
  }
  fetch("/api/empleos/fuentes").then(r => r.json()).then(fs => { fuentesDef = fs; pintarFuentes(); });
  document.querySelectorAll('input[name="emp-modo"]').forEach(r => r.addEventListener("change", pintarFuentes));
  $("emp-fuentes").addEventListener("click", async ev => {
    const b = ev.target.closest(".emp-login");
    if (!b) return;
    const r = await fetch("/api/empleos/sesion/" + b.dataset.portal, { method: "POST" });
    const d = await r.json();
    $("emp-estado").innerHTML = r.ok
      ? "Se abrió Chrome: iniciá sesión en el portal y <strong>cerrá la ventana</strong> cuando termines. Mientras esté abierta no se puede barrer."
      : `<span class="emp-err">${esc(d.error || "No se pudo abrir el navegador")}</span>`;
  });

  // Botones a los portales: siempre visibles, se arman con el modo y la 1ª palabra clave.
  function pintarLinks() {
    const vm = modoActual() === "vaca_muerta";
    const q = ($("emp-consulta").value.split(/[,;]/)[0] || "").trim() || (vm ? "vaca muerta" : "");
    const qq = encodeURIComponent(q), qp = qq.replace(/%20/g, "+");
    const slug = q.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const L = modoActual() === "freelance" ? [
      ["Upwork", `https://www.upwork.com/nx/search/jobs/?q=${qp}&sort=recency`],
      ["Workana", `https://www.workana.com/jobs?query=${qp}&language=es`],
      ["Freelancer", `https://www.freelancer.com/jobs/?keyword=${qp}`],
      ["PeoplePerHour", `https://www.peopleperhour.com/freelance-jobs?q=${qp}`],
    ] : vm ? [
      ["LinkedIn", `https://www.linkedin.com/jobs/search/?keywords=${qq}&location=Neuqu%C3%A9n%2C%20Argentina`],
      ["Indeed", `https://ar.indeed.com/jobs?q=${qp}&l=Neuqu%C3%A9n`],
      ["Bumeran", `https://www.bumeran.com.ar/empleos-busqueda-${slug}.html`],
      ["ZonaJobs", `https://www.zonajobs.com.ar/empleos-busqueda-${slug}.html`],
      ["Glassdoor", `https://www.glassdoor.com.ar/Empleo/index.htm?sc.keyword=${qp}&locKeyword=Neuqu%C3%A9n`],
    ] : [
      ["LinkedIn", `https://www.linkedin.com/jobs/search/?keywords=${qq}&f_WT=2`],
      ["Indeed", `https://www.indeed.com/jobs?q=${qp}+remote`],
      ["Bumeran", `https://www.bumeran.com.ar/empleos-busqueda-${slug}.html`],
      ["ZonaJobs", `https://www.zonajobs.com.ar/empleos-busqueda-${slug}.html`],
      ["Glassdoor", `https://www.glassdoor.com/Job/jobs.htm?sc.keyword=${qp}&remoteWorkType=1`],
    ];
    $("emp-links").innerHTML = `<span class="emp-links__t">Abrir la búsqueda directo en:</span>` +
      L.map(([n, u]) => `<a class="emp-portal emp-portal--${n.toLowerCase()}" href="${u}" target="_blank" rel="noopener">${n} ↗</a>`).join("");
  }
  document.querySelectorAll('input[name="emp-modo"]').forEach(r => r.addEventListener("change", pintarLinks));
  $("emp-consulta").addEventListener("input", pintarLinks);
  aplicarModoForm();
  pintarLinks();

  function fecha(iso) {
    if (!iso) return "-";
    const d = new Date(iso);
    if (isNaN(d)) return "-";
    const dias = Math.floor((Date.now() - d) / 864e5);
    return dias <= 0 ? "hoy" : dias === 1 ? "ayer" : `hace ${dias} d`;
  }
  function selectorEstado(e) {
    return `<select class="emp-estado" data-id="${e.id}">${ESTADOS.map(([v, t]) => `<option value="${v}"${v === e.estado ? " selected" : ""}>${t}</option>`).join("")}</select>`;
  }

  let ultimos = [];
  function pintar() {
    const tb = $("tabla-emp").querySelector("tbody");
    tb.innerHTML = ultimos.map(e => `
      <tr class="emp-${e.estado}" data-id="${e.id}">
        <td><a class="emp-titulo" href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.titulo)}</a>
          ${e.descripcion ? `<div class="emp-meta">${esc(e.descripcion.slice(0, 160))}… <button type="button" class="emp-desc-btn" data-id="${e.id}">ver más</button></div>` : ""}
          ${e.categoria ? `<div class="emp-meta">${esc(e.categoria.slice(0, 90))}</div>` : ""}</td>
        <td>${esc(e.empresa || "-")}</td>
        <td>${esc(e.ubicacion || "-")}<div class="emp-meta">${MODAL[e.modalidad] || ""}${e.jornada === "part" ? " · Part-time" : ""} · ${(e.idioma || "").toUpperCase()}</div></td>
        <td class="emp-sal">${esc(e.salario || "")}</td>
        <td class="emp-fuente">${esc(NOMBRES[e.fuente] || e.fuente)}</td>
        <td>${fecha(e.fecha_pub)}</td>
        <td><div class="emp-acc">
          <button type="button" class="emp-btn" data-id="${e.id}" data-estado="interesa">Me interesa</button>
          <button type="button" class="emp-btn" data-id="${e.id}" data-estado="postulado">Postulé</button>
          <button type="button" class="emp-btn" data-id="${e.id}" data-estado="descartado">Descartar</button>
        </div></td>
      </tr>`).join("");
  }

  const ICONO = { pendiente: "◌", leyendo: "⏳", ok: "✔", error: "✖" };
  function pintarProgreso(pr) {
    const fs = pr.fuentes || [];
    const hechas = fs.filter(f => f.estado === "ok" || f.estado === "error").length;
    const pct = fs.length ? Math.round(100 * hechas / fs.length) : 0;
    $("emp-estado").innerHTML = `
      <div class="emp-prog">
        <div class="emp-prog__cab"><strong>${esc(pr.etapa)}</strong><span>${hechas}/${fs.length} portales · ${pr.segundos || 0} s</span></div>
        <div class="emp-prog__barra"><i style="width:${pr.hecho ? 100 : pct}%"></i></div>
        <ul class="emp-prog__lista">${fs.map(f => `
          <li class="emp-prog--${f.estado}" title="${esc(f.error)}">
            <span>${ICONO[f.estado]}</span> ${esc(f.nombre)}
            <em>${f.estado === "ok" ? f.n + " avisos" : f.estado === "error" ? esc(f.error.slice(0, 90)) : f.estado === "leyendo" ? "leyendo…" : "en cola"}</em>
          </li>`).join("")}</ul>
      </div>`;
  }
  const dormir = ms => new Promise(r => setTimeout(r, ms));

  $("form-emp").addEventListener("submit", async ev => {
    ev.preventDefault();
    const btn = $("btn-emp-buscar");
    btn.disabled = true;
    $("emp-estado").textContent = "Iniciando el barrido…";
    try {
      const r = await fetch("/api/empleos/buscar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          asincrono: true,
          modo: modoActual(), consulta: $("emp-consulta").value, excluir: $("emp-excluir").value,
          dias: $("emp-dias").value, solo_latam: $("emp-latam").checked, solo_salario: $("emp-salario").checked,
          ver_descartados: $("emp-descartados").checked,
          modalidad: $("emp-modalidad").value, jornada: $("emp-jornada").value, idioma: $("emp-idioma").value,
          fuentes: [...document.querySelectorAll('input[name="emp-fuente"]:checked')].map(c => c.value),
        }),
      });
      const ini = await r.json();
      if (!r.ok || !ini.job) throw new Error(ini.error || "no se pudo iniciar el barrido");
      let pr, fallos = 0;
      while (true) {
        await dormir(700);
        try {
          const rp = await fetch("/api/empleos/progreso/" + ini.job);
          pr = await rp.json();
          if (!rp.ok) throw new Error(pr.error || "sin respuesta");
          fallos = 0;
        } catch (e) {
          if (++fallos > 5) throw e;
          continue;
        }
        pintarProgreso(pr);
        if (pr.hecho) break;
      }
      if (pr.error) throw new Error(pr.error);
      const d = pr.resultado;
      ultimos = d.empleos || [];
      pintar();
      const porFuente = Object.entries(d.por_fuente || {}).map(([k, v]) => `${esc(k)}: ${v}`).join(" · ");
      const errs = (d.errores || []).map(x => `<div class="emp-err">${esc(x.fuente)} falló: ${esc(x.error)}</div>`).join("");
      $("emp-estado").innerHTML = `<strong>${d.total}</strong> empleos que coinciden${d.recortado ? " (mostrando los 400 más recientes)" : ""} · ${pr.segundos} s. <small>Leídos por portal: ${porFuente}</small>${errs}`;
      pintarLinks();
    } catch (e) {
      $("emp-estado").innerHTML = `<span class="emp-err">Error: ${esc(e.message)}</span>`;
    } finally {
      btn.disabled = false;
    }
  });

  async function cambiar(id, cambios) {
    const r = await fetch(`/api/empleos/${id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cambios) });
    return r.ok ? r.json() : null;
  }

  $("tabla-emp").addEventListener("click", async ev => {
    const b = ev.target.closest("button");
    if (!b) return;
    const id = +b.dataset.id;
    if (b.classList.contains("emp-btn")) {
      const nuevo = await cambiar(id, { estado: b.dataset.estado });
      if (!nuevo) return;
      const i = ultimos.findIndex(e => e.id === id);
      if (nuevo.estado === "descartado" && !$("emp-descartados").checked) ultimos.splice(i, 1);
      else if (i >= 0) ultimos[i].estado = nuevo.estado;
      pintar();
      contarGuardados();
    } else if (b.classList.contains("emp-desc-btn")) {
      const tr = b.closest("tr");
      const sig = tr.nextElementSibling;
      if (sig && sig.classList.contains("emp-desc-fila")) { sig.remove(); return; }
      const d = await (await fetch(`/api/empleos/${id}`)).json();
      const fila = document.createElement("tr");
      fila.className = "emp-desc-fila";
      fila.innerHTML = `<td colspan="7" class="emp-desc">${esc(d.descripcion || "Sin descripción")}</td>`;
      tr.after(fila);
    }
  });

  // ---------- Mis empleos ----------
  async function cargarGuardados() {
    const d = await (await fetch("/api/empleos?estado=" + encodeURIComponent($("emp-g-estado").value))).json();
    const lista = d.empleos || [];
    $("emp-g-contador").textContent = `${lista.length} empleo${lista.length === 1 ? "" : "s"}`;
    $("tabla-emp-g").querySelector("tbody").innerHTML = lista.map(e => `
      <tr class="emp-${e.estado}">
        <td><a class="emp-titulo" href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.titulo)}</a>${e.salario ? `<div class="emp-sal">${esc(e.salario)}</div>` : ""}</td>
        <td>${esc(e.empresa || "-")}</td><td>${esc(e.ubicacion || "-")}</td>
        <td class="emp-fuente">${esc(NOMBRES[e.fuente] || e.fuente)}</td>
        <td>${selectorEstado(e)}</td>
        <td><input type="text" class="emp-nota" data-id="${e.id}" value="${esc(e.nota || "")}" placeholder="nota…"></td>
      </tr>`).join("");
  }
  async function contarGuardados() {
    try {
      const d = await (await fetch("/api/empleos?estado=postulado")).json();
      const n = (d.empleos || []).length;
      $("badge-emp").hidden = !n;
      $("badge-emp").textContent = n;
    } catch (e) {}
  }
  $("emp-g-estado").addEventListener("change", cargarGuardados);
  $("tabla-emp-g").addEventListener("change", async ev => {
    const t = ev.target, id = +t.dataset.id;
    if (t.classList.contains("emp-estado")) { await cambiar(id, { estado: t.value }); cargarGuardados(); contarGuardados(); }
    else if (t.classList.contains("emp-nota")) await cambiar(id, { nota: t.value });
  });
  document.querySelector('.tab-btn[data-tab="emp-guardados"]').addEventListener("click", cargarGuardados);
  contarGuardados();
})();
