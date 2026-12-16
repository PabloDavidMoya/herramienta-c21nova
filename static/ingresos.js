// Seccion Ingresos IA (27/11/2026). Sin frameworks, igual que el resto.
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const CAMPOS = ["trayectoria", "salario", "meta", "horas", "plazo"];
  let pasos = [];
  const post = (url, cuerpo) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) });

  function perfilTexto() {
    const v = c => $("ing-" + c).value.trim();
    const l = [];
    if (v("trayectoria")) l.push("Mi trayectoria profesional:\n" + v("trayectoria"));
    if (v("salario")) l.push("Salario / ingreso actual: " + v("salario"));
    if (v("meta")) l.push("Meta de ingresos: " + v("meta"));
    if (v("horas")) l.push("Tiempo disponible: " + v("horas") + " horas por semana");
    if (v("plazo")) l.push("Plazo: " + v("plazo"));
    return l.join("\n");
  }
  function promptDe(p) {
    const previo = pasos.filter(x => x.n < p.n && x.respuesta.trim())
      .map(x => `--- Resultado del paso ${x.n} (${x.titulo}) ---\n${x.respuesta.trim().slice(0, 1800)}`).join("\n\n");
    const perfil = perfilTexto() || "(completá tu perfil arriba para que el prompt lo incluya)";
    return `${p.prompt}\n\n=== MI PERFIL ===\n${perfil}` + (previo ? `\n\n=== LO QUE YA HICIMOS ===\n${previo}` : "") +
      "\n\nResponde en español, de forma concreta y sin relleno.";
  }
  function progreso() {
    const n = pasos.filter(p => p.hecho).length;
    $("badge-ing").hidden = !n;
    $("badge-ing").textContent = n + "/" + pasos.length;
  }
  function refrescarPrompts() {
    document.querySelectorAll(".ing-paso").forEach(sec => {
      sec.querySelector(".ing-prompt").value = promptDe(pasos.find(p => p.n === +sec.dataset.n));
    });
  }
  function pintar() {
    $("ing-pasos").innerHTML = pasos.map(p => `
      <section class="ing-paso${p.hecho ? " hecho" : ""}" data-n="${p.n}">
        <div class="ing-paso__cab">
          <h3>Paso ${p.n} · ${esc(p.titulo)}</h3><small>${esc(p.para)}</small>
          <label><input type="checkbox" class="ing-hecho"${p.hecho ? " checked" : ""}> Hecho</label>
        </div>
        <textarea class="ing-prompt" rows="6" readonly></textarea>
        <div class="ing-acc">
          <button type="button" class="ing-copiar">Copiar prompt</button>
          <a href="https://claude.ai/new" target="_blank" rel="noopener" class="emp-portal">Abrir Claude ↗</a>
          <a href="https://chatgpt.com/" target="_blank" rel="noopener" class="emp-portal">Abrir ChatGPT ↗</a>
          <span class="ing-ok"></span>
        </div>
        <label>Respuesta de la IA (pegala acá, se guarda sola)
          <textarea class="ing-resp" rows="6" placeholder="Pegá lo que te respondió…">${esc(p.respuesta)}</textarea></label>
      </section>`).join("");
    refrescarPrompts();
    progreso();
  }

  let t;
  function guardarPerfil() {
    clearTimeout(t);
    t = setTimeout(async () => {
      const cuerpo = {};
      CAMPOS.forEach(c => cuerpo[c] = $("ing-" + c).value);
      await post("/api/ingresos/perfil", cuerpo);
      $("ing-guardado").textContent = "Perfil guardado.";
    }, 600);
  }
  CAMPOS.forEach(c => $("ing-" + c).addEventListener("input", () => { refrescarPrompts(); guardarPerfil(); }));

  $("ing-pasos").addEventListener("click", async ev => {
    if (!ev.target.classList.contains("ing-copiar")) return;
    const sec = ev.target.closest(".ing-paso");
    const area = sec.querySelector(".ing-prompt");
    try { await navigator.clipboard.writeText(area.value); } catch (e) { area.select(); document.execCommand("copy"); }
    const ok = sec.querySelector(".ing-ok");
    ok.textContent = "¡Copiado!";
    setTimeout(() => { ok.textContent = ""; }, 2000);
  });
  const timers = {};
  $("ing-pasos").addEventListener("input", ev => {
    if (!ev.target.classList.contains("ing-resp")) return;
    const n = +ev.target.closest(".ing-paso").dataset.n;
    pasos.find(p => p.n === n).respuesta = ev.target.value;
    clearTimeout(timers[n]);
    timers[n] = setTimeout(() => { post("/api/ingresos/paso/" + n, { respuesta: ev.target.value }); refrescarPrompts(); }, 700);
  });
  $("ing-pasos").addEventListener("change", async ev => {
    if (!ev.target.classList.contains("ing-hecho")) return;
    const sec = ev.target.closest(".ing-paso"), p = pasos.find(x => x.n === +sec.dataset.n);
    p.hecho = ev.target.checked;
    sec.classList.toggle("hecho", p.hecho);
    await post("/api/ingresos/paso/" + p.n, { hecho: p.hecho });
    progreso();
  });

  fetch("/api/ingresos").then(r => r.json()).then(d => {
    CAMPOS.forEach(c => { if (d.perfil[c]) $("ing-" + c).value = d.perfil[c]; });
    pasos = d.pasos;
    pintar();
  });
})();
