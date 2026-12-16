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
  estado TEXT NOT NULL DEFAULT 'nueva',  -- nueva | consultando | confirmada | generada | publicada | rechazada | descartada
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

-- Seguimiento de clientes (15/11/2026): cada consulta es un "caso" que junta cliente +
-- propiedad + captador y avanza por etapas. `eventos` es la línea de tiempo del caso
-- (mensajes del cliente/captador pegados o anotados, notas, cambios de etapa).
CREATE TABLE IF NOT EXISTS casos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cliente_nombre TEXT NOT NULL,
  cliente_wa TEXT,
  canal TEXT NOT NULL DEFAULT 'messenger',   -- messenger | whatsapp | otro
  ref TEXT,                                  -- ID de la propiedad (C21 55535, RE/MAX 143063-214...)
  propiedad TEXT,                            -- descripción corta
  captador_nombre TEXT,
  captador_wa TEXT,
  etapa TEXT NOT NULL DEFAULT 'nuevo',
  visita_en TEXT,                            -- fecha/hora de la visita (ISO local, sin zona)
  nota TEXT,
  origen TEXT,                               -- 'manual' | 'leads.csv' | 'amy' | 'lead-sweep'
  creado TEXT NOT NULL,
  actualizado TEXT NOT NULL,                 -- último movimiento (para las alertas)
  etapa_desde TEXT NOT NULL,                 -- cuándo entró a la etapa actual
  -- Qué busca el cliente (Fase 0, 15/11/2026): con esto se le ofrecen opciones aunque su
  -- propiedad ya no esté disponible.
  busca_operacion TEXT,                      -- alquiler | venta
  busca_tipo TEXT,                           -- Casa, Apartamento o piso... (vacío = cualquiera)
  busca_zonas TEXT,                          -- barrios/ciudades separados por coma
  busca_precio_min INTEGER,                  -- Gs.
  busca_precio_max INTEGER,                  -- Gs.
  busca_dorm_min INTEGER,
  busca_uso TEXT,                            -- vivir | invertir
  opciones_ofrecidas TEXT                    -- refs ya ofrecidas, separadas por coma
);
CREATE INDEX IF NOT EXISTS idx_casos_etapa ON casos(etapa);

CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  caso_id INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
  fecha TEXT NOT NULL,
  quien TEXT NOT NULL,     -- cliente | captador | pablo | amy | sistema
  tipo TEXT NOT NULL,      -- mensaje | nota | etapa
  texto TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eventos_caso ON eventos(caso_id);

-- Busqueda de empleos (27/11/2026): seccion aparte de la de propiedades.
CREATE TABLE IF NOT EXISTS empleos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fuente TEXT NOT NULL,
  id_externo TEXT NOT NULL,
  titulo TEXT NOT NULL,
  empresa TEXT,
  ubicacion TEXT,
  remoto INTEGER NOT NULL DEFAULT 0,
  categoria TEXT,
  tipo TEXT,
  salario TEXT,
  url TEXT,
  descripcion TEXT,
  fecha_pub TEXT,
  estado TEXT NOT NULL DEFAULT 'nuevo',  -- nuevo | interesa | postulado | entrevista | oferta | descartado
  nota TEXT,
  primer_visto TEXT NOT NULL,
  actualizado TEXT NOT NULL,
  UNIQUE(fuente, id_externo)
);
CREATE INDEX IF NOT EXISTS idx_emp_estado ON empleos(estado);

-- Seccion Ingresos con IA (27/11/2026): perfil + respuestas por paso (clave/valor).
CREATE TABLE IF NOT EXISTS ingresos_kv (
  clave TEXT PRIMARY KEY,
  valor TEXT NOT NULL DEFAULT ''
);
