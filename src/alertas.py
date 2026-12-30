"""Alertas por mail: avisa cuando aparecen procesos NUEVOS y VIGENTES que
contienen alguna de las palabras clave guardadas.

Corre al final de la ingesta diaria (despues de cargar procesos, renglones y
coincidencias en el texto). Manda UN solo mail con el resumen. Cada proceso se
avisa una sola vez (tabla `avisos_enviados`), y solo se marca como avisado
si el mail salio bien: si falla el envio, se reintenta en la proxima corrida.

Una palabra "esta" en un proceso si aparece en el titulo/descripcion/
organismo/numero, en el texto del proceso (coincidencias) o en un renglon.

Configuracion (variables de entorno / secretos de GitHub):
    SMTP_USUARIO   cuenta que envia (p.ej. una de icomsalud.com.ar)
    SMTP_CLAVE     contraseña de aplicacion de esa cuenta
    SMTP_SERVIDOR  opcional, por defecto smtp.gmail.com
    SMTP_PUERTO    opcional, por defecto 587 (STARTTLS)
    ALERTA_DESTINO opcional, por defecto ventas1@icomsalud.com.ar
                   (varios separados por coma)
    APP_URL        opcional, URL del radar para los links del mail

Uso:
    python -m src.alertas               # detecta y envia
    python -m src.alertas --probar      # muestra el resumen, no envia ni marca
"""
import argparse
import html
import os
import smtplib
import sys
from email.message import EmailMessage

from src import db, db_turso

DESTINO_POR_DEFECTO = "ventas1@icomsalud.com.ar"
APP_URL_POR_DEFECTO = "https://radarlicitaciones-kappa.vercel.app"
MAX_EN_MAIL = 100

VIGENTE = (
    "julianday(l.fecha_apertura) > julianday('now') "
    "AND julianday(l.fecha_apertura) < julianday('now') + 400 "
    "AND (l.fuente <> 'comprar_ar' OR l.estado = 'Publicado')"
)


def preparar_tabla(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS avisos_enviados (
               licitacion_id INTEGER PRIMARY KEY,
               enviado_en TEXT DEFAULT CURRENT_TIMESTAMP
           )"""
    )
    conn.commit()


def detectar_nuevos(conn, palabras):
    """{licitacion_id: {datos del proceso, "palabras": {palabra: [donde, ...]}}}
    de procesos vigentes, con alguna palabra, que todavia no se avisaron."""
    con_coincidencias = db.tiene_coincidencias(conn)
    hay_avisos = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='avisos_enviados'"
    ).fetchone() is not None
    sin_avisar = (
        "AND NOT EXISTS (SELECT 1 FROM avisos_enviados a WHERE a.licitacion_id = l.id)"
        if hay_avisos else ""
    )
    en_doc = (
        "EXISTS (SELECT 1 FROM coincidencias c WHERE c.licitacion_id = l.id AND c.palabra LIKE :t)"
        if con_coincidencias else "0"
    )
    consulta = f"""
        SELECT * FROM (
            SELECT l.id, l.fuente, l.numero_proceso, l.titulo, l.organismo,
                   l.fecha_apertura, l.url,
                   (l.titulo LIKE :t OR l.descripcion LIKE :t OR l.organismo LIKE :t
                    OR l.numero_proceso LIKE :t) AS en_titulo,
                   {en_doc} AS en_doc,
                   EXISTS (SELECT 1 FROM licitacion_items i WHERE i.licitacion_id = l.id
                           AND (i.descripcion LIKE :t OR i.codigo_item LIKE :t)) AS en_renglon
            FROM licitaciones l
            WHERE {VIGENTE}
              {sin_avisar}
        ) WHERE en_titulo OR en_doc OR en_renglon
    """
    nuevos = {}
    for palabra in palabras:
        for r in conn.execute(consulta, {"t": f"%{palabra}%"}).fetchall():
            p = nuevos.setdefault(r["id"], {
                "id": r["id"], "fuente": r["fuente"], "numero_proceso": r["numero_proceso"],
                "titulo": r["titulo"], "organismo": r["organismo"],
                "fecha_apertura": r["fecha_apertura"], "url": r["url"], "palabras": {},
            })
            donde = []
            if r["en_titulo"]:
                donde.append("título")
            if r["en_doc"]:
                donde.append("documento")
            if r["en_renglon"]:
                donde.append("renglón")
            p["palabras"][palabra] = donde
    return nuevos


def _fecha(f):
    return f[:16].replace("T", " ") if f else "—"


def armar_mail(nuevos, app_url):
    """(asunto, texto, html) del resumen."""
    procesos = sorted(nuevos.values(), key=lambda p: (p["fecha_apertura"] or "9999", p["fuente"]))
    n = len(procesos)
    asunto = f"Radar de Licitaciones: {n} proceso{'s' if n != 1 else ''} nuevo{'s' if n != 1 else ''} con tus palabras clave"
    visibles = procesos[:MAX_EN_MAIL]

    lineas = [asunto, ""]
    filas = []
    for p in visibles:
        claves = ", ".join(f"{k} ({'/'.join(v)})" for k, v in sorted(p["palabras"].items()))
        link = f"{app_url}/licitacion/{p['id']}"
        lineas += [
            f"- [{p['fuente']}] {p['numero_proceso']} — {p['titulo'] or '(sin título)'}",
            f"  {p['organismo'] or ''} | Apertura: {_fecha(p['fecha_apertura'])}",
            f"  Palabras: {claves}",
            f"  {link}", "",
        ]
        filas.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e5e5'>{html.escape(p['fuente'])}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e5e5'><a href='{html.escape(link)}'>{html.escape(p['numero_proceso'])}</a></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e5e5'>{html.escape(p['titulo'] or '(sin título)')}"
            f"<br><span style='color:#666'>{html.escape(p['organismo'] or '')}</span></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e5e5;white-space:nowrap'>{html.escape(_fecha(p['fecha_apertura']))}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e5e5'>{html.escape(claves)}</td>"
            "</tr>"
        )
    if n > len(visibles):
        resto = f"… y {n - len(visibles)} más. Verlos todos en {app_url}"
        lineas.append(resto)
        filas.append(f"<tr><td colspan='5' style='padding:8px'>{html.escape(resto)}</td></tr>")

    cuerpo_html = (
        "<div style='font-family:Arial,sans-serif;font-size:14px;color:#222'>"
        f"<p>Aparecieron <b>{n}</b> proceso{'s' if n != 1 else ''} vigente{'s' if n != 1 else ''} "
        "que contienen alguna de las palabras clave del radar:</p>"
        "<table style='border-collapse:collapse;font-size:13px'>"
        "<tr style='background:#f3f3f3;text-align:left'><th style='padding:6px 8px'>Fuente</th>"
        "<th style='padding:6px 8px'>N° proceso</th><th style='padding:6px 8px'>Título / organismo</th>"
        "<th style='padding:6px 8px'>Apertura</th><th style='padding:6px 8px'>Palabras</th></tr>"
        + "".join(filas) +
        f"</table><p style='color:#888;font-size:12px'>Radar de Licitaciones — <a href='{html.escape(app_url)}'>{html.escape(app_url)}</a></p></div>"
    )
    return asunto, "\n".join(lineas), cuerpo_html


def enviar(asunto, texto, cuerpo_html, destinos):
    usuario = os.environ.get("SMTP_USUARIO")
    clave = os.environ.get("SMTP_CLAVE")
    if not usuario or not clave:
        raise RuntimeError("faltan SMTP_USUARIO y SMTP_CLAVE (secretos de GitHub): no se puede enviar el mail")
    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = usuario
    msg["To"] = ", ".join(destinos)
    msg.set_content(texto)
    msg.add_alternative(cuerpo_html, subtype="html")
    with smtplib.SMTP(os.environ.get("SMTP_SERVIDOR", "smtp.gmail.com"),
                      int(os.environ.get("SMTP_PUERTO", "587")), timeout=60) as s:
        s.starttls()
        s.login(usuario, clave)
        s.send_message(msg)


def run(probar=False):
    conn = db.get_connection()
    if not probar:  # --probar no escribe nada en la base
        preparar_tabla(conn)
    palabras = db.listar_palabras_clave(conn)
    if not palabras:
        print("No hay palabras clave guardadas: nada que avisar.")
        return 0

    # Primera vez: lo que ya estaba cargado NO se avisa (serian cientos de
    # procesos viejos de golpe); desde aca solo lo nuevo.
    if not probar:
        iniciado = conn.execute("SELECT 1 FROM avisos_enviados WHERE licitacion_id = 0").fetchone()
        if not iniciado:
            previos = detectar_nuevos(conn, palabras)
            conn.executemany("INSERT OR IGNORE INTO avisos_enviados (licitacion_id) VALUES (?)",
                             [(i,) for i in list(previos) + [0]])
            conn.commit()
            print(f"Alertas inicializadas: {len(previos)} procesos existentes marcados como ya vistos (no se envia mail).")
            return 0

    nuevos = detectar_nuevos(conn, palabras)
    if not nuevos:
        print("Sin procesos nuevos con palabras clave.")
        return 0
    app_url = os.environ.get("APP_URL", APP_URL_POR_DEFECTO).rstrip("/")
    asunto, texto, cuerpo_html = armar_mail(nuevos, app_url)
    destinos = [d.strip() for d in os.environ.get("ALERTA_DESTINO", DESTINO_POR_DEFECTO).split(",") if d.strip()]
    if probar:
        print(f"[PRUEBA] Para: {', '.join(destinos)}\n{texto}")
        return 0
    enviar(asunto, texto, cuerpo_html, destinos)
    conn.executemany("INSERT OR IGNORE INTO avisos_enviados (licitacion_id) VALUES (?)",
                     [(i,) for i in nuevos])
    conn.commit()
    print(f"Mail enviado a {', '.join(destinos)}: {len(nuevos)} procesos nuevos.")
    return len(nuevos)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probar", action="store_true", help="muestra el resumen sin enviar ni marcar")
    args = parser.parse_args()
    try:
        run(probar=args.probar)
        codigo = 1 if db_turso.ESCRITURAS_BLOQUEADAS else 0
    except BaseException as e:
        print(f"! alertas fallo: {e!r}")
        codigo = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
