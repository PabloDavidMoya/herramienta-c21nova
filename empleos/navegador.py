"""Navegador propio de la herramienta para portales que necesitan sesion o JavaScript
(LinkedIn, Indeed, Bumeran, ZonaJobs, Glassdoor) - 27/11/2026.

Usa Playwright con TU Chrome instalado y un perfil guardado en data\\perfil_empleos: te logueas
una vez con el boton "Iniciar sesion" de cada portal y la sesion queda guardada para los
proximos barridos. La herramienta nunca ve ni guarda contrasenas: las escribis vos en la
ventana de Chrome.

El perfil solo puede abrirlo un Chrome a la vez, por eso hay un candado: mientras la ventana
de login esta abierta no se puede barrer, y viceversa.
El barrido abre una ventana visible (no headless): los portales bloquean mas lo headless y
asi, si aparece un captcha, lo resolves vos.
"""
import os
import random
import threading
import time

from config import BASE_DIR

PERFIL = os.path.join(BASE_DIR, "data", "perfil_empleos")
_candado = threading.Lock()

LOGIN_URL = {
    "linkedin": "https://www.linkedin.com/login",
    "indeed": "https://secure.indeed.com/auth",
    "glassdoor": "https://www.glassdoor.com/profile/login_input.htm",
    "bumeran": "https://www.bumeran.com.ar/",
    "zonajobs": "https://www.zonajobs.com.ar/",
}


class Ocupado(Exception):
    pass


def _contexto(pw):
    os.makedirs(PERFIL, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        PERFIL, channel="chrome", headless=False, viewport={"width": 1280, "height": 860},
        locale="es-AR", no_viewport=False)


def pausa(a=1.5, b=3.5):
    time.sleep(random.uniform(a, b))


def barrer(tareas):
    """tareas: lista de (clave, funcion(page) -> lista de empleos). Devuelve
    ({clave: lista}, {clave: error})."""
    from playwright.sync_api import sync_playwright
    if not _candado.acquire(blocking=False):
        raise Ocupado("Hay otra ventana del navegador de empleos abierta (login o barrido en curso). Cerrala y reintentá.")
    datos, errores = {}, {}
    try:
        with sync_playwright() as pw:
            ctx = _contexto(pw)
            try:
                page = ctx.new_page()
                for clave, fn in tareas:
                    try:
                        datos[clave] = fn(page)
                    except Exception as e:
                        datos[clave] = []
                        errores[clave] = f"{type(e).__name__}: {e}"[:240]
                    pausa(2, 4)
            finally:
                ctx.close()
    finally:
        _candado.release()
    return datos, errores


def abrir_login(portal):
    """Abre Chrome en la pagina de login y espera en segundo plano a que lo cierres."""
    url = LOGIN_URL.get(portal)
    if not url:
        raise ValueError("portal desconocido")
    if _candado.locked():
        raise Ocupado("Ya hay una ventana del navegador de empleos abierta.")

    def correr():
        from playwright.sync_api import sync_playwright
        with _candado:
            try:
                with sync_playwright() as pw:
                    ctx = _contexto(pw)
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    page.goto(url)
                    while ctx.pages:  # hasta que el usuario cierre la ventana
                        time.sleep(1)
                        try:
                            ctx.pages[0].title()
                        except Exception:
                            break
                    ctx.close()
            except Exception:
                pass

    threading.Thread(target=correr, daemon=True).start()
