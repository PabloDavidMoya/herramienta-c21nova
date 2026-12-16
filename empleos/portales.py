"""Lectores de portales que necesitan navegador (27/11/2026). Cada funcion recibe una `page` de
Playwright y devuelve la lista normalizada de empleos (mismos campos que empleos.fuentes).

Los selectores se escribieron mirando las paginas reales el 27/11/2026. Si un portal cambia su
HTML y deja de traer resultados, el error aparece en pantalla y se ajusta aca.
"""
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, quote_plus

from empleos.navegador import pausa

NOMBRES = {"linkedin": "LinkedIn", "indeed": "Indeed", "bumeran": "Bumeran", "zonajobs": "ZonaJobs", "glassdoor": "Glassdoor"}


class SinSesion(Exception):
    pass


def _slug(q):
    import unicodedata
    s = "".join(c for c in unicodedata.normalize("NFD", q.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _hace(txt):
    """'hace 2 horas' / 'hace 3 dias' / 'Publicado hace 1 semana' -> ISO aproximado."""
    t = (txt or "").lower()
    m = re.search(r"(\d+)\s*(minuto|hora|d[ií]a|semana|mes)", t)
    ahora = datetime.now(timezone.utc)
    if "hoy" in t or "ayer" in t and not m:
        return (ahora - timedelta(days=1 if "ayer" in t else 0)).isoformat(timespec="seconds")
    if not m:
        return None
    n, u = int(m.group(1)), m.group(2)
    delta = {"minuto": timedelta(minutes=n), "hora": timedelta(hours=n), "semana": timedelta(weeks=n),
             "mes": timedelta(days=30 * n)}.get(u, timedelta(days=n))
    return (ahora - delta).isoformat(timespec="seconds")


def _id(*partes):
    return hashlib.md5("|".join(partes).encode()).hexdigest()[:14]


def _chequear_sesion(page, portal):
    u = page.url.lower()
    if any(x in u for x in ("authwall", "/login", "checkpoint", "/auth", "login_input")):
        raise SinSesion(f"{NOMBRES[portal]} pide iniciar sesión: tocá «Iniciar sesión» en su tarjeta y logueate en la ventana que se abre.")
    cuerpo = (page.inner_text("body") or "")[:600].lower()
    if any(x in cuerpo for x in ("captcha", "verify you are human", "verifica que eres", "just a moment", "unusual traffic")):
        raise SinSesion(f"{NOMBRES[portal]} mostró una verificación anti-bot. Abrí «Iniciar sesión», resolvela a mano y reintentá.")


# ---------------- LinkedIn ----------------
def linkedin(page, consulta, modo, dias):
    q = quote(consulta or ("vaca muerta" if modo == "vaca_muerta" else ""))
    url = f"https://www.linkedin.com/jobs/search/?keywords={q}&sortBy=DD"
    url += "&location=Neuqu%C3%A9n%2C%20Argentina" if modo == "vaca_muerta" else "&f_WT=2"
    if dias:
        url += f"&f_TPR=r{int(dias) * 86400}"
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    _chequear_sesion(page, "linkedin")
    for _ in range(6):  # scroll de la lista de la izquierda para que cargue mas tarjetas
        page.mouse.move(250, 500)
        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(900)
    filas = page.evaluate(r"""() => {
      const L = document.body.innerText.split('\n').map(s => s.trim()).filter(Boolean);
      const ids = {}; // titulo -> id real, si el DOM lo expone
      document.querySelectorAll('a[href*="currentJobId="], a[href*="/jobs/view/"]').forEach(a => {
        const m = a.href.match(/currentJobId=(\d+)|\/jobs\/view\/(\d+)/); const id = m && (m[1] || m[2]);
        const t = a.innerText.trim().split('\n')[0]; if (id && t) ids[t] = id;
      });
      const out = [];
      for (let i = 2; i < L.length; i++) {
        if (/\((En remoto|Híbrido|Presencial)\)$/.test(L[i]) || /\((Remote|Hybrid|On-site)\)$/.test(L[i])) {
          const t = L[i-2].replace(/ \((E|e)mpleo verificado\)$/, '');
          out.push({t, e: L[i-1], u: L[i], f: L.slice(i+1, i+6).find(x => /^(Publicado )?hace |ago$/.test(x)) || '', id: ids[t] || ''});
        }
      }
      return out;
    }""")
    out, vistos = [], set()
    for f in filas:
        k = (f["t"], f["e"])
        if k in vistos:
            continue
        vistos.add(k)
        out.append(dict(
            fuente="linkedin", id_externo=f["id"] or "li:" + _id(*k), titulo=f["t"], empresa=f["e"],
            ubicacion=f["u"], remoto=1 if re.search(r"remoto|remote", f["u"], re.I) else 0, categoria=consulta, tipo="", salario="",
            url=(f"https://www.linkedin.com/jobs/view/{f['id']}/" if f["id"] else
                 "https://www.linkedin.com/jobs/search/?keywords=" + quote(f["t"] + " " + f["e"])),
            descripcion="", fecha_pub=_hace(f["f"])))
    return out


# ---------------- Indeed ----------------
def indeed(page, consulta, modo, dias):
    q = quote_plus(consulta or ("vaca muerta" if modo == "vaca_muerta" else ""))
    if modo == "vaca_muerta":
        url = f"https://ar.indeed.com/jobs?q={q}&l=Neuqu%C3%A9n&sort=date"
        host = "https://ar.indeed.com"
    else:
        url = f"https://www.indeed.com/jobs?q={q}&l=remote&sort=date"
        host = "https://www.indeed.com"
    if dias:
        url += f"&fromage={int(dias)}"
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    _chequear_sesion(page, "indeed")
    filas = page.evaluate(r"""() => {
      const seen = {}, out = [];
      document.querySelectorAll('[data-jk]').forEach(x => {
        const k = x.getAttribute('data-jk'); if (seen[k]) return; seen[k] = 1;
        const h = x.querySelector('h2'); if (!h) return;
        const root = x.closest('li') || x;
        const L = root.innerText.split('\n').map(s => s.trim()).filter(Boolean).filter(s => !/^(nuevo|new)$/i.test(s));
        const sal = L.find(s => /\$|ARS|USD|por (mes|año|hora)|a year|an hour|a month/i.test(s)) || '';
        out.push({k, t: h.innerText.trim(), e: L[1] || '', u: L[2] || '', s: sal});
      });
      return out;
    }""")
    out, vistos = [], set()
    for f in filas:
        key = (f["t"], f["e"])
        if key in vistos:
            continue
        vistos.add(key)
        ubic = f["u"]
        out.append(dict(
            fuente="indeed", id_externo=f["k"], titulo=f["t"], empresa=f["e"], ubicacion=ubic,
            remoto=1 if re.search(r"home office|remot", ubic, re.I) or modo == "remoto" else 0, categoria=consulta, tipo="",
            salario=f["s"], url=f"{host}/viewjob?jk={f['k']}", descripcion="", fecha_pub=None))
    return out


# ---------------- Bumeran / ZonaJobs (misma plataforma Navent) ----------------
def _navent(portal, dominio):
    def leer(page, consulta, modo, dias):
        q = consulta or ("vaca muerta" if modo == "vaca_muerta" else "")
        slug = _slug(q)
        out, vistos = [], set()
        for pag in (1, 2, 3):
            sufijo = "" if pag == 1 else f"-pagina-{pag}"
            page.goto(f"https://{dominio}/empleos-busqueda-{slug}{sufijo}.html?recientes=true", wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            _chequear_sesion(page, portal)
            filas = page.evaluate(r"""() => {
              const out = [], seen = {};
              document.querySelectorAll('a[href^="/empleos/"]').forEach(a => {
                const m = a.getAttribute('href').match(/-(\d{5,})\.html/); if (!m || seen[m[1]]) return; seen[m[1]] = 1;
                let n = a, txt = '';
                for (let i = 0; i < 6 && n; i++, n = n.parentElement) { if (n.innerText && n.innerText.split('\n').length >= 5) { txt = n.innerText; break; } }
                out.push({id: m[1], href: a.getAttribute('href'), titulo: a.innerText.trim().split('\n')[0], lineas: txt.split('\n').map(s => s.trim()).filter(Boolean)});
              });
              return out;
            }""")
            nuevos = 0
            for f in filas:
                if f["id"] in vistos:
                    continue
                vistos.add(f["id"])
                nuevos += 1
                fecha = next((x for x in f["lineas"] if re.match(r"(Publicado|Actualizado)|hace |hoy|ayer", x, re.I)), "")
                modalidad = next((x for x in f["lineas"] if x in ("Remoto", "Presencial", "Híbrido")), "")
                ruido = re.compile(r"^(Publicado|Actualizado)|Postulaci[oó]n r[aá]pida|^(Nuevo|Remoto|Presencial|Híbrido)$|^\d+$|^Ver ", re.I)
                L = [x for x in f["lineas"] if not ruido.search(x)]
                titulo = html.unescape(L[0]) if L else ""
                empresa = html.unescape(L[1]) if len(L) > 1 else ""
                ubic = next((x for x in L[2:] if "," in x or "Neuqu" in x or "Argentina" in x), L[2] if len(L) > 2 else "")
                out.append(dict(
                    fuente=portal, id_externo=f["id"], titulo=titulo, empresa=empresa,
                    ubicacion=ubic, remoto=1 if modalidad == "Remoto" else 0, categoria=q, tipo=modalidad, salario="",
                    url=f"https://{dominio}{f['href']}", descripcion="", fecha_pub=_hace(fecha)))
            if not nuevos or len(filas) < 15:
                break
            pausa()
        return out
    return leer


bumeran = _navent("bumeran", "www.bumeran.com.ar")
zonajobs = _navent("zonajobs", "www.zonajobs.com.ar")


# ---------------- Glassdoor (mejor esfuerzo: tiene anti-bot fuerte) ----------------
def glassdoor(page, consulta, modo, dias):
    q = quote_plus(consulta or ("vaca muerta" if modo == "vaca_muerta" else ""))
    if modo == "vaca_muerta":
        url = f"https://www.glassdoor.com.ar/Empleo/index.htm?sc.keyword={q}&locKeyword=Neuqu%C3%A9n"
    else:
        url = f"https://www.glassdoor.com/Job/jobs.htm?sc.keyword={q}&remoteWorkType=1"
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(4500)
    _chequear_sesion(page, "glassdoor")
    filas = page.evaluate(r"""() => {
      const out = [];
      document.querySelectorAll('li[data-test="jobListing"], li[class*="JobsList_jobListItem"]').forEach(li => {
        const a = li.querySelector('a[href*="/job-listing/"], a[data-test="job-link"]');
        const L = li.innerText.split('\n').map(s => s.trim()).filter(Boolean);
        out.push({href: a ? a.href : '', id: li.getAttribute('data-jobid') || '', L});
      });
      return out;
    }""")
    out = []
    for f in filas:
        L = [x for x in f["L"] if not re.fullmatch(r"[\d,.]+\s*★?|Solicitud sencilla|Easy Apply|New|Nuevo", x)]
        if len(L) < 2:
            continue
        empresa, titulo = L[0], L[1]
        ubic = L[2] if len(L) > 2 else ""
        out.append(dict(
            fuente="glassdoor", id_externo=f["id"] or "gd:" + _id(titulo, empresa), titulo=titulo, empresa=empresa,
            ubicacion=ubic, remoto=1 if modo == "remoto" else 0, categoria=consulta, tipo="", salario=next((x for x in f["L"] if "$" in x), ""),
            url=f["href"] or "https://www.glassdoor.com/Job/jobs.htm?sc.keyword=" + q, descripcion="", fecha_pub=None))
    return out


PORTALES = {"linkedin": linkedin, "indeed": indeed, "bumeran": bumeran, "zonajobs": zonajobs, "glassdoor": glassdoor}
