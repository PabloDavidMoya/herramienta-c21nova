CREATE TABLE IF NOT EXISTS config (
  clave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS propiedades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fuente TEXT NOT NULL,              -- 'century21' | 'remax' | 'infocasas' | 'clasipar'
  id_externo TEXT NOT NULL,
  operacion TEXT NOT NULL,           -- 'venta' | 'alquiler'
  tipo TEXT,
  zona TEXT,
  precio_gs INTEGER,
  precio_original REAL,
  moneda_original TEXT,
  nota_precio TEXT,
  dormitorios INTEGER,
  banos INTEGER,
  m2 REAL,
  fotos_count INTEGER,
  link TEXT,
  captador_nombre TEXT,
  tel_captador TEXT,
  estado TEXT NOT NULL DEFAULT 'nueva',  -- nueva | generada | publicada | rechazada | descartada
  lote TEXT,
  carpeta TEXT,
  datos_json TEXT,
  primer_visto TEXT NOT NULL,
  actualizado TEXT NOT NULL,
  UNIQUE(fuente, id_externo)
);
CREATE INDEX IF NOT EXISTS idx_prop_estado ON propiedades(estado);

CREATE TABLE IF NOT EXISTS barridos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fecha TEXT NOT NULL,
  fuentes TEXT,
  operacion TEXT,
  zonas TEXT,
  cantidad_pedida INTEGER,
  candidatas_encontradas INTEGER
);

CREATE TABLE IF NOT EXISTS contactos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  place_id TEXT NOT NULL UNIQUE,     -- id de Google Maps
  nombre TEXT NOT NULL,
  rubro TEXT,
  zona TEXT,
  direccion TEXT,
  telefono TEXT,
  web TEXT,
  rating REAL,
  resenas INTEGER,
  maps_url TEXT,
  estado TEXT NOT NULL DEFAULT 'pendiente',  -- pendiente | contactado | interesado | descartado
  nota TEXT,
  primer_visto TEXT NOT NULL,
  actualizado TEXT NOT NULL
);
