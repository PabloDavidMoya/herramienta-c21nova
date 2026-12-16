"""Fuentes de empleo (27/11/2026).

Cada fetcher devuelve una lista de dicts normalizados:
  fuente, id_externo, titulo, empresa, ubicacion, remoto(0/1), categoria, tipo, salario, url,
  descripcion (texto plano), fecha_pub (ISO).

Remotas (APIs/RSS publicas, pensadas para consumirse): RemoteOK, Remotive, We Work Remotely,
Himalayas, Jobicy, Working Nomads, Arbeitnow. Presencial: Computrabajo Argentina (HTML).
LinkedIn / Indeed / Bumeran / ZonaJobs / Glassdoor bloquean scrapers o son SPA con API
privada: para esos solo se arman links de busqueda (ver links_busqueda).
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, quote_plus

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
TIMEOUT = 30


def _get(url, **kw):
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "*/*"}, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def _texto(h, limite=5000):
    if not h:
        return ""
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    h = re.sub(r"[ \t\xa0]+", " ", h)
    h = re.sub(r"\n\s*\n+", "\n", h).strip()
    return h[:limite]


def _lista(v):
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v if x)
    return str(v or "")


def _iso_epoch(v):
    try:
        return datetime.fromtimestamp(int(v), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _sal(minimo, maximo, moneda="USD", periodo=""):
    try:
        minimo, maximo = int(float(minimo or 0)), int(float(maximo or 0))
    except (TypeError, ValueError):
        return ""
    if not minimo and not maximo:
        return ""
    if minimo and maximo and minimo != maximo:
        rango = f"{minimo:,}-{maximo:,}"
    else:
        rango = f"{max(minimo, maximo):,}"
    txt = f"{rango} {moneda or ''}" + (f"/{periodo}" if periodo else "")
    return txt.replace(",", ".").strip()


def remoteok():
    datos = _get("https://remoteok.com/api").json()
    out = []
    for j in datos:
        if not isinstance(j, dict) or not j.get("position"):
            continue
        out.append(dict(
            fuente="remoteok", id_externo=str(j.get("id") or j.get("slug")), titulo=j["position"],
            empresa=j.get("company"), ubicacion=j.get("location") or "Worldwide", remoto=1,
            categoria=_lista(j.get("tags")), tipo="", salario=_sal(j.get("salary_min"), j.get("salary_max")),
            url=j.get("url") or j.get("apply_url"), descripcion=_texto(j.get("description")),
            fecha_pub=j.get("date")))
    return out


def remotive():
    out = []
    for j in _get("https://remotive.com/api/remote-jobs?limit=500").json().get("jobs", []):
        out.append(dict(
            fuente="remotive", id_externo=str(j["id"]), titulo=j["title"], empresa=j.get("company_name"),
            ubicacion=j.get("candidate_required_location") or "Worldwide", remoto=1,
            categoria=", ".join(filter(None, [j.get("category"), _lista(j.get("tags"))])),
            tipo=j.get("job_type") or "", salario=j.get("salary") or "", url=j.get("url"),
            descripcion=_texto(j.get("description")), fecha_pub=j.get("publication_date")))
    return out


def weworkremotely():
    r = _get("https://weworkremotely.com/remote-jobs.rss")
    raiz = ET.fromstring(r.content)
    out = []
    for it in raiz.iter("item"):
        t = (it.findtext("title") or "").strip()
        empresa, _, titulo = t.partition(": ")
        if not titulo:
            empresa, titulo = "", t
        region = (it.findtext("region") or "").strip()
        pais = (it.findtext("country") or "").strip()
        fecha = None
        try:
            fecha = parsedate_to_datetime(it.findtext("pubDate")).isoformat()
        except Exception:
            pass
        out.append(dict(
            fuente="weworkremotely", id_externo=(it.findtext("guid") or it.findtext("link") or t).strip(),
            titulo=titulo, empresa=empresa, ubicacion=", ".join(x for x in (region, pais) if x) or "Worldwide",
            remoto=1, categoria=(it.findtext("category") or "").strip(), tipo=(it.findtext("type") or "").strip(),
            salario="", url=(it.findtext("link") or "").strip(),
            descripcion=_texto(it.findtext("description")), fecha_pub=fecha))
    return out


def himalayas(paginas=6):
    out, cursor = [], None
    for _ in range(paginas):
        url = "https://himalayas.app/jobs/api?limit=20" + (f"&cursor={quote(str(cursor))}" if cursor else "")
        d = _get(url).json()
        for j in d.get("jobs", []):
            paises = _lista(j.get("locationRestrictions"))
            out.append(dict(
                fuente="himalayas", id_externo=str(j.get("guid") or j.get("applicationLink")), titulo=j["title"],
                empresa=j.get("companyName"), ubicacion=paises or "Worldwide", remoto=1,
                categoria=_lista(j.get("categories")), tipo=j.get("employmentType") or "",
                salario=_sal(j.get("minSalary"), j.get("maxSalary"), j.get("currency") or "", j.get("salaryPeriod") or ""),
                url=j.get("applicationLink") or j.get("guid"),
                descripcion=_texto(j.get("description") or j.get("excerpt")), fecha_pub=_iso_epoch(j.get("pubDate"))))
        cursor = d.get("nextCursor")
        if not cursor:
            break
    return out


def jobicy():
    out = []
    for j in _get("https://jobicy.com/api/v2/remote-jobs?count=100").json().get("jobs", []):
        out.append(dict(
            fuente="jobicy", id_externo=str(j["id"]), titulo=j["jobTitle"], empresa=j.get("companyName"),
            ubicacion=_lista(j.get("jobGeo")) or "Worldwide", remoto=1, categoria=_lista(j.get("jobIndustry")),
            tipo=_lista(j.get("jobType")),
            salario=_sal(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency") or "USD", j.get("salaryPeriod") or ""),
            url=j.get("url"), descripcion=_texto(j.get("jobDescription") or j.get("jobExcerpt")),
            fecha_pub=j.get("pubDate")))
    return out


def workingnomads():
    out = []
    for j in _get("https://www.workingnomads.com/api/exposed_jobs/").json():
        out.append(dict(
            fuente="workingnomads", id_externo=j.get("url"), titulo=j["title"], empresa=j.get("company_name"),
            ubicacion=j.get("location") or "Worldwide", remoto=1,
            categoria=", ".join(filter(None, [j.get("category_name"), j.get("tags")])), tipo="", salario="",
            url=j.get("url"), descripcion=_texto(j.get("description")), fecha_pub=j.get("pub_date")))
    return out


def arbeitnow():
    """Casi todo Alemania/Europa; se queda solo con los marcados remote."""
    out = []
    for j in _get("https://www.arbeitnow.com/api/job-board-api").json().get("data", []):
        if not j.get("remote"):
            continue
        out.append(dict(
            fuente="arbeitnow", id_externo=j["slug"], titulo=j["title"], empresa=j.get("company_name"),
            ubicacion=(j.get("location") or "") + " (remoto, Europa)", remoto=1, categoria=_lista(j.get("tags")),
            tipo=_lista(j.get("job_types")), salario="", url=j.get("url"),
            descripcion=_texto(j.get("description")), fecha_pub=_iso_epoch(j.get("created_at"))))
    return out


# ---------- Presencial: Computrabajo Argentina ----------
_RE_ART = re.compile(r"<article[^>]*data-id='([0-9A-F]+)'.*?</article>", re.S)
_RE_TIT = re.compile(r'<a class="js-o-link[^"]*" href="([^"#]+)[^"]*">\s*(.*?)\s*</a>', re.S)
_RE_EMP = re.compile(r"offer-grid-article-company-url>\s*(.*?)\s*</a>", re.S)
_RE_UBI = re.compile(r'<p class="fs16 fc_base mt5">\s*<span class="mr10">\s*(.*?)\s*</span>', re.S)
_RE_FEC = re.compile(r'<p class="fs13 fc_aux mt15">\s*(.*?)\s*</p>', re.S)
_RE_SAL = re.compile(r"i_salary[^>]*></span>\s*(.*?)\s*</div>", re.S)


def _fecha_relativa(txt):
    t = (txt or "").lower()
    hoy = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
    if "hoy" in t or ("hace" in t and ("hora" in t or "minuto" in t)):
        return hoy.isoformat()
    if "ayer" in t:
        return (hoy - timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\s*d", t)
    if m:
        return (hoy - timedelta(days=int(m.group(1)))).isoformat()
    m = re.search(r"(\d+)\s*sem", t)
    if m:
        return (hoy - timedelta(weeks=int(m.group(1)))).isoformat()
    return None


def computrabajo_ar(busqueda="vaca muerta", ciudad="neuquen", paginas=3):
    slug = re.sub(r"[^a-z0-9]+", "-", busqueda.lower()).strip("-")
    base = f"https://ar.computrabajo.com/trabajo-de-{slug}" + (f"-en-{ciudad}" if ciudad else "")
    out, vistos = [], set()
    for p in range(1, paginas + 1):
        try:
            h = _get(base + (f"?p={p}" if p > 1 else "")).text
        except requests.HTTPError:
            break
        nuevos = 0
        for m in _RE_ART.finditer(h):
            bloque, _id = m.group(0), m.group(1)
            if _id in vistos:
                continue
            vistos.add(_id)
            nuevos += 1
            t = _RE_TIT.search(bloque)
            if not t:
                continue
            e, u, f, s = (_RE_EMP.search(bloque), _RE_UBI.search(bloque), _RE_FEC.search(bloque), _RE_SAL.search(bloque))
            out.append(dict(
                fuente="computrabajo", id_externo=_id,
                titulo=html.unescape(re.sub(r"<[^>]+>", "", t.group(2))).strip(),
                empresa=html.unescape(e.group(1)).strip() if e else "",
                ubicacion=html.unescape(u.group(1)).strip() if u else "",
                remoto=0, categoria=busqueda, tipo="", salario=_texto(s.group(1)) if s else "",
                url="https://ar.computrabajo.com" + t.group(1), descripcion="",
                fecha_pub=_fecha_relativa(f.group(1) if f else "")))
        if not nuevos:
            break
    return out


# ---------- Freelance (28/11/2026): proyectos por encargo, se busca por palabra clave ----------
def freelancer_com(consulta="", paginas=2):
    """API publica de Freelancer.com (sin clave). Una pagina = 50 proyectos, los mas nuevos primero."""
    out = []
    for p in range(paginas):
        url = ("https://www.freelancer.com/api/projects/0.1/projects/active/?limit=50&full_description=true"
               f"&job_details=true&sort_field=time_submitted&offset={p * 50}"
               + (f"&query={quote_plus(consulta)}" if consulta else ""))
        proyectos = _get(url).json().get("result", {}).get("projects", [])
        for j in proyectos:
            b = j.get("budget") or {}
            moneda = (j.get("currency") or {}).get("code") or "USD"
            per = "h" if j.get("type") == "hourly" else ""
            out.append(dict(
                fuente="freelancer", id_externo=str(j["id"]), titulo=j.get("title") or "", empresa="",
                ubicacion="Remoto (proyecto)", remoto=1,
                categoria=", ".join(x.get("name", "") for x in (j.get("jobs") or [])[:6]),
                tipo="Freelance " + ("por hora" if per else "precio fijo"),
                salario=_sal(b.get("minimum"), b.get("maximum"), moneda, per),
                url="https://www.freelancer.com/projects/" + (j.get("seo_url") or str(j["id"])),
                descripcion=_texto(j.get("description") or j.get("preview_description")),
                fecha_pub=_iso_epoch(j.get("time_submitted"))))
        if len(proyectos) < 50:
            break
    return out


def workana(consulta="", paginas=4):
    """Workana (LatAm, en espanol): su listado devuelve JSON con format=json."""
    out = []
    for p in range(1, paginas + 1):
        url = (f"https://www.workana.com/jobs?language=es&publication=any&format=json&page={p}"
               + (f"&query={quote_plus(consulta)}" if consulta else ""))
        r = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": UA, "X-Requested-With": "XMLHttpRequest",
                                                        "Accept": "application/json"})
        r.raise_for_status()
        lista = r.json().get("results", {}).get("results", [])
        for j in lista:
            slug = j.get("slug")
            if not slug:
                continue
            pais = re.search(r'title="([^"]+)"', j.get("country") or "")
            out.append(dict(
                fuente="workana", id_externo=slug, titulo=_texto(j.get("title"), 300),
                empresa=j.get("authorName") or "", ubicacion=(pais.group(1) + " (cliente)") if pais else "Remoto (proyecto)",
                remoto=1, categoria=", ".join(s.get("anchorText", "") for s in (j.get("skills") or [])[:6]),
                tipo="Freelance " + ("por hora" if j.get("isHourly") else "precio fijo"),
                salario=(j.get("budget") or "").strip(), url="https://www.workana.com/job/" + slug,
                descripcion=_texto(j.get("description")), fecha_pub=_fecha_relativa(j.get("postedDate") or "")))
        if not lista:  # sin sesion Workana muestra ~7 por pagina aunque diga 20
            break
    return out


# ---------- Links de busqueda para portales que no se pueden scrapear ----------
def links_busqueda(q, vaca_muerta=False, freelance=False):
    q = (q or "").strip() or ("vaca muerta" if vaca_muerta else "")
    qq, qp = quote(q), quote_plus(q)
    slug = re.sub(r"[^a-z0-9]+", "-", q.lower()).strip("-")
    if freelance:
        return [
            ("Upwork", f"https://www.upwork.com/nx/search/jobs/?q={qp}&sort=recency"),
            ("Workana", f"https://www.workana.com/jobs?query={qp}&language=es"),
            ("Freelancer", f"https://www.freelancer.com/jobs/?keyword={qp}"),
            ("PeoplePerHour", f"https://www.peopleperhour.com/freelance-jobs?q={qp}"),
        ]
    if vaca_muerta:
        return [
            ("LinkedIn Jobs", f"https://www.linkedin.com/jobs/search/?keywords={qq}&location=Neuqu%C3%A9n%2C%20Argentina"),
            ("Indeed Argentina", f"https://ar.indeed.com/jobs?q={qp}&l=Neuqu%C3%A9n"),
            ("Bumeran", f"https://www.bumeran.com.ar/empleos-busqueda-{slug}.html"),
            ("ZonaJobs", f"https://www.zonajobs.com.ar/empleos-busqueda-{slug}.html"),
            ("Glassdoor", f"https://www.glassdoor.com.ar/Empleo/index.htm?sc.keyword={qp}&locKeyword=Neuqu%C3%A9n"),
        ]
    return [
        ("LinkedIn Jobs (remoto)", f"https://www.linkedin.com/jobs/search/?keywords={qq}&f_WT=2"),
        ("Indeed (remoto)", f"https://www.indeed.com/jobs?q={qp}+remote"),
        ("Glassdoor (remoto)", f"https://www.glassdoor.com/Job/jobs.htm?sc.keyword={qp}&remoteWorkType=1"),
        ("Wellfound", "https://wellfound.com/jobs"),
        ("Google Jobs", f"https://www.google.com/search?q={qp}+remote+jobs&ibp=htl;jobs"),
    ]


FREELANCE = {
    "workana": ("Workana", workana),
    "freelancer": ("Freelancer.com", freelancer_com),
}

REMOTAS = {
    "remoteok": ("RemoteOK", remoteok),
    "remotive": ("Remotive", remotive),
    "weworkremotely": ("We Work Remotely", weworkremotely),
    "himalayas": ("Himalayas", himalayas),
    "jobicy": ("Jobicy", jobicy),
    "workingnomads": ("Working Nomads", workingnomads),
    "arbeitnow": ("Arbeitnow (Europa)", arbeitnow),
}
