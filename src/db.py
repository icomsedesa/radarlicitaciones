"""Esquema y acceso a la base de datos.

Local (default): SQLite en `data/licitaciones.db`, via el modulo estandar
`sqlite3`. Si estan definidas `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN`
(en el entorno o en un `.env` -- ver `src/db_turso.py`), se conecta en
cambio a esa base remota en Turso, con el mismo esquema y las mismas
consultas -- ver `db_turso.TursoConnection`, un shim que imita lo minimo
de la API de `sqlite3` que este archivo usa."""
import re
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

from src import db_turso

load_dotenv()

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "licitaciones.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS licitaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fuente TEXT NOT NULL,
    numero_proceso TEXT NOT NULL,
    titulo TEXT,
    descripcion TEXT,
    organismo TEXT,
    jurisdiccion TEXT,
    tipo_procedimiento TEXT,
    fecha_publicacion TEXT,
    fecha_apertura TEXT,
    monto_estimado REAL,
    moneda TEXT,
    estado TEXT,
    proveedor_adjudicado TEXT,
    monto_adjudicado REAL,
    url TEXT,
    actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(fuente, numero_proceso)
);
CREATE INDEX IF NOT EXISTS idx_licitaciones_organismo ON licitaciones(organismo);
CREATE INDEX IF NOT EXISTS idx_licitaciones_fecha_apertura ON licitaciones(fecha_apertura);
CREATE INDEX IF NOT EXISTS idx_licitaciones_fuente ON licitaciones(fuente);

CREATE TABLE IF NOT EXISTS licitacion_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    licitacion_id INTEGER NOT NULL REFERENCES licitaciones(id) ON DELETE CASCADE,
    numero_renglon TEXT,
    codigo_item TEXT,
    descripcion TEXT,
    cantidad REAL,
    unidad TEXT,
    precio_unitario REAL,
    moneda TEXT,
    clasificacion TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_licitacion ON licitacion_items(licitacion_id);
CREATE INDEX IF NOT EXISTS idx_items_descripcion ON licitacion_items(descripcion);

CREATE TABLE IF NOT EXISTS licitacion_ofertas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    licitacion_id INTEGER NOT NULL REFERENCES licitaciones(id) ON DELETE CASCADE,
    proveedor TEXT,
    cuit TEXT,
    monto REAL,
    moneda TEXT,
    fecha_oferta TEXT,
    es_ganadora INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ofertas_licitacion ON licitacion_ofertas(licitacion_id);
CREATE INDEX IF NOT EXISTS idx_ofertas_proveedor ON licitacion_ofertas(proveedor);

CREATE TABLE IF NOT EXISTS credenciales_portal (
    portal TEXT PRIMARY KEY,
    usuario TEXT,
    password_cifrada BLOB,
    actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS palabras_clave (
    palabra TEXT PRIMARY KEY,
    creado_en TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Donde aparecio cada palabra clave dentro del texto de un proceso (no de
-- los renglones). Solo se guarda un fragmento corto, nunca el texto entero.
CREATE TABLE IF NOT EXISTS coincidencias (
    licitacion_id INTEGER NOT NULL REFERENCES licitaciones(id) ON DELETE CASCADE,
    palabra TEXT NOT NULL,
    origen TEXT NOT NULL DEFAULT 'documento',
    fragmento TEXT,
    PRIMARY KEY (licitacion_id, palabra, origen)
);

-- Procesos cuyo detalle (renglones + texto) ya se leyo, y con que lista de
-- palabras clave: si la lista cambia, se vuelven a revisar.
CREATE TABLE IF NOT EXISTS detalle_leido (
    licitacion_id INTEGER PRIMARY KEY REFERENCES licitaciones(id) ON DELETE CASCADE,
    leido_en TEXT DEFAULT CURRENT_TIMESTAMP,
    palabras_hash TEXT
);

-- Cotizaciones de IcomSalud enviadas a procesos (leidas de Oppen): sirven
-- para saber en que procesos PARTICIPAMOS. `referencia` es el campo
-- Referencia de la cotizacion (normalmente el N° de proceso); licitacion_id
-- queda NULL mientras no se pueda vincular con un proceso del radar.
CREATE TABLE IF NOT EXISTS participaciones (
    oppen_ser_nr INTEGER PRIMARY KEY,
    fecha TEXT,
    cliente_codigo TEXT,
    cliente TEXT,
    referencia TEXT,
    estado INTEGER,
    total REAL,
    moneda TEXT,
    fecha_aceptada TEXT,
    licitacion_id INTEGER,
    actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_participaciones_lic ON participaciones(licitacion_id);

-- Ordenes de compra de los procesos adjudicados (lo adjudicado, total y por
-- renglon). Un proceso puede tener varias OC (adjudicacion parcial).
CREATE TABLE IF NOT EXISTS ordenes_compra (
    licitacion_id INTEGER NOT NULL REFERENCES licitaciones(id) ON DELETE CASCADE,
    numero_oc TEXT NOT NULL,
    proveedor TEXT,
    cuit TEXT,
    importe_total REAL,
    moneda TEXT,
    fecha TEXT,
    PRIMARY KEY (licitacion_id, numero_oc)
);
CREATE TABLE IF NOT EXISTS oc_renglones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    licitacion_id INTEGER NOT NULL REFERENCES licitaciones(id) ON DELETE CASCADE,
    numero_oc TEXT NOT NULL,
    numero_renglon TEXT,
    codigo_item TEXT,
    descripcion TEXT,
    cantidad REAL,
    unidad TEXT,
    precio_unitario REAL,
    total REAL,
    moneda TEXT
);
CREATE INDEX IF NOT EXISTS idx_oc_renglones_lic ON oc_renglones(licitacion_id);

-- Resultado de la ultima ingesta por fuente: si fallo, el buscador avisa
-- al filtrar por esa fuente (los datos mostrados pueden estar viejos).
CREATE TABLE IF NOT EXISTS estado_fuentes (
    fuente TEXT PRIMARY KEY,
    ultimo_ok TEXT,
    ultimo_error TEXT,
    mensaje TEXT
);
"""

UPSERT_SQL = """
INSERT INTO licitaciones (
    fuente, numero_proceso, titulo, descripcion, organismo, jurisdiccion,
    tipo_procedimiento, fecha_publicacion, fecha_apertura, monto_estimado,
    moneda, estado, proveedor_adjudicado, monto_adjudicado, url
) VALUES (
    :fuente, :numero_proceso, :titulo, :descripcion, :organismo, :jurisdiccion,
    :tipo_procedimiento, :fecha_publicacion, :fecha_apertura, :monto_estimado,
    :moneda, :estado, :proveedor_adjudicado, :monto_adjudicado, :url
)
ON CONFLICT(fuente, numero_proceso) DO UPDATE SET
    titulo=excluded.titulo, descripcion=excluded.descripcion, organismo=excluded.organismo,
    jurisdiccion=excluded.jurisdiccion, tipo_procedimiento=excluded.tipo_procedimiento,
    fecha_publicacion=excluded.fecha_publicacion, fecha_apertura=excluded.fecha_apertura,
    monto_estimado=excluded.monto_estimado, moneda=excluded.moneda, estado=excluded.estado,
    proveedor_adjudicado=excluded.proveedor_adjudicado, monto_adjudicado=excluded.monto_adjudicado,
    url=excluded.url, actualizado_en=CURRENT_TIMESTAMP
WHERE titulo IS NOT excluded.titulo OR descripcion IS NOT excluded.descripcion
   OR organismo IS NOT excluded.organismo OR jurisdiccion IS NOT excluded.jurisdiccion
   OR tipo_procedimiento IS NOT excluded.tipo_procedimiento
   OR fecha_publicacion IS NOT excluded.fecha_publicacion
   OR fecha_apertura IS NOT excluded.fecha_apertura
   OR monto_estimado IS NOT excluded.monto_estimado OR moneda IS NOT excluded.moneda
   OR estado IS NOT excluded.estado
   OR proveedor_adjudicado IS NOT excluded.proveedor_adjudicado
   OR monto_adjudicado IS NOT excluded.monto_adjudicado OR url IS NOT excluded.url;
"""
# El WHERE evita reescribir filas que no cambiaron: en Turso cada fila
# escrita (tabla + indices) cuenta contra la cuota mensual, y reescribir
# ~130 mil filas por dia agoto el plan gratuito (dic-2026: "SQL write
# operations are forbidden") y dejo el sitio con error 500.


COLUMNAS_UPSERT = tuple(dict.fromkeys(re.findall(r":(\w+)", UPSERT_SQL)))


def _solo_columnas(row):
    """Turso rechaza el execute si el dict trae claves de mas que no estan
    en el SQL ("Number of arguments mismatch: expected 15, got 16" -- hacia
    fallar PAMI) -- se proyecta a las columnas que realmente usa el UPSERT."""
    return {k: row.get(k) for k in COLUMNAS_UPSERT}


_ESQUEMA_LISTO = False


def get_connection():
    global _ESQUEMA_LISTO
    conn = db_turso.conectar_desde_env()
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
    if not _ESQUEMA_LISTO:
        # Una sola vez por proceso, y tolerante a fallos: si la base esta en
        # solo-lectura (cuota de escrituras agotada) el sitio igual tiene
        # que poder leer y mostrar datos en vez de dar error 500.
        try:
            conn.executescript(SCHEMA)
            _migrar(conn)
            _ESQUEMA_LISTO = True
        except Exception as e:
            print(f"(esquema no verificado, base de solo lectura?): {str(e)[:120]}")
    return conn


def _migrar(conn):
    """Cambios de esquema sobre tablas que ya existen en produccion
    (CREATE TABLE IF NOT EXISTS no agrega columnas nuevas)."""
    cols = {r["name"] for r in conn.execute("SELECT name FROM pragma_table_info('licitacion_ofertas')").fetchall()}
    if "origen" not in cols:
        # NULL = cuadro comparativo / acta (todas las ofertas);
        # 'orden_compra' = solo el adjudicatario, tomado de la OC publica.
        conn.execute("ALTER TABLE licitacion_ofertas ADD COLUMN origen TEXT")
        conn.commit()


def upsert_many(conn, rows):
    """rows: lista de dicts con las claves del esquema `licitaciones` (sin items)."""
    if not rows:
        return 0
    conn.executemany(UPSERT_SQL, [_solo_columnas(r) for r in rows])
    conn.commit()
    return len(rows)


def upsert_with_items(conn, rows):
    """rows: lista de dicts con las claves de `licitaciones` + opcionalmente 'items'
    (lista de dicts con numero_renglon/codigo_item/descripcion/cantidad/unidad/
    precio_unitario/moneda/clasificacion). Reemplaza los items existentes de cada
    licitacion afectada. Devuelve (n_licitaciones, n_items)."""
    # En lotes (executemany): contra Turso cada statement suelto es un
    # round-trip HTTP, y hacerlo de a uno (5000 licitaciones + decenas de
    # miles de renglones) tardaba mas de una hora y se comia el timeout del
    # workflow, dejando sin correr al resto de las fuentes.
    rows = list(rows)
    if not rows:
        return 0, 0
    items_por_clave = {}
    for row in rows:
        items = row.pop("items", None)
        if items is not None:
            items_por_clave[(row["fuente"], row["numero_proceso"])] = items

    conn.executemany(UPSERT_SQL, [_solo_columnas(r) for r in rows])

    if not items_por_clave:
        conn.commit()
        return len(rows), 0

    fuentes = sorted({f for f, _ in items_por_clave})
    marcas = ",".join("?" for _ in fuentes)
    ids = {
        (r["fuente"], r["numero_proceso"]): r["id"]
        for r in conn.execute(
            f"SELECT id, fuente, numero_proceso FROM licitaciones WHERE fuente IN ({marcas})",
            fuentes,
        ).fetchall()
    }

    # Renglones: solo se reescriben los de licitaciones cuya cantidad de
    # renglones cambio (reescribir todo cada dia gasta la cuota de escrituras).
    cuentas = {
        r["licitacion_id"]: r["c"]
        for r in conn.execute(
            "SELECT licitacion_id, COUNT(*) c FROM licitacion_items GROUP BY licitacion_id"
        ).fetchall()
    }

    ids_afectados = []
    filas_items = []
    for clave, items in items_por_clave.items():
        licitacion_id = ids.get(clave)
        if licitacion_id is None:
            continue
        if cuentas.get(licitacion_id, 0) == len(items):
            continue
        ids_afectados.append((licitacion_id,))
        for item in items:
            filas_items.append((
                licitacion_id,
                item.get("numero_renglon"),
                item.get("codigo_item"),
                item.get("descripcion"),
                item.get("cantidad"),
                item.get("unidad"),
                item.get("precio_unitario"),
                item.get("moneda"),
                item.get("clasificacion"),
            ))

    conn.executemany("DELETE FROM licitacion_items WHERE licitacion_id=?", ids_afectados)
    conn.executemany(
        """INSERT INTO licitacion_items
           (licitacion_id, numero_renglon, codigo_item, descripcion,
            cantidad, unidad, precio_unitario, moneda, clasificacion)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        filas_items,
    )
    conn.commit()
    return len(rows), len(filas_items)


REFRESH_ESTADO_SQL = """
UPDATE licitaciones SET
    estado = :estado,
    fecha_apertura = :fecha_apertura,
    titulo = :titulo,
    organismo = :organismo,
    tipo_procedimiento = :tipo_procedimiento,
    actualizado_en = CURRENT_TIMESTAMP
WHERE fuente = :fuente AND numero_proceso = :numero_proceso
"""


CAMPOS_REFRESH_ESTADO = (
    "estado", "fecha_apertura", "titulo", "organismo", "tipo_procedimiento",
    "fuente", "numero_proceso",
)


def upsert_live_estado(conn, rows):
    """Para conectores 'en vivo' que solo traen estado/fecha/titulo (no monto
    ni descripcion, p.ej. comprar_ar_live): si la licitacion ya existe (por
    la carga masiva del CSV) actualiza solo esos campos sin pisar monto/
    descripcion; si no existe, la inserta con lo que hay disponible.
    Solo escribe lo que cambio (ver nota en UPSERT_SQL sobre la cuota de
    escrituras). Devuelve (n_actualizadas, n_insertadas): "actualizadas" =
    las que ya existian (hayan cambiado o no)."""
    rows = list(rows)
    if not rows:
        return 0, 0
    campos_cmp = ("estado", "fecha_apertura", "titulo", "organismo", "tipo_procedimiento")

    por_fuente = {}
    for r in rows:
        por_fuente.setdefault(r["fuente"], set()).add(r["numero_proceso"])
    existentes = {}
    for fuente, nums in por_fuente.items():
        nums = sorted(nums)
        for k in range(0, len(nums), 400):
            lote = nums[k:k + 400]
            marcas = ",".join("?" for _ in lote)
            for e in conn.execute(
                f"""SELECT fuente, numero_proceso, estado, fecha_apertura, titulo, organismo,
                           tipo_procedimiento
                    FROM licitaciones WHERE fuente = ? AND numero_proceso IN ({marcas})""",
                [fuente, *lote],
            ).fetchall():
                existentes[(e["fuente"], e["numero_proceso"])] = e

    # Turso (a diferencia de sqlite3 local) rechaza el execute si el dict de
    # params trae claves de mas -- se filtra a las que hacen falta.
    actualizar, insertar, vistos = [], [], set()
    n_existentes = 0
    for row in rows:
        clave = (row["fuente"], row["numero_proceso"])
        if clave in vistos:
            continue
        vistos.add(clave)
        e = existentes.get(clave)
        if e is None:
            insertar.append({k: row.get(k) for k in COLUMNAS_UPSERT})
            continue
        n_existentes += 1
        if any(e[c] != row.get(c) for c in campos_cmp):
            actualizar.append({k: row.get(k) for k in CAMPOS_REFRESH_ESTADO})

    if actualizar:
        conn.executemany(REFRESH_ESTADO_SQL, actualizar)
    if insertar:
        conn.executemany(UPSERT_SQL, insertar)
    conn.commit()
    return n_existentes, len(insertar)


def set_items(conn, fuente, numero_proceso, items, url=None):
    """Reemplaza los items de una licitacion ya existente (identificada por
    fuente+numero_proceso), sin tocar el resto de sus campos (salvo `url`,
    si se pasa). Devuelve False si la licitacion no existe."""
    cur = conn.execute(
        "SELECT id FROM licitaciones WHERE fuente=? AND numero_proceso=?",
        (fuente, numero_proceso),
    )
    row = cur.fetchone()
    if not row:
        return False
    licitacion_id = row["id"]
    if url:
        conn.execute("UPDATE licitaciones SET url=? WHERE id=?", (url, licitacion_id))
    conn.execute("DELETE FROM licitacion_items WHERE licitacion_id=?", (licitacion_id,))
    for item in items:
        conn.execute(
            """INSERT INTO licitacion_items
               (licitacion_id, numero_renglon, codigo_item, descripcion,
                cantidad, unidad, precio_unitario, moneda, clasificacion)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                licitacion_id,
                item.get("numero_renglon"),
                item.get("codigo_item"),
                item.get("descripcion"),
                item.get("cantidad"),
                item.get("unidad"),
                item.get("precio_unitario"),
                item.get("moneda"),
                item.get("clasificacion"),
            ),
        )
    conn.commit()
    return True


def procesos_para_detalle(conn, fuente, palabras_hash, limite=150, horizonte_dias=400):
    """[(licitacion_id, numero_proceso)] de procesos vigentes de `fuente`
    cuyo detalle falta leer (nunca leido, o leido con otra lista de palabras
    clave), los de apertura mas cercana primero. COMPR.AR usa ademas
    `estado='Publicado'` porque su CSV masivo trae fechas placeholder."""
    if fuente == "comprar_ar":
        vigente = ("(l.estado = 'Publicado' OR (julianday(l.fecha_apertura) > julianday('now') "
                   "AND julianday(l.fecha_apertura) < julianday('now') + 180))")
    else:
        vigente = (f"(julianday(l.fecha_apertura) > julianday('now') "
                   f"AND julianday(l.fecha_apertura) < julianday('now') + {int(horizonte_dias)})")
    rows = conn.execute(
        f"""
        SELECT l.id, l.numero_proceso FROM licitaciones l
        LEFT JOIN detalle_leido d ON d.licitacion_id = l.id
        WHERE l.fuente = ? AND {vigente}
          AND (d.licitacion_id IS NULL OR d.palabras_hash IS NOT ?)
        ORDER BY l.fecha_apertura ASC
        LIMIT ?
        """,
        (fuente, palabras_hash, int(limite)),
    ).fetchall()
    return [(r["id"], r["numero_proceso"]) for r in rows]


def guardar_detalle(conn, fuente, numero_proceso, licitacion_id, items, coincidencias,
                    palabras_hash, url=None):
    """Guarda lo leido del detalle de un proceso: renglones (solo si cambio
    la cantidad, para no reescribir de mas), coincidencias de palabras clave
    (solo si cambiaron) y la marca de 'ya leido'. `coincidencias` es una
    lista [(palabra, fragmento)]."""
    n_actual = conn.execute(
        "SELECT COUNT(*) c FROM licitacion_items WHERE licitacion_id=?", (licitacion_id,)
    ).fetchone()["c"]
    if items and len(items) != n_actual:
        set_items(conn, fuente, numero_proceso, items, url=url)
    elif url:
        conn.execute("UPDATE licitaciones SET url=? WHERE id=? AND url IS NOT ?", (url, licitacion_id, url))

    previas = {
        r["palabra"]: r["fragmento"]
        for r in conn.execute(
            "SELECT palabra, fragmento FROM coincidencias WHERE licitacion_id=? AND origen='documento'",
            (licitacion_id,),
        ).fetchall()
    }
    nuevas = dict(coincidencias)
    if set(previas) != set(nuevas):
        conn.execute("DELETE FROM coincidencias WHERE licitacion_id=? AND origen='documento'", (licitacion_id,))
        for palabra, fragmento in nuevas.items():
            conn.execute(
                "INSERT INTO coincidencias (licitacion_id, palabra, origen, fragmento) VALUES (?, ?, 'documento', ?)",
                (licitacion_id, palabra, fragmento),
            )
    conn.execute(
        """
        INSERT INTO detalle_leido (licitacion_id, palabras_hash) VALUES (?, ?)
        ON CONFLICT(licitacion_id) DO UPDATE SET palabras_hash=excluded.palabras_hash,
            leido_en=CURRENT_TIMESTAMP
        """,
        (licitacion_id, palabras_hash),
    )
    conn.commit()


ESTADOS_COTIZACION = {
    5: "Enviado", 1: "En negociación", 2: "Aceptado", 3: "Rechazado", 4: "Vencido",
}

_RE_NUMERO_PROCESO = re.compile(r"\b(\d{1,5}-\d{1,5}-[A-Z]{2,5}\d{2})\b")


# Una cotizacion "participa" en una licitacion solo si su Referencia es un
# proceso licitatorio (en Oppen tambien se cotiza fuera de licitaciones:
# compras directas, texto libre como "SIN FECHA CX" o "HTAL DEL NIÑO"...).
_RE_PROCESO_LARGO = re.compile(r"\b\d{1,5}(?:/\d+)?-\d{1,6}-[A-Z]{2,5}\d{2}\b")  # 423-4330-CME26
_RE_NUMERO_ANIO = re.compile(r"(?<![\d/])\d{1,6}\s*/\s*(?:20)?\d{2}(?![\d/])")  # C.A. 140/2026, P.A. 20/27


def es_referencia_licitatoria(referencia):
    """True si la Referencia tiene forma de proceso licitatorio: numero de
    proceso de BAC/COMPR.AR (423-4330-CME26) o 'tipo numero/año' (C.A.
    140/2026, P.A. 20/2027, LIC. PRIV. 58/2027). Una fecha (10/12/2026) no."""
    ref = (referencia or "").upper().strip()
    if not ref:
        return False
    return bool(_RE_PROCESO_LARGO.search(ref) or _RE_NUMERO_ANIO.search(ref))


def _clave_ref(texto):
    """'P.A. 20/2027' y 'PA 20-2027' -> 'PA202027': solo letras y numeros."""
    return re.sub(r"[^A-Z0-9]", "", (texto or "").upper())


def _sin_tildes(texto):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (texto or "").upper()) if unicodedata.category(c) != "Mn")


_RE_PAMI_NUM = re.compile(r"^(\d+)/(\d{2,4})(?:-\d+)?$")  # 140/2026 | 140/26-664029


def _indice_procesos(conn):
    """(exacto, normal, pami):
      exacto  {numero_proceso en mayusculas: licitacion_id}
      normal  {clave normalizada: id}
      pami    {(numero, año de 2 cifras): [{id, fuente, titulo, apertura}]}
    Si un mismo numero existe en varias fuentes se prefiere BAC / COMPR.AR."""
    prioridad = {"bac": 0, "comprar_ar": 1}
    exacto, normal, pami = {}, {}, {}
    filas = conn.execute("SELECT id, fuente, numero_proceso, titulo, fecha_apertura FROM licitaciones").fetchall()
    for r in sorted(filas, key=lambda r: prioridad.get(r["fuente"], 9)):
        num = (r["numero_proceso"] or "").strip().upper()
        if not num:
            continue
        exacto.setdefault(num, r["id"])
        normal.setdefault(_clave_ref(num), r["id"])
        if (r["fuente"] or "").startswith("pami"):
            m = _RE_PAMI_NUM.match(num)
            if m:
                pami.setdefault((int(m.group(1)), int(m.group(2)[-2:])), []).append({
                    "id": r["id"], "fuente": r["fuente"], "titulo": _sin_tildes(r["titulo"]),
                    "apertura": (r["fecha_apertura"] or "")[:10],
                })
    return exacto, normal, pami


# Tipo de procedimiento que figura en la Referencia ("C.A. 140/2026") ->
# texto que aparece en el titulo del proceso de PAMI ("Compulsa Abreviada 140/26").
_TIPOS_PAMI = (
    (("LICPRIV", "LPRIV", "LPR", "LP RIV"), "LICITACION PRIVADA"),
    (("LICPUB", "LPUB", "LPU", "LP"), "LICITACION PUBLICA"),
    (("CAM", "CA", "COMPULSA"), "COMPULSA ABREVIADA"),
    (("CDI", "CD"), "CONTRATACION DIRECTA"),
)


def _tipo_pami(ref):
    letras = re.sub(r"[^A-Z]", "", _sin_tildes(re.split(r"\d", ref, 1)[0]))
    for prefijos, titulo in _TIPOS_PAMI:
        if any(letras.startswith(p) for p in prefijos):
            return titulo
    return None


def _dias(desde, hasta):
    from datetime import date
    try:
        return (date.fromisoformat(hasta) - date.fromisoformat(desde)).days
    except ValueError:
        return None


def _vincular_pami(referencia, cliente, fecha, indice_pami):
    """Vinculo de cotizaciones a PAMI. El radar guarda '140/26-664029' con el
    tipo en el titulo, y un mismo numero se repite entre UGL, asi que se
    exige un candidato UNICO tras filtrar por tipo y por fecha (la apertura
    queda entre 15 dias antes y 120 despues de la cotizacion). Ambiguo -> None."""
    cli = _sin_tildes(cliente)
    if not ("PAMI" in cli or "SERVICIOS SOCIALES PARA JUBILADOS" in cli or "INSSJP" in cli):
        return None
    m = _RE_NUMERO_ANIO.search((referencia or "").upper())
    if not m:
        return None
    numero, anio = re.match(r"\s*(\d+)\s*/\s*(\d+)", m.group(0)).groups()
    candidatos = indice_pami.get((int(numero), int(anio[-2:])), [])
    tipo = _tipo_pami(referencia.upper())
    if tipo:
        candidatos = [c for c in candidatos if tipo in c["titulo"]]
    if fecha:
        candidatos = [c for c in candidatos
                      if c["apertura"] and -15 <= (_dias(fecha[:10], c["apertura"]) or -999) <= 120]
    return candidatos[0]["id"] if len(candidatos) == 1 else None


def vincular_referencia(referencia, indice, cliente=None, fecha=None):
    """licitacion_id del proceso al que apunta la Referencia de la cotizacion,
    o None. Primero busca un numero con forma de proceso de BAC/COMPR.AR
    (p.ej. 423-4330-CME26); despues, para clientes PAMI, por numero/año/tipo
    (ver _vincular_pami); y por ultimo compara la referencia entera
    normalizada."""
    exacto, normal, pami = indice
    ref = (referencia or "").strip().upper()
    if not ref:
        return None
    m = _RE_NUMERO_PROCESO.search(ref)
    if m and m.group(1) in exacto:
        return exacto[m.group(1)]
    if ref in exacto:
        return exacto[ref]
    de_pami = _vincular_pami(ref, cliente, fecha, pami)
    if de_pami:
        return de_pami
    clave = _clave_ref(ref)
    return normal.get(clave) if len(clave) >= 6 else None


def sincronizar_participaciones(conn, cotizaciones):
    """Carga las cotizaciones de Oppen (dicts con SerNr, TransDate, CustCode,
    CustName, RefStr, Status, Total, Currency, AcceptedDate) cuya Referencia
    es un proceso licitatorio (ver es_referencia_licitatoria), y las vincula
    con los procesos del radar. Las demas se ignoran, y se borran las que ya
    no corresponden (cotizacion que dejo de ser licitatoria o de estar
    vigente en Oppen). Solo escribe lo que cambio (cuota de Turso) y
    reintenta vincular las que quedaron sin proceso. Devuelve
    (n_licitatorias, n_vinculadas, n_escritas, n_descartadas)."""
    cotizaciones = list(cotizaciones)
    indice = _indice_procesos(conn)
    actuales = {
        r["oppen_ser_nr"]: r
        for r in conn.execute("SELECT * FROM participaciones").fetchall()
    }
    escritas = vinculadas = descartadas = 0
    validas = set()
    for c in cotizaciones:
        ser = c.get("SerNr")
        if ser is None:
            continue
        lic_id = vincular_referencia(c.get("RefStr"), indice, c.get("CustName"), c.get("TransDate"))
        if not (lic_id or es_referencia_licitatoria(c.get("RefStr"))):
            descartadas += 1
            continue
        validas.add(ser)
        vinculadas += 1 if lic_id else 0
        nuevo = (
            c.get("TransDate"), c.get("CustCode"), c.get("CustName"), c.get("RefStr"),
            c.get("Status"), c.get("Total"), c.get("Currency"), c.get("AcceptedDate"), lic_id,
        )
        previo = actuales.get(ser)
        if previo is not None and (
            previo["fecha"], previo["cliente_codigo"], previo["cliente"], previo["referencia"],
            previo["estado"], previo["total"], previo["moneda"], previo["fecha_aceptada"],
            previo["licitacion_id"],
        ) == nuevo:
            continue
        conn.execute(
            """INSERT INTO participaciones
               (oppen_ser_nr, fecha, cliente_codigo, cliente, referencia, estado, total,
                moneda, fecha_aceptada, licitacion_id, actualizado_en)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(oppen_ser_nr) DO UPDATE SET
                 fecha=excluded.fecha, cliente_codigo=excluded.cliente_codigo,
                 cliente=excluded.cliente, referencia=excluded.referencia,
                 estado=excluded.estado, total=excluded.total, moneda=excluded.moneda,
                 fecha_aceptada=excluded.fecha_aceptada, licitacion_id=excluded.licitacion_id,
                 actualizado_en=CURRENT_TIMESTAMP""",
            (ser,) + nuevo,
        )
        escritas += 1
    if cotizaciones:
        sobrantes = [(ser,) for ser in actuales if ser not in validas]
        if sobrantes:
            conn.executemany("DELETE FROM participaciones WHERE oppen_ser_nr = ?", sobrantes)
    conn.commit()
    return len(validas), vinculadas, escritas, descartadas


def revincular_participaciones(conn):
    """Vuelve a intentar vincular las cotizaciones sin proceso (porque el
    proceso se ingesto despues de la cotizacion). Devuelve cuantas vinculo."""
    pendientes = conn.execute(
        "SELECT oppen_ser_nr, referencia, cliente, fecha FROM participaciones WHERE licitacion_id IS NULL"
    ).fetchall()
    if not pendientes:
        return 0
    indice = _indice_procesos(conn)
    n = 0
    for r in pendientes:
        lic_id = vincular_referencia(r["referencia"], indice, r["cliente"], r["fecha"])
        if lic_id:
            conn.execute("UPDATE participaciones SET licitacion_id=? WHERE oppen_ser_nr=?",
                         (lic_id, r["oppen_ser_nr"]))
            n += 1
    conn.commit()
    return n


def resumen_participaciones(conn, anio=None):
    """Cotizado por estado (solo ARS; el resto se informa aparte) y adjudicado
    por orden de compra a IcomSalud. Devuelve un dict con:
      por_estado   {estado: {"n": cotizaciones, "monto": suma}}
      otras_monedas  cotizaciones en otra moneda (excluidas de los montos)
      anios        anios con cotizaciones (para el selector)
      oc_nuestras  {"n": procesos, "monto": suma} de OC adjudicadas a nuestros CUIT"""
    resultado = {"por_estado": {}, "otras_monedas": 0, "anios": [], "oc_nuestras": {"n": 0, "monto": 0.0}}
    try:
        resultado["anios"] = [r["a"] for r in conn.execute(
            "SELECT DISTINCT substr(fecha, 1, 4) a FROM participaciones WHERE fecha IS NOT NULL ORDER BY a DESC"
        ).fetchall() if r["a"]]
        filtro, params = "", {}
        if anio:
            filtro, params = "AND substr(fecha, 1, 4) = :anio", {"anio": str(anio)}
        for r in conn.execute(
            f"""SELECT estado, COALESCE(moneda, 'ARS') moneda, COUNT(*) n, SUM(total) monto
                FROM participaciones WHERE 1=1 {filtro} GROUP BY estado, COALESCE(moneda, 'ARS')""",
            params,
        ).fetchall():
            if r["moneda"] != "ARS":
                resultado["otras_monedas"] += r["n"]
                continue
            d = resultado["por_estado"].setdefault(r["estado"], {"n": 0, "monto": 0.0})
            d["n"] += r["n"]
            d["monto"] += r["monto"] or 0.0
    except Exception:
        return resultado
    try:
        procesos = set()
        for r in conn.execute("SELECT licitacion_id, cuit, importe_total, moneda, fecha FROM ordenes_compra").fetchall():
            if not es_nuestro_cuit(r["cuit"]) or (r["moneda"] or "ARS") != "ARS":
                continue
            if anio and (r["fecha"] or "")[-4:] != str(anio):
                continue
            procesos.add(r["licitacion_id"])
            resultado["oc_nuestras"]["monto"] += r["importe_total"] or 0.0
        resultado["oc_nuestras"]["n"] = len(procesos)
    except Exception:
        pass
    return resultado


def tiene_participaciones(conn):
    """True si ya se cargaron cotizaciones de Oppen (la tabla existe y no
    esta vacia). Mientras no, no se filtra nada por 'participamos'."""
    try:
        return conn.execute("SELECT 1 FROM participaciones LIMIT 1").fetchone() is not None
    except Exception:
        return False


def tiene_coincidencias(conn):
    """True si la tabla `coincidencias` existe (en una base en solo lectura
    que todavia no la creo, las consultas no deben referenciarla)."""
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='coincidencias'"
    ).fetchone() is not None


def get_coincidencias(conn, licitacion_id):
    try:
        return conn.execute(
            "SELECT palabra, origen, fragmento FROM coincidencias WHERE licitacion_id=? ORDER BY palabra",
            (licitacion_id,),
        ).fetchall()
    except Exception:
        return []


def get_items(conn, licitacion_id):
    return conn.execute(
        "SELECT * FROM licitacion_items WHERE licitacion_id=? ORDER BY id", (licitacion_id,)
    ).fetchall()


def set_ofertas(conn, fuente, numero_proceso, ofertas, origen=None):
    """Reemplaza las ofertas (comparativas: quien cotizo, a que precio) de una
    licitacion ya existente, identificada por fuente+numero_proceso. Cada
    oferta es un dict con proveedor/cuit/monto/moneda/fecha_oferta/
    es_ganadora. Devuelve False si la licitacion no existe."""
    cur = conn.execute(
        "SELECT id FROM licitaciones WHERE fuente=? AND numero_proceso=?",
        (fuente, numero_proceso),
    )
    row = cur.fetchone()
    if not row:
        return False
    licitacion_id = row["id"]
    conn.execute("DELETE FROM licitacion_ofertas WHERE licitacion_id=?", (licitacion_id,))
    for oferta in ofertas:
        conn.execute(
            """INSERT INTO licitacion_ofertas
               (licitacion_id, proveedor, cuit, monto, moneda, fecha_oferta, es_ganadora, origen)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                licitacion_id,
                oferta.get("proveedor"),
                oferta.get("cuit"),
                oferta.get("monto"),
                oferta.get("moneda"),
                oferta.get("fecha_oferta"),
                1 if oferta.get("es_ganadora") else 0,
                origen,
            ),
        )
    conn.commit()
    return True


def set_ofertas_oc(conn, fuente, numero_proceso, adjudicatarios):
    """Guarda SOLO el/los adjudicatarios de un proceso (tomados de la orden
    de compra publica, origen='orden_compra'). No pisa un cuadro comparativo
    real: si el proceso ya tiene ofertas de otro origen (cuadro/acta), no
    hace nada. Devuelve True si guardo."""
    row = conn.execute(
        "SELECT id FROM licitaciones WHERE fuente=? AND numero_proceso=?",
        (fuente, numero_proceso),
    ).fetchone()
    if not row:
        return False
    licitacion_id = row["id"]
    otras = conn.execute(
        "SELECT COUNT(*) c FROM licitacion_ofertas WHERE licitacion_id=? AND origen IS NULL",
        (licitacion_id,),
    ).fetchone()["c"]
    if otras:
        return False
    conn.execute(
        "DELETE FROM licitacion_ofertas WHERE licitacion_id=? AND origen='orden_compra'",
        (licitacion_id,),
    )
    for a in adjudicatarios:
        conn.execute(
            """INSERT INTO licitacion_ofertas
               (licitacion_id, proveedor, cuit, monto, moneda, fecha_oferta, es_ganadora, origen)
               VALUES (?, ?, ?, ?, ?, ?, 1, 'orden_compra')""",
            (licitacion_id, a.get("proveedor"), a.get("cuit"), a.get("monto"),
             a.get("moneda"), a.get("fecha_oferta")),
        )
    conn.commit()
    return True


def _solo_digitos(cuit):
    return re.sub(r"\D", "", cuit or "")


def mis_cuits():
    """CUIT con los que IcomSalud opera en los portales (en BAC/COMPR.AR
    figura como SEDESA S.A.). Se pueden definir mas en MIS_CUITS (separados
    por coma)."""
    import os
    crudo = os.environ.get("MIS_CUITS", "30-71069826-7")
    return {_solo_digitos(c) for c in crudo.split(",") if _solo_digitos(c)}


def es_nuestro_cuit(cuit):
    return _solo_digitos(cuit) in mis_cuits()


def guardar_oc(conn, fuente, numero_proceso, oc):
    """Guarda una orden de compra (`oc`: numero_oc, proveedor, cuit, monto,
    moneda, fecha_oferta, renglones=[{numero_renglon, codigo_item, descripcion,
    cantidad, unidad, precio_unitario, total, moneda}]) de un proceso. Solo
    escribe si es nueva o cambio. Devuelve True si guardo algo."""
    row = conn.execute(
        "SELECT id FROM licitaciones WHERE fuente=? AND numero_proceso=?",
        (fuente, numero_proceso),
    ).fetchone()
    if not row or not oc.get("numero_oc"):
        return False
    lic_id = row["id"]
    previo = conn.execute(
        "SELECT importe_total, cuit FROM ordenes_compra WHERE licitacion_id=? AND numero_oc=?",
        (lic_id, oc["numero_oc"]),
    ).fetchone()
    n_prev = conn.execute(
        "SELECT COUNT(*) c FROM oc_renglones WHERE licitacion_id=? AND numero_oc=?",
        (lic_id, oc["numero_oc"]),
    ).fetchone()["c"]
    renglones = oc.get("renglones") or []
    if previo and previo["importe_total"] == oc.get("monto") and n_prev == len(renglones):
        return False
    conn.execute(
        """INSERT INTO ordenes_compra (licitacion_id, numero_oc, proveedor, cuit, importe_total, moneda, fecha)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(licitacion_id, numero_oc) DO UPDATE SET proveedor=excluded.proveedor,
             cuit=excluded.cuit, importe_total=excluded.importe_total, moneda=excluded.moneda,
             fecha=excluded.fecha""",
        (lic_id, oc["numero_oc"], oc.get("proveedor"), oc.get("cuit"), oc.get("monto"),
         oc.get("moneda"), oc.get("fecha_oferta")),
    )
    conn.execute("DELETE FROM oc_renglones WHERE licitacion_id=? AND numero_oc=?", (lic_id, oc["numero_oc"]))
    if renglones:
        conn.executemany(
            """INSERT INTO oc_renglones (licitacion_id, numero_oc, numero_renglon, codigo_item,
                   descripcion, cantidad, unidad, precio_unitario, total, moneda)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(lic_id, oc["numero_oc"], r.get("numero_renglon"), r.get("codigo_item"),
              r.get("descripcion"), r.get("cantidad"), r.get("unidad"), r.get("precio_unitario"),
              r.get("total"), r.get("moneda")) for r in renglones],
        )
    conn.commit()
    return True


def numeros_con_oc(conn, fuente):
    """Numeros de proceso de `fuente` que ya tienen alguna orden de compra."""
    try:
        rows = conn.execute(
            """SELECT DISTINCT l.numero_proceso FROM ordenes_compra o
               JOIN licitaciones l ON l.id = o.licitacion_id WHERE l.fuente = ?""",
            (fuente,),
        ).fetchall()
    except Exception:
        return set()
    return {r["numero_proceso"] for r in rows}


def procesos_participados(conn, fuente):
    """Numeros de proceso de `fuente` en los que IcomSalud cotizo (Oppen)."""
    try:
        rows = conn.execute(
            """SELECT DISTINCT l.numero_proceso FROM participaciones p
               JOIN licitaciones l ON l.id = p.licitacion_id WHERE l.fuente = ?""",
            (fuente,),
        ).fetchall()
    except Exception:
        return set()
    return {r["numero_proceso"] for r in rows}


def get_ordenes_compra(conn, licitacion_id):
    """[{orden + 'renglones': [...] + 'es_nuestra'}] de un proceso."""
    try:
        ordenes = [dict(r) for r in conn.execute(
            "SELECT * FROM ordenes_compra WHERE licitacion_id=? ORDER BY numero_oc", (licitacion_id,)
        ).fetchall()]
        for o in ordenes:
            o["es_nuestra"] = es_nuestro_cuit(o["cuit"])
            o["renglones"] = [dict(r) for r in conn.execute(
                "SELECT * FROM oc_renglones WHERE licitacion_id=? AND numero_oc=? ORDER BY id",
                (licitacion_id, o["numero_oc"]),
            ).fetchall()]
        return ordenes
    except Exception:
        return []


def get_ofertas(conn, licitacion_id):
    return conn.execute(
        "SELECT * FROM licitacion_ofertas WHERE licitacion_id=? ORDER BY monto ASC", (licitacion_id,)
    ).fetchall()


def procesos_con_ofertas(conn, fuente):
    """Numeros de proceso de `fuente` que ya tienen ofertas cargadas -- para
    que una ingesta incremental (ej. actas de apertura de PAMI, que hay que
    descargar y parsear en PDF una por una) no tenga que volver a bajar algo
    que ya se proceso en una corrida anterior."""
    rows = conn.execute(
        """
        SELECT DISTINCT l.numero_proceso
        FROM licitacion_ofertas o
        JOIN licitaciones l ON l.id = o.licitacion_id
        WHERE l.fuente = ?
        """,
        (fuente,),
    ).fetchall()
    return {r["numero_proceso"] for r in rows}


def guardar_credencial(conn, portal, usuario, password_cifrada):
    """`password_cifrada` ya debe venir cifrada (ver src/secrets_store.py) --
    esta funcion no cifra, solo persiste."""
    conn.execute(
        """
        INSERT INTO credenciales_portal (portal, usuario, password_cifrada, actualizado_en)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(portal) DO UPDATE SET
            usuario=excluded.usuario, password_cifrada=excluded.password_cifrada,
            actualizado_en=CURRENT_TIMESTAMP
        """,
        (portal, usuario, password_cifrada),
    )
    conn.commit()


def eliminar_credencial(conn, portal):
    conn.execute("DELETE FROM credenciales_portal WHERE portal=?", (portal,))
    conn.commit()


def obtener_credencial(conn, portal):
    """Devuelve la fila cruda (con password_cifrada sin descifrar) o None.
    Descifrar es responsabilidad de quien vaya a USAR la credencial (el
    conector autenticado), nunca de una vista que la vaya a mostrar."""
    return conn.execute(
        "SELECT * FROM credenciales_portal WHERE portal=?", (portal,)
    ).fetchone()


def listar_credenciales(conn):
    """Para la pantalla de Configuracion: estado por portal (configurado o
    no, usuario, fecha) SIN el contenido de la contraseña."""
    return conn.execute(
        "SELECT portal, usuario, actualizado_en FROM credenciales_portal"
    ).fetchall()


def registrar_estado_fuente(conn, fuentes, ok, mensaje=None):
    """Anota el resultado de la ultima ingesta de cada fuente (slug).
    ok=True limpia cualquier aviso; ok=False lo deja (conservando la fecha
    del ultimo exito). Nunca debe tumbar la ingesta: se ignoran errores."""
    mensaje = (mensaje or "")[:300] or None
    for fuente in fuentes:
        try:
            if ok:
                conn.execute(
                    """INSERT INTO estado_fuentes (fuente, ultimo_ok, ultimo_error, mensaje)
                       VALUES (?, CURRENT_TIMESTAMP, NULL, NULL)
                       ON CONFLICT(fuente) DO UPDATE SET
                           ultimo_ok=CURRENT_TIMESTAMP, ultimo_error=NULL, mensaje=NULL""",
                    (fuente,),
                )
            else:
                conn.execute(
                    """INSERT INTO estado_fuentes (fuente, ultimo_ok, ultimo_error, mensaje)
                       VALUES (?, NULL, CURRENT_TIMESTAMP, ?)
                       ON CONFLICT(fuente) DO UPDATE SET
                           ultimo_error=CURRENT_TIMESTAMP, mensaje=excluded.mensaje""",
                    (fuente, mensaje),
                )
        except Exception as e:
            print(f"  (no se pudo registrar el estado de {fuente}: {e!r})")
    conn.commit()


def obtener_aviso_fuente(conn, fuente):
    """Dict {ultimo_ok, ultimo_error, mensaje} si la ultima ingesta de la
    fuente fallo, o None si esta todo bien (o nunca se registro nada)."""
    row = conn.execute(
        "SELECT ultimo_ok, ultimo_error, mensaje FROM estado_fuentes WHERE fuente = ?",
        (fuente,),
    ).fetchone()
    if row is None or not row["ultimo_error"]:
        return None
    return {"ultimo_ok": row["ultimo_ok"], "ultimo_error": row["ultimo_error"], "mensaje": row["mensaje"]}


def listar_palabras_clave(conn):
    """Palabras clave guardadas -- compartidas entre todos los que usan el
    radar (antes vivian en localStorage, por lo que cada PC/usuario tenia
    su propia lista y no se veian entre si)."""
    rows = conn.execute(
        "SELECT palabra FROM palabras_clave ORDER BY creado_en ASC"
    ).fetchall()
    return [r["palabra"] for r in rows]


def agregar_palabra_clave(conn, palabra):
    conn.execute(
        "INSERT OR IGNORE INTO palabras_clave (palabra) VALUES (?)", (palabra,)
    )
    conn.commit()


def eliminar_palabra_clave(conn, palabra):
    conn.execute("DELETE FROM palabras_clave WHERE palabra=?", (palabra,))
    conn.commit()
