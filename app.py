"""Buscador simple (PoC) sobre la base normalizada. Ejecutar: python app.py"""
import base64
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from authlib.integrations.flask_client import OAuth
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from src import db, db_turso, secrets_store

load_dotenv()

app = Flask(__name__)

# clave de sesion de Flask (firma las cookies de sesion) -- NO es la clave
# que cifra las contraseñas de portales (esa es SECRETS_ENCRYPTION_KEY, en
# secrets_store.py). En deploys sin filesystem persistente entre
# ejecuciones (Vercel) hay que definir FLASK_SECRET_KEY como variable de
# entorno -- si no, cada arranque frío generaria una clave distinta y
# invalidaria las sesiones activas. En local, sin esa variable, se
# autogenera y persiste en disco (alcanza para desarrollo).
_flask_secret_env = os.environ.get("FLASK_SECRET_KEY")
if _flask_secret_env:
    app.secret_key = base64.urlsafe_b64decode(_flask_secret_env)
else:
    _FLASK_SECRET_PATH = Path(__file__).resolve().parent / "data" / ".flask_secret.key"
    _FLASK_SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not _FLASK_SECRET_PATH.exists():
        _FLASK_SECRET_PATH.write_bytes(os.urandom(32))
    app.secret_key = _FLASK_SECRET_PATH.read_bytes()

# Login con Google, restringido al dominio de Workspace de IcomSalud --
# TODO el sitio pide sesion (antes solo /configuracion, con una password
# unica compartida). Sin GOOGLE_CLIENT_ID/SECRET configurados, el login
# queda deshabilitado y por lo tanto el sitio entero inaccesible (falla
# cerrado, no abierto). Ver README para como crear el OAuth Client ID.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
DOMINIO_PERMITIDO = "icomsalud.com.ar"

oauth = OAuth(app)
if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET:
    oauth.register(
        name="google",
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )

PAGE_SIZE = 50

PORTALES_CONFIGURABLES = [
    ("comprar_ar", "COMPR.AR (Nación)", "https://comprar.gob.ar/"),
    ("bac", "BAC (CABA)", "https://buenosairescompras.gob.ar/"),
]

FUENTES = [
    ("comprar_ar", "COMPR.AR (Nación)"),
    ("bac", "BAC (CABA)"),
    ("pbac", "PBAC (Provincia)"),
    ("mendoza", "Mendoza (Provincia)"),
    ("mendoza_osep", "Mendoza (OSEP)"),
    ("pami", "PAMI"),
    ("pami_ugl", "PAMI (UGL)"),
    ("pami_efectores", "PAMI (Efectores)"),
    ("muni_san_miguel", "San Miguel"),
    ("muni_la_matanza", "La Matanza"),
    ("muni_campana", "Campana"),
    ("muni_vicente_lopez", "Vicente López"),
    ("muni_san_andres_giles", "San Andrés de Giles"),
    ("muni_chivilcoy", "Chivilcoy"),
    ("muni_quilmes", "Quilmes"),
    ("muni_moron", "Morón"),
    ("muni_tres_de_febrero", "Tres de Febrero"),
    ("muni_florencio_varela", "Florencio Varela"),
    ("muni_escobar", "Escobar"),
    ("muni_moreno", "Moreno"),
    ("muni_avellaneda", "Avellaneda"),
    ("muni_ituzaingo", "Ituzaingó"),
    ("muni_lomas_de_zamora", "Lomas de Zamora"),
    ("muni_berazategui", "Berazategui"),
    ("muni_gral_san_martin", "General San Martín"),
    ("muni_capitan_sarmiento", "Capitán Sarmiento"),
    ("muni_san_vicente", "San Vicente"),
    ("muni_san_isidro", "San Isidro"),
    ("muni_general_rodriguez", "General Rodríguez"),
    ("muni_lanus", "Lanús"),
]

# (fuente, nombre, descripcion) para el modal "Jurisdicciones adheridas" --
# un solo lugar para mantener al sumar fuentes nuevas.
JURISDICCIONES = [
    ("comprar_ar", "COMPR.AR", "Nación — bienes y servicios (ONC)"),
    ("bac", "BAC", "Ciudad Autónoma de Buenos Aires"),
    ("pbac", "PBAC", "Provincia de Buenos Aires"),
    ("mendoza", "Mendoza", "Provincia de Mendoza y dependencias (hospitales, ministerios, áreas de salud)"),
    ("mendoza_osep", "Mendoza (OSEP)", "Obra Social de Empleados Públicos de Mendoza — insumos médicos"),
    ("pami", "PAMI", "INSSJP — Nivel Central. Incluye comparativas públicas (Actas de Apertura con todas las ofertas recibidas)"),
    ("pami_ugl", "PAMI (UGL)", "INSSJP — 38 Unidades de Gestión Local en todo el país"),
    ("pami_efectores", "PAMI (Efectores)", "INSSJP — Gerencia de Efectores Sanitarios Propios (hospitales operados directamente por PAMI)"),
    ("muni_san_miguel", "San Miguel", "Municipio (GBA norte)"),
    ("muni_la_matanza", "La Matanza", "Municipio (GBA oeste)"),
    ("muni_campana", "Campana", "Municipio (GBA norte, vía SIBOM)"),
    ("muni_vicente_lopez", "Vicente López", "Municipio (GBA norte)"),
    ("muni_san_andres_giles", "San Andrés de Giles", "Municipio (interior bonaerense)"),
    ("muni_chivilcoy", "Chivilcoy", "Municipio (interior bonaerense)"),
    ("muni_quilmes", "Quilmes", "Municipio (GBA sur)"),
    ("muni_moron", "Morón", "Municipio (GBA oeste)"),
    ("muni_tres_de_febrero", "Tres de Febrero", "Municipio (GBA oeste)"),
    ("muni_florencio_varela", "Florencio Varela", "Municipio (GBA sur)"),
    ("muni_escobar", "Escobar", "Municipio (GBA norte)"),
    ("muni_moreno", "Moreno", "Municipio (GBA oeste)"),
    ("muni_avellaneda", "Avellaneda", "Municipio (GBA sur)"),
    ("muni_ituzaingo", "Ituzaingó", "Municipio (GBA oeste)"),
    ("muni_lomas_de_zamora", "Lomas de Zamora", "Municipio (GBA sur)"),
    ("muni_berazategui", "Berazategui", "Municipio (GBA sur)"),
    ("muni_gral_san_martin", "General San Martín", "Municipio (GBA norte, vía SIBOM)"),
    ("muni_capitan_sarmiento", "Capitán Sarmiento", "Municipio (interior bonaerense, vía SIBOM)"),
    ("muni_san_vicente", "San Vicente", "Municipio (GBA sur, vía SIBOM)"),
    ("muni_san_isidro", "San Isidro", "Municipio (GBA norte)"),
    ("muni_general_rodriguez", "General Rodríguez", "Municipio (GBA oeste)"),
    ("muni_lanus", "Lanús", "Municipio (GBA sur)"),
]

URGENCIA_CASE = """
    CASE
        WHEN fecha_apertura IS NULL THEN 'sin_fecha'
        WHEN julianday(fecha_apertura) < julianday('now') THEN 'cerrada'
        WHEN julianday(fecha_apertura) - julianday('now') <= 2 THEN 'rojo'
        WHEN julianday(fecha_apertura) - julianday('now') <= 7 THEN 'amarillo'
        ELSE 'verde'
    END
"""


def _url_with(**overrides):
    args = request.args.to_dict()
    for k, v in overrides.items():
        if v is None or v is False or v == "":
            args.pop(k, None)
        else:
            args[k] = "1" if v is True else v
    qs = urlencode(args)
    return request.path + (f"?{qs}" if qs else "")


app.jinja_env.globals["url_with"] = _url_with


def _fuente_clase(fuente: str) -> str:
    if fuente.startswith("mendoza"):
        return "mendoza"
    if fuente.startswith("pami"):
        return "pami"
    if fuente in ("comprar_ar", "bac", "pbac"):
        return fuente.replace("_ar", "")
    return "muni"


app.jinja_env.globals["fuente_clase"] = _fuente_clase


def _texto_faltante(fecha_apertura, urgencia):
    if not fecha_apertura or urgencia in ("sin_fecha", "cerrada"):
        return "Cerrada" if urgencia == "cerrada" else None
    try:
        dt = datetime.fromisoformat(fecha_apertura)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    segundos = (dt - datetime.now()).total_seconds()
    if segundos < 0:
        return "Cerrada"
    horas = segundos / 3600
    if horas < 1:
        return f"{max(1, int(segundos // 60))} min"
    if horas < 48:
        return f"{int(horas)} h"
    dias = int(horas // 24)
    if dias > 730:
        # el CSV masivo de COMPR.AR tiene fechas placeholder ("2099", "3015")
        # que no son aperturas reales -- se muestran acotadas, no como dato literal
        return f"+{dias // 365} años"
    return f"{dias} días"


def _vista_actual():
    return "renglones" if request.args.get("vista") == "renglones" else "documentos"


def _filtros_proceso(params):
    """Filtros a nivel del proceso (vigentes, urgencia, fechas, historial):
    se aplican igual en las dos vistas, porque un renglon "pertenece" al
    proceso que lo trae (apertura, urgencia, etc. son del proceso)."""
    where = []
    if request.args.get("vigentes", "") == "1":
        where.append("base.estado IN ('Publicado', 'active')")
    urgencia = request.args.get("urgencia", "").strip()
    if urgencia:
        where.append("base.urgencia = :urgencia")
        params["urgencia"] = urgencia
    apertura_desde = request.args.get("desde", "").strip()
    if apertura_desde:
        where.append("date(base.fecha_apertura) >= :desde")
        params["desde"] = apertura_desde
    apertura_hasta = request.args.get("hasta", "").strip()
    if apertura_hasta:
        where.append("date(base.fecha_apertura) <= :hasta")
        params["hasta"] = apertura_hasta
    if request.args.get("historial", "") != "1":
        # por defecto solo se muestran procesos con apertura futura -- los
        # cerrados y los que no tienen fecha cargada quedan afuera salvo
        # que el usuario pida ver el historial completo.
        where.append("base.urgencia IN ('rojo', 'amarillo', 'verde')")
    return where


def _condicion_texto(conn, vista, q, kw_todas, params):
    """Condicion SQL de la busqueda de texto, o None si no hay texto.

    - Documentos: busca en lo que NO es un renglon (titulo, descripcion,
      organismo, numero de proceso).
    - Renglones: busca en el propio renglon (descripcion/codigo) o por
      numero de proceso -- no en el titulo/organismo, que traeria renglones
      sin relacion real con la busqueda.
    Con kw_todas ("cualquiera de mis palabras") se buscan TODAS las palabras
    clave guardadas, unidas con OR."""
    if kw_todas:
        terminos = db.listar_palabras_clave(conn)
        if not terminos:
            return "0"  # sin palabras guardadas no hay nada que coincida
    elif q:
        terminos = [q]
    else:
        return None
    if vista == "renglones":
        campos = ("i.descripcion", "i.codigo_item", "base.numero_proceso")
    else:
        campos = ("base.titulo", "base.descripcion", "base.organismo", "base.numero_proceso")
    # En Documentos tambien cuentan las palabras clave halladas dentro del
    # texto del proceso (src/detalle_vigentes.py), no solo titulo/descripcion.
    con_coincidencias = vista != "renglones" and db.tiene_coincidencias(conn)
    partes = []
    for n, termino in enumerate(terminos):
        params[f"t{n}"] = f"%{termino}%"
        condiciones = [f"{c} LIKE :t{n}" for c in campos]
        if con_coincidencias:
            condiciones.append(
                f"EXISTS (SELECT 1 FROM coincidencias c WHERE c.licitacion_id = base.id "
                f"AND c.origen = 'documento' AND c.palabra LIKE :t{n})"
            )
        partes.append("(" + " OR ".join(condiciones) + ")")
    return "(" + " OR ".join(partes) + ")"


def _por_fuente_actual(conn=None):
    """Desglose por fuente bajo los MISMOS filtros que la busqueda actual
    (vigentes/urgencia/fechas/historial/texto/vista), sin el propio filtro de
    fuente -- lo usan tanto el render inicial de las pills (_buscar) como
    /api/fuentes, al que el front pega despues de cada busqueda AJAX para
    que las pills no queden mostrando un numero de una busqueda anterior
    mientras la tabla de resultados ya cambio. En la vista Renglones cuenta
    renglones; en Documentos, procesos."""
    vista = _vista_actual()
    params = {}
    where = _filtros_proceso(params)

    conn_propia = conn is None
    if conn_propia:
        conn = db.get_connection()
    cond = _condicion_texto(
        conn, vista, request.args.get("q", "").strip(),
        request.args.get("kw", "") == "todas", params,
    )
    if cond:
        where.append(cond)
    if vista == "renglones":
        desde = "base JOIN licitacion_items i ON i.licitacion_id = base.id"
    else:
        desde = "base"
        if request.args.get("renglones", "") == "1":
            where.append("EXISTS (SELECT 1 FROM licitacion_items x WHERE x.licitacion_id = base.id)")
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    rows = conn.execute(
        f"""
        WITH base AS (SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones)
        SELECT base.fuente AS fuente, COUNT(*) c FROM {desde}
        {where_sql}
        GROUP BY base.fuente
        """,
        params,
    ).fetchall()
    if conn_propia:
        conn.close()
    return {r["fuente"]: r["c"] for r in rows}


def _buscar():
    q = request.args.get("q", "").strip()
    kw_todas = request.args.get("kw", "") == "todas"
    fuente = request.args.get("fuente", "").strip()
    solo_con_renglones = request.args.get("renglones", "") == "1"
    solo_vigentes = request.args.get("vigentes", "") == "1"
    urgencia = request.args.get("urgencia", "").strip()
    apertura_desde = request.args.get("desde", "").strip()
    apertura_hasta = request.args.get("hasta", "").strip()
    mostrar_historial = request.args.get("historial", "") == "1"
    vista = _vista_actual()
    try:
        pagina = max(1, int(request.args.get("pagina", "1")))
    except ValueError:
        pagina = 1

    conn = db.get_connection()

    params = {}
    where = _filtros_proceso(params)
    if fuente:
        where.append("base.fuente = :fuente")
        params["fuente"] = fuente
    texto = _condicion_texto(conn, vista, q, kw_todas, params)

    # con apertura futura primero (mas proxima primero), despues el resto.
    # OJO: "estado" no sirve como criterio aca -- su significado varia por
    # fuente (el "active" de BAC no implica que siga vigente para ofertar,
    # a diferencia del "Publicado" de COMPR.AR). La fecha real es lo unico
    # comparable entre las tres fuentes.
    order_sql = "CASE WHEN base.urgencia IN ('rojo','amarillo','verde') THEN 0 ELSE 1 END, base.fecha_apertura ASC"

    if vista == "renglones":
        # en esta vista lo que importa es el renglon (el articulo puntual
        # que se puede o no ofertar) -- el texto libre busca en el propio
        # renglon (descripcion/codigo) o por numero de proceso exacto, no
        # en el titulo/organismo del proceso (que traeria renglones sin
        # relacion real con la busqueda).
        where_renglon = list(where)
        if texto:
            where_renglon.append(texto)
        where_sql = f"WHERE {' AND '.join(where_renglon)}" if where_renglon else ""

        query = f"""
            WITH base AS (
                SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones
            )
            SELECT
                i.id AS item_id, i.numero_renglon, i.codigo_item,
                i.descripcion AS item_descripcion, i.cantidad, i.unidad,
                i.clasificacion,
                base.id, base.fuente, base.numero_proceso, base.titulo,
                base.organismo, base.fecha_apertura, base.urgencia,
                base.estado, base.url
            FROM licitacion_items i
            JOIN base ON base.id = i.licitacion_id
            {where_sql}
            ORDER BY {order_sql}
            LIMIT {PAGE_SIZE} OFFSET {(pagina - 1) * PAGE_SIZE}
        """
        rows = [dict(r) for r in conn.execute(query, params).fetchall()]
        for r in rows:
            r["faltan"] = _texto_faltante(r["fecha_apertura"], r["urgencia"])

        total = conn.execute(
            f"""
            WITH base AS (
                SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones
            )
            SELECT COUNT(*) c
            FROM licitacion_items i
            JOIN base ON base.id = i.licitacion_id
            {where_sql}
            """,
            params,
        ).fetchone()["c"]
    else:
        where_doc = list(where)
        if texto:
            where_doc.append(texto)
        where_sql = f"WHERE {' AND '.join(where_doc)}" if where_doc else ""
        having_sql = "HAVING COUNT(i.id) > 0" if solo_con_renglones else ""

        query = f"""
            WITH base AS (
                SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones
            )
            SELECT base.*, COUNT(i.id) AS n_renglones
            FROM base
            LEFT JOIN licitacion_items i ON i.licitacion_id = base.id
            {where_sql}
            GROUP BY base.id
            {having_sql}
            ORDER BY {order_sql}
            LIMIT {PAGE_SIZE} OFFSET {(pagina - 1) * PAGE_SIZE}
        """
        rows = [dict(r) for r in conn.execute(query, params).fetchall()]
        for r in rows:
            r["faltan"] = _texto_faltante(r["fecha_apertura"], r["urgencia"])

        total = conn.execute(
            f"""
            WITH base AS (
                SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones
            )
            SELECT COUNT(*) c FROM (
                SELECT base.id
                FROM base
                LEFT JOIN licitacion_items i ON i.licitacion_id = base.id
                {where_sql}
                GROUP BY base.id
                {having_sql}
            )
            """,
            params,
        ).fetchone()["c"]

    por_fuente = _por_fuente_actual(conn)
    aviso_fuente = None
    if fuente:
        try:
            aviso_fuente = db.obtener_aviso_fuente(conn, fuente)
        except Exception:
            aviso_fuente = None  # el aviso es accesorio: nunca debe romper el buscador
    conn.close()

    total_paginas = max(1, -(-total // PAGE_SIZE))  # ceil division

    return dict(
        aviso_fuente=aviso_fuente,
        rows=rows,
        total=total,
        q=q,
        kw_todas=kw_todas,
        fuente=fuente,
        solo_con_renglones=solo_con_renglones,
        solo_vigentes=solo_vigentes,
        urgencia=urgencia,
        apertura_desde=apertura_desde,
        apertura_hasta=apertura_hasta,
        mostrar_historial=mostrar_historial,
        vista=vista,
        fuentes=FUENTES,
        jurisdicciones=JURISDICCIONES,
        por_fuente=por_fuente,
        shown=len(rows),
        pagina=pagina,
        total_paginas=total_paginas,
    )


MESES_VALIDOS = (24, 12, 6, 3)
MESES_DEFAULT = 12
# 24 meses cubre el rango real de los conectores autenticados (COMPR.AR/BAC
# van hasta año actual + 1 atras, ~21 meses en el peor caso) -- sin esto
# quedaba data recien cargada invisible por default, con el filtro de 12
# meses pensado originalmente solo para las actas de PAMI.

# Fuentes que pueden tener comparativas cargadas -- a diferencia de FUENTES
# (todas las ~29 fuentes del buscador general), esto se limita a las que
# efectivamente tienen algun conector de comparativas (PAMI: publico;
# BAC/COMPR.AR: autenticado). Se muestran igual aunque su conteo actual sea 0.
FUENTES_COMPARATIVAS = [
    ("pami", "PAMI"),
    ("bac", "BAC (CABA)"),
    ("comprar_ar", "COMPR.AR (Nación)"),
]


def _participamos_activo(conn):
    """El filtro "solo donde participamos" esta activo por defecto, siempre
    que ya haya cotizaciones de Oppen cargadas (si no, mostraria una pagina
    vacia). Se desactiva con ?todas=1."""
    return request.args.get("todas", "") != "1" and db.tiene_participaciones(conn)


def _comparativas_condiciones(conn):
    """Filtros comunes (meses + texto + participamos), sin el de fuente --
    reutilizado tanto por la consulta principal como por el desglose."""
    q = request.args.get("q", "").strip()
    try:
        meses = int(request.args.get("meses", MESES_DEFAULT))
    except ValueError:
        meses = MESES_DEFAULT
    if meses not in MESES_VALIDOS:
        meses = MESES_DEFAULT

    condiciones = ["l.fecha_apertura >= :desde"]
    params = {"desde": (datetime.now() - timedelta(days=meses * 30.44)).isoformat()}
    if _participamos_activo(conn):
        # solo interesan los procesos en los que IcomSalud cotizo (Oppen)
        condiciones.append(
            "EXISTS (SELECT 1 FROM participaciones pa WHERE pa.licitacion_id = l.id)"
        )
    if q:
        condiciones.append(
            "(o.proveedor LIKE :q OR l.titulo LIKE :q "
            "OR l.organismo LIKE :q OR l.numero_proceso LIKE :q)"
        )
        params["q"] = f"%{q}%"
    return q, meses, condiciones, params


def _por_fuente_comparativas(conn=None):
    """Desglose de ofertas por fuente bajo los MISMOS filtros que la
    busqueda actual (meses/texto), sin el propio filtro de fuente --
    mismo criterio que _por_fuente_actual() para el buscador general."""
    conn_propia = conn is None
    if conn_propia:
        conn = db.get_connection()
    _, _, condiciones, params = _comparativas_condiciones(conn)
    where = "WHERE " + " AND ".join(condiciones)
    rows = conn.execute(
        f"""
        SELECT l.fuente, COUNT(*) c
        FROM licitacion_ofertas o
        JOIN licitaciones l ON l.id = o.licitacion_id
        {where}
        GROUP BY l.fuente
        """,
        params,
    ).fetchall()
    if conn_propia:
        conn.close()
    return {r["fuente"]: r["c"] for r in rows}


def _comparativas():
    """Vista cruzada de licitacion_ofertas (a diferencia del detalle de una
    licitacion puntual): todas las ofertas de todos los proveedores, para
    poder buscar por competidor o por rubro sin tener que entrar
    licitacion por licitacion. Acotada por default a los ultimos 12 meses
    (botones 12/6/3 meses) -- comparativas mas viejas pierden utilidad para
    cotizar y solo suman ruido."""
    fuente = request.args.get("fuente", "").strip()
    try:
        pagina = max(1, int(request.args.get("pagina", "1")))
    except ValueError:
        pagina = 1

    conn = db.get_connection()
    q, meses, condiciones, params = _comparativas_condiciones(conn)
    participamos = _participamos_activo(conn)
    hay_participaciones = db.tiene_participaciones(conn)

    por_fuente = _por_fuente_comparativas(conn)

    if fuente:
        condiciones = condiciones + ["l.fuente = :fuente"]
        params = {**params, "fuente": fuente}
    where = "WHERE " + " AND ".join(condiciones)

    # estado de NUESTRA cotizacion en Oppen (si hay varias, la mas avanzada)
    estado_sql = (
        """,
               (SELECT pa.estado FROM participaciones pa WHERE pa.licitacion_id = l.id
                ORDER BY CASE pa.estado WHEN 2 THEN 0 WHEN 1 THEN 1 WHEN 5 THEN 2 WHEN 4 THEN 3 ELSE 4 END
                LIMIT 1) AS nuestro_estado"""
        if hay_participaciones else ""
    )
    query = f"""
        SELECT o.id AS oferta_id, o.proveedor, o.cuit, o.monto, o.moneda,
               o.fecha_oferta, o.es_ganadora, o.origen,
               l.id AS licitacion_id, l.fuente, l.numero_proceso, l.titulo,
               l.organismo, l.fecha_apertura{estado_sql}
        FROM licitacion_ofertas o
        JOIN licitaciones l ON l.id = o.licitacion_id
        {where}
        ORDER BY l.fecha_apertura DESC, o.monto ASC
        LIMIT {PAGE_SIZE} OFFSET {(pagina - 1) * PAGE_SIZE}
    """
    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    for r in rows:
        r["nuestro_estado_nombre"] = db.ESTADOS_COTIZACION.get(r.get("nuestro_estado"))

    total = conn.execute(
        f"""
        SELECT COUNT(*) c
        FROM licitacion_ofertas o
        JOIN licitaciones l ON l.id = o.licitacion_id
        {where}
        """,
        params,
    ).fetchone()["c"]
    conn.close()

    total_paginas = max(1, -(-total // PAGE_SIZE))
    return dict(
        rows=rows, total=total, q=q, fuente=fuente, pagina=pagina, total_paginas=total_paginas,
        shown=len(rows), meses=meses, meses_validos=MESES_VALIDOS,
        fuentes=FUENTES_COMPARATIVAS, por_fuente=por_fuente,
        participamos=participamos, hay_participaciones=hay_participaciones,
    )


@app.route("/comparativas")
def comparativas():
    ctx = _comparativas()
    if request.headers.get("X-Requested-With") == "fetch":
        return render_template("_comparativas_resultados.html", **ctx)
    return render_template("comparativas.html", **ctx)


@app.route("/api/comparativas/fuentes")
def api_comparativas_fuentes():
    return _por_fuente_comparativas()


@app.route("/")
def index():
    ctx = _buscar()
    if request.headers.get("X-Requested-With") == "fetch":
        return render_template("_resultados.html", **ctx)
    return render_template("index.html", **ctx)


# Torta de Inicio: lo cotizado (Oppen) segun como termino. (clave, nombre,
# estados de la cotizacion, color) -- los colores son las 3 primeras posiciones
# de la paleta categorica validada (azul / aqua / naranja).
TORTA_PARTES = [
    ("ganado", "Ganado", (2,), "var(--viz-1)"),
    ("en_curso", "En curso", (5, 1), "var(--viz-2)"),
    ("no_ganado", "No ganado", (3, 4), "var(--viz-3)"),
]


def _sector_svg(cx, cy, r, a0, a1):
    x0, y0 = cx + r * math.sin(a0), cy - r * math.cos(a0)
    x1, y1 = cx + r * math.sin(a1), cy - r * math.cos(a1)
    grande = 1 if (a1 - a0) > math.pi else 0
    return f"M{cx},{cy} L{x0:.2f},{y0:.2f} A{r},{r} 0 {grande} 1 {x1:.2f},{y1:.2f} Z"


def _torta_cotizado(conn):
    """Datos de la torta "ganado vs cotizado" de Inicio (por importe o por
    cantidad de cotizaciones, de un anio o de todos)."""
    anios_hoy = str(datetime.now().year)
    anio = request.args.get("anio", anios_hoy)
    anio = None if anio == "todos" else anio
    medida = "cantidad" if request.args.get("medida") == "cantidad" else "importe"
    r = db.resumen_participaciones(conn, anio)
    campo = "n" if medida == "cantidad" else "monto"

    partes = []
    for clave, nombre, estados, color in TORTA_PARTES:
        n = sum(r["por_estado"].get(e, {}).get("n", 0) for e in estados)
        monto = sum(r["por_estado"].get(e, {}).get("monto", 0.0) for e in estados)
        partes.append({"clave": clave, "nombre": nombre, "color": color,
                       "n": n, "monto": monto, "valor": n if medida == "cantidad" else monto})
    total_valor = sum(p["valor"] for p in partes)
    total_n = sum(p["n"] for p in partes)
    total_monto = sum(p["monto"] for p in partes)

    angulo = 0.0
    visibles = [p for p in partes if p["valor"] > 0]
    for p in partes:
        p["pct"] = (p["valor"] / total_valor * 100) if total_valor else 0.0
        p["path"] = None
        p["circulo"] = False
    for p in visibles:
        if len(visibles) == 1:
            p["circulo"] = True
            continue
        siguiente = angulo + 2 * math.pi * p["valor"] / total_valor
        p["path"] = _sector_svg(100, 100, 96, angulo, siguiente)
        angulo = siguiente

    anios = r["anios"]
    if anios_hoy not in anios:
        anios = [anios_hoy] + anios
    return dict(
        partes=partes, total_n=total_n, total_monto=total_monto, medida=medida,
        anio=anio or "todos", anios=anios, hay_datos=total_n > 0, otras_monedas=r["otras_monedas"],
        oc_nuestras=r["oc_nuestras"], hay_participaciones=db.tiene_participaciones(conn),
    )


@app.route("/inicio")
def inicio():
    conn = db.get_connection()
    try:
        torta = _torta_cotizado(conn)
    except Exception:
        torta = None  # accesorio: nunca debe romper Inicio

    total_vigentes = conn.execute(
        f"""
        WITH base AS (SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones)
        SELECT COUNT(*) c FROM base WHERE urgencia IN ('rojo', 'amarillo', 'verde')
        """
    ).fetchone()["c"]

    # fecha de la ultima ingesta exitosa (las filas que no cambian ya no
    # actualizan actualizado_en, ver UPSERT_SQL)
    ultima_actualizacion = None
    try:
        ultima_actualizacion = conn.execute("SELECT MAX(ultimo_ok) m FROM estado_fuentes").fetchone()["m"]
    except Exception:
        pass
    if not ultima_actualizacion:
        ultima_actualizacion = conn.execute(
            "SELECT MAX(actualizado_en) m FROM licitaciones"
        ).fetchone()["m"]

    por_fuente_vigentes = conn.execute(
        f"""
        WITH base AS (SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones)
        SELECT fuente, COUNT(*) c FROM base
        WHERE urgencia IN ('rojo', 'amarillo', 'verde')
        GROUP BY fuente ORDER BY c DESC
        """
    ).fetchall()

    por_urgencia_rows = conn.execute(
        f"""
        WITH base AS (SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones)
        SELECT urgencia, COUNT(*) c FROM base
        WHERE urgencia IN ('rojo', 'amarillo', 'verde')
        GROUP BY urgencia
        """
    ).fetchall()
    por_urgencia = {"rojo": 0, "amarillo": 0, "verde": 0}
    por_urgencia.update({r["urgencia"]: r["c"] for r in por_urgencia_rows})

    conn.close()

    nombres_fuente = dict(FUENTES)
    por_fuente_vigentes = [
        {"fuente": r["fuente"], "nombre": nombres_fuente.get(r["fuente"], r["fuente"]), "cantidad": r["c"]}
        for r in por_fuente_vigentes
    ]

    return render_template(
        "inicio.html",
        total_vigentes=total_vigentes,
        ultima_actualizacion=ultima_actualizacion,
        por_fuente_vigentes=por_fuente_vigentes,
        por_urgencia=por_urgencia,
        jurisdicciones=JURISDICCIONES,
        torta=torta,
    )


@app.route("/api/contar")
def api_contar():
    """Cuantos resultados vigentes tiene una palabra clave (o todas con
    kw=todas), contados como la vista activa: procesos en Documentos,
    renglones en Renglones."""
    q = request.args.get("q", "").strip()
    kw_todas = request.args.get("kw", "") == "todas"
    if not q and not kw_todas:
        return {"count": 0}
    vista = _vista_actual()
    conn = db.get_connection()
    params = {}
    where = ["base.urgencia IN ('rojo', 'amarillo', 'verde')"]
    cond = _condicion_texto(conn, vista, q, kw_todas, params)
    if cond:
        where.append(cond)
    desde = "base JOIN licitacion_items i ON i.licitacion_id = base.id" if vista == "renglones" else "base"
    count = conn.execute(
        f"""
        WITH base AS (SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones)
        SELECT COUNT(*) c FROM {desde}
        WHERE {' AND '.join(where)}
        """,
        params,
    ).fetchone()["c"]
    conn.close()
    return {"count": count}


@app.route("/api/fuentes")
def api_fuentes():
    return _por_fuente_actual()


MSJ_SOLO_LECTURA = (
    "La base de datos está en modo solo lectura (se agotó la cuota de escrituras de Turso; "
    "se renueva el 1 de enero). Probá de nuevo cuando se renueve."
)


def _error_escritura(e):
    """Respuesta clara cuando una escritura falla (en vez de un error 500)."""
    mensaje = MSJ_SOLO_LECTURA if db_turso.ESCRITURAS_BLOQUEADAS else f"No se pudo guardar: {str(e)[:150]}"
    return {"error": mensaje}, 503


@app.route("/api/palabras", methods=["GET", "POST"])
def api_palabras():
    """Palabras clave compartidas -- reemplaza el localStorage por PC/usuario
    (panel colaborativo: todos ven la misma lista, la agregue quien la agregue)."""
    conn = db.get_connection()
    try:
        if request.method == "POST":
            palabra = (request.get_json(silent=True) or {}).get("palabra", "").strip()
            if palabra:
                try:
                    db.agregar_palabra_clave(conn, palabra)
                except Exception as e:
                    return _error_escritura(e)
        return {"palabras": db.listar_palabras_clave(conn)}
    finally:
        conn.close()


@app.route("/api/palabras/<path:palabra>", methods=["DELETE"])
def api_palabras_eliminar(palabra):
    conn = db.get_connection()
    try:
        try:
            db.eliminar_palabra_clave(conn, palabra)
        except Exception as e:
            return _error_escritura(e)
        return {"palabras": db.listar_palabras_clave(conn)}
    finally:
        conn.close()


@app.route("/licitacion/<int:licitacion_id>")
def detalle(licitacion_id):
    conn = db.get_connection()
    lic = conn.execute(
        f"""
        SELECT *, {URGENCIA_CASE} AS urgencia FROM licitaciones WHERE id=?
        """,
        (licitacion_id,),
    ).fetchone()
    if not lic:
        conn.close()
        abort(404)
    lic = dict(lic)
    lic["faltan"] = _texto_faltante(lic["fecha_apertura"], lic["urgencia"])
    items = db.get_items(conn, licitacion_id)
    ofertas = db.get_ofertas(conn, licitacion_id)
    coincidencias = db.get_coincidencias(conn, licitacion_id)
    ordenes = db.get_ordenes_compra(conn, licitacion_id)
    conn.close()
    return render_template("detalle.html", lic=lic, items=items, ofertas=ofertas,
                           coincidencias=coincidencias, ordenes=ordenes)


def _autenticado():
    return session.get("usuario") is not None


RUTAS_PUBLICAS = {"login", "login_google", "auth_callback", "static"}


@app.before_request
def _requerir_login():
    if request.endpoint is None or request.endpoint in RUTAS_PUBLICAS:
        return
    if not _autenticado():
        return redirect(url_for("login", next=request.full_path))


@app.route("/login")
def login():
    return render_template("login.html", dominio=DOMINIO_PERMITIDO)


@app.route("/login/google")
def login_google():
    if not (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET):
        return (
            "Login deshabilitado: faltan definir GOOGLE_CLIENT_ID y "
            "GOOGLE_CLIENT_SECRET (ver README) antes de iniciar la app.",
            503,
        )
    session["login_next"] = request.args.get("next") or url_for("index")
    redirect_uri = url_for("auth_callback", _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@app.route("/auth/callback")
def auth_callback():
    token = oauth.google.authorize_access_token()
    userinfo = token.get("userinfo") or {}
    email = (userinfo.get("email") or "").lower()
    dominio_ok = userinfo.get("hd") == DOMINIO_PERMITIDO or email.endswith("@" + DOMINIO_PERMITIDO)
    destino = session.pop("login_next", None) or url_for("index")
    if not (userinfo.get("email_verified") and dominio_ok):
        flash(f"Necesitás iniciar sesión con una cuenta @{DOMINIO_PERMITIDO}.")
        return redirect(url_for("login"))
    session["usuario"] = {"email": email, "nombre": userinfo.get("name") or email}
    return redirect(destino)


@app.route("/logout")
def logout():
    session.pop("usuario", None)
    return redirect(url_for("login"))


@app.route("/configuracion", methods=["GET", "POST"])
def configuracion():
    conn = db.get_connection()
    if request.method == "POST":
        accion = request.form.get("accion")
        portal = request.form.get("portal")
        try:
            if accion == "guardar":
                usuario = request.form.get("usuario", "").strip()
                password = request.form.get("password", "")
                if usuario and password:
                    db.guardar_credencial(conn, portal, usuario, secrets_store.encrypt(password))
                    flash(f"Credencial de {portal} guardada.")
            elif accion == "eliminar":
                db.eliminar_credencial(conn, portal)
                flash(f"Credencial de {portal} eliminada.")
        except Exception as e:
            flash(_error_escritura(e)[0]["error"])

    guardadas = {r["portal"]: r for r in db.listar_credenciales(conn)}
    conn.close()
    return render_template(
        "configuracion.html", portales=PORTALES_CONFIGURABLES, guardadas=guardadas
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
