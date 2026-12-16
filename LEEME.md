# Herramienta Marketplace — Century 21 Nova

App web local (Flask) que reemplaza los scripts sueltos de `herramientas\lote*.py`: barre
Century21, RE/MAX, Infocasas y Clasipar, muestra candidatas antes de tocar el disco, y genera las
carpetas de fotos + texto listas para subir a Facebook Marketplace a mano. Trae todo tipo
de inmueble (vivienda, terrenos, locales, oficinas, galpones, campos, cocheras, etc.), no
solo casas y deptos.

## Cómo correrla

```
cd century21nova\herramienta_web
python app.py
```

Abrir `http://127.0.0.1:5000` en el navegador. Solo funciona en esta PC (no hace falta internet
ni exponer nada a la red). También hay `iniciar.bat` que hace lo mismo y abre el navegador solo.

## Instalar en otra PC

**Forma fácil (recomendada, un solo clic):**

1. En la otra PC, abrí el repo en el navegador: `github.com/PabloDavidMoya/herramienta-c21nova`
2. Clic en `instalar.bat` → botón **"Download raw file"** (arriba a la derecha del archivo)
3. Doble clic al `instalar.bat` descargado. Él solo:
   - instala Python si falta (con winget, silencioso)
   - baja el programa a `Escritorio\nova\century21nova\herramienta_web`
   - instala los módulos (flask, requests)
   - crea el icono "C21 Nova" en el escritorio
   - pregunta si querés abrir la herramienta ya

**Forma manual (con git):**

1. Instalar [Python](https://www.python.org/downloads/) marcando **"Add Python to PATH"**,
   y [Git](https://git-scm.com/download/win). Una sola vez.
2. En PowerShell:

   ```
   cd C:\Users\alcan\Desktop\nova\century21nova
   git clone https://github.com/PabloDavidMoya/herramienta-c21nova.git herramienta_web
   cd herramienta_web
   pip install -r requirements.txt
   ```

3. Probar con `iniciar.bat` (o `python app.py`). Sin `data\herramienta.db` arranca con la base
   vacía (se crea sola desde `schema.sql`).
4. **Historial y config**: la base (`data\herramienta.db`) y la API key de Google Maps NO se
   suben al repo (están en `.gitignore` por privacidad). Para llevarlas, copiá por USB/Drive
   la carpeta `data\` completa a la misma ruta en la otra PC.

## Icono en el escritorio

Doble clic a `crear_acceso_directo.bat`: crea "C21 Nova" en el escritorio con el icono
(`herramienta.ico`) y abre la app directamente. Si se cambia la carpeta de lugar, borrar el
acceso y volver a crearlo. El icono se puede regenerar/editando el script (colores, casa,
destellos) con PIL.

## Flujo de uso

1. **Tab Barrido**: elegí fuente (Century21/RE-MAX/Infocasas/Clasipar), operación (alquiler/venta), zona,
   dormitorios/baños (desde-hasta; mismo número en ambos = exacto) y cantidad → "Buscar".
   En "Barrios de Asunción (capital)" se pueden tildar barrios sueltos (Villa Morra, Recoleta...):
   al tildar uno se destilda "Asunción" entera y el barrido trae solo esos barrios. Los barrios
   se cargan en `comun\zonas.py` → `BARRIOS` (las demás zonas ya tienen su lista vacía lista
   para llenar; apenas tengan barrios aparecen solos en el formulario y en Historial).
   Aparece una vista previa de candidatas (nada se descarga todavía).
2. Destildá las que no quieras, poné un nombre de lote (ya viene sugerido) y clic en
   "Generar carpetas para las seleccionadas". Ahí sí se bajan las fotos y se escribe `texto.txt`
   en `fotos\<lote>\<ID>\`, igual que hacían los scripts viejos.
3. Subís manualmente esas carpetas a Marketplace (Facebook no deja publicar por script).
4. **Tab Historial**: se puede filtrar por zona con el desplegable: grupo entero (Todo Gran
   Asunción), una ciudad, Asunción entera o un barrio de Asunción (reconoce variantes como
   "Mcal. López", "Villa Morra, Asunción" o solo "Recoleta") y por dormitorios/baños. Marcá cada propiedad como Publicada / Rechazada / Descartada a medida que
   la subís o Facebook la rechaza. Las que ya tienen un estado así **no vuelven a aparecer** en
   futuros barridos — reemplaza el truco viejo de mirar qué carpetas ya existen.
5. **Tab Captación**: busca en Google Maps negocios de un rubro (inmobiliaria, constructora,
   escribanía...) por zona y arma un listado para contactar: teléfono (link directo a WhatsApp
   con el mensaje de captación si es celular; los fijos llevan ☎), web, rating y link a Maps.
   Se guardan en la base y no se duplican entre búsquedas; marcá Contactado / Interesado /
   Descartado y anotá lo que quieras. "Descargar CSV" lo abre en Excel con los filtros aplicados.
6. **Tab Seguimiento**: cada consulta de un cliente es un *caso* (cliente + propiedad + captador)
   que avanza por etapas: Nuevo → Pidiendo WhatsApp → Consultar captador → Esperando captador →
   Ficha enviada → Visita agendada → Cerrado/Descartado. Arriba, "Para hacer ahora" lista lo que se
   está enfriando (captador sin responder 4 h, cliente sin WhatsApp 24 h, alguien que respondió y
   falta contestarle, visita de mañana...). Al abrir un caso: datos editables (poner la Ref. completa
   solo captador y descripción desde la base), mensajes listos para mandar (se pueden editar; abren
   WhatsApp con el texto o lo copian para pegar en Messenger, y quedan anotados en el caso), y la
   conversación completa, donde se pega lo que respondieron el cliente o el captador.
   WhatsApp NO está conectado: los mensajes salen desde tu WhatsApp con links wa.me. El agente
   lead-sweep anota en los casos vía la API (`/api/casos...`). "Importar leads.csv" trae los leads
   viejos de `base\leads.csv` (no duplica si se aprieta dos veces).
7. **Tab Config**: WhatsApp, firma, tipo de cambio, API key de Google Maps, mensaje de captación
   y demás parámetros, editables sin tocar código.

## Qué NO hace

- No publica en Facebook Marketplace (Facebook bloquea eso por script/API) — solo prepara todo.

## Migración del historial viejo

`migrar_historial_viejo.py` ya se corrió una vez (17/10/2026): cargó las ~298 propiedades que
ya tenían carpeta bajo `fotos\loteN\<ID>\` de los scripts viejos, marcadas como "publicada", para
que el barrido nuevo no las repita. No hace falta volver a correrlo salvo que se borre
`data\herramienta.db` por error.

## Notas técnicas

- Base de datos: `data\herramienta.db` (SQLite, un solo archivo, se crea sola).
- `scrapers\remax.py`: el endpoint de RE/MAX no tenía código vivo en el proyecto, se reconstruyó
  y se probó en vivo el 17/10/2026 (`TransactionTypeUID`: 260 = alquiler, 261 = venta, confirmado
  probando el endpoint real). Si RE/MAX cambia su API y empieza a fallar, el error queda volcado
  en `listados\remax_debug_ultimo.json` para poder ajustar el request.
- Corregido el 10/11/2026: RE/MAX solo leía la primera página (200 avisos) y ahora pagina con
  `skip`; Century21 cortaba en silencio si una página fallaba (barridos incompletos sin aviso) y
  ahora reintenta 3 veces y, si sigue sin responder, muestra el error en pantalla. RE/MAX
  también reintenta: su servidor corta conexiones de a ratos (WinError 10060).
- El filtro de dormitorios/baños se aplica dentro de cada scraper (`filtro_fn`) antes de contar
  el límite, para que un filtro exigente no deje el barrido casi vacío.
- `scrapers\infocasas.py`: no usa Selenium ni la sesión de Chrome de Pablo -- cada página de
  búsqueda (`infocasas.com.py/<venta|alquiler>/<tipo>/<zona>[/paginaN]`) es Next.js
  server-rendered y trae el JSON completo (fotos, WhatsApp del captador, precio, ubicación) en
  un `<script id="__NEXT_DATA__">`, sin necesidad de login (confirmado pidiendo las páginas en
  vivo el 04/11/2026). Infocasas no tiene slug de zona por cada ciudad del Gran Asunción
  (Luque/San Lorenzo/etc. redirigen al Depto. Central entero) -- por eso busca por
  "asuncion" + "central" y filtra ciudad por ciudad con `comun/zonas.py`, igual que las otras
  fuentes.
- Los tipos de propiedad (terreno, local comercial, oficina, galpón/depósito, edificio, campo,
  cochera) están mapeados por fuente en cada `scrapers\*.py` y unificados contra
  `comun\tipos.py` (`es_residencial()` decide si el anuncio exige dormitorios/baños y si el
  texto lleva ese bullet). No existe la categoría "trailer"/casa rodante en ninguno de los 3
  portales, así que no se puede detectar por scraping.
- Los scripts viejos de `herramientas\lote*.py` siguen ahí sin tocar, como referencia.
- `scrapers\clasipar.py` (12/11/2026): Clasipar es HTML server-rendered. El listado por
  categoría y localidad (`/inmuebles/<cat>/localidad:<slug>-<id>`) ya trae operación, precio y
  si lo ofrece un Particular o una Inmobiliaria (va entre paréntesis en el captador); la ficha
  trae un ld+json con coordenadas, dormitorios y baños. El teléfono está oculto detrás del botón
  "Mostrar datos de contacto" y no se automatiza: se mira a mano desde el link. Muchos
  particulares no cargan baños, por eso Clasipar acepta avisos con solo dormitorios. El sitio no
  valida SSL con urllib en Windows (falta certificado intermedio): por eso `comunotos.py` y
  `comun\enlaces.py` usan `requests`.
- Se evaluaron Hendyla (hoy redirige a umarket.com.py, tienda de productos sin inmuebles) y ABC
  Clasificados (`abc.com.py/clasificados` da 404 y el subdominio tiene el certificado vencido):
  ninguno sirve como fuente.
- Captación: `comun\maps.py` usa Google Places API (New) Text Search, 1 consulta facturable por
  cada 20 resultados por zona. Necesita una API key de Google Cloud con "Places API (New)"
  habilitada, cargada en Config. Tabla `contactos` en la misma base (`db.migrar()` la crea sola).
