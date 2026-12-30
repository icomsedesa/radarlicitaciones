"""Carga en la base las ordenes de compra de COMPR.AR adjudicadas a IcomSalud
(total y detalle por renglon). Incremental: solo abre las OC que todavia no
estan cargadas y cuyo proceso existe en el radar.

Necesita la credencial de COMPR.AR guardada en /configuracion y la clave
SECRETS_ENCRYPTION_KEY (la misma de la app) para descifrarla.

Uso:
    python -m src.cargar_oc_comprar_ar
"""
import os
import sys

from src import db, db_turso


def run(max_docs=60) -> int:
    if not os.environ.get("SECRETS_ENCRYPTION_KEY") and not os.path.exists(
        os.path.join(os.path.dirname(db.__file__), "..", "data", ".secret.key")
    ):
        print("Omitido: falta SECRETS_ENCRYPTION_KEY (secreto de GitHub) para leer la credencial de COMPR.AR.")
        return 0
    from src.connectors import comprar_ar_oc

    conn = db.get_connection()
    try:
        existentes = {r["numero_oc"] for r in conn.execute("SELECT numero_oc FROM ordenes_compra").fetchall()} \
            if _tiene_tabla(conn) else set()
        procesos = {r["numero_proceso"] for r in conn.execute(
            "SELECT numero_proceso FROM licitaciones WHERE fuente='comprar_ar'").fetchall()}
        print(f"{len(existentes)} ordenes de compra ya cargadas; {len(procesos)} procesos de COMPR.AR en el radar")
        datos = comprar_ar_oc.fetch(conocidos=existentes, procesos_validos=procesos, max_docs=max_docs)
        n = 0
        for d in datos:
            if db.guardar_oc(conn, "comprar_ar", d["numero_proceso"], d["oc"]):
                db.set_ofertas_oc(conn, "comprar_ar", d["numero_proceso"], [d["oc"]])
                n += 1
        print(f"{n} ordenes de compra guardadas ({len(datos)} leidas)")
        return 0
    finally:
        conn.close()


def _tiene_tabla(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ordenes_compra'").fetchone() is not None


if __name__ == "__main__":
    try:
        codigo = run(int(sys.argv[1]) if len(sys.argv) > 1 else 60)
        if db_turso.ESCRITURAS_BLOQUEADAS:
            print("!! TURSO BLOQUEO LAS ESCRITURAS (cuota agotada): no se guardo nada.")
            codigo = 1
    except BaseException as e:
        print(f"! fallo: {e!r}")
        codigo = 0  # no dejar el job en rojo por un portal ajeno
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
