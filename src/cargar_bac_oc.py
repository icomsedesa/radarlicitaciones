"""Carga los adjudicatarios de BAC (ordenes de compra publicas) en la base.

Guarda, de cada orden de compra publica: adjudicatario, importe total y el
detalle por renglon (tablas ordenes_compra / oc_renglones), mas el
adjudicatario como "oferta" para Comparativas.

Si ya hay cotizaciones de Oppen cargadas (participaciones), lee SOLO los
procesos en los que participamos y que todavia no tienen OC cargada; si no,
lee todos los "Adjudicado" de los ultimos 30 dias. Va DESPUES de refresh_live
(que inserta los procesos de los ultimos 30 dias) y de sync_oppen.

Uso:
    python -m src.cargar_bac_oc [max_procesos]
"""
import os
import sys

from src import db, db_turso
from src.connectors import bac_adjudicaciones


def run(max_procesos=150) -> int:
    conn = db.get_connection()
    try:
        participados = db.procesos_participados(conn, "bac")
        if participados:
            conocidos = db.numeros_con_oc(conn, "bac")
            solo = participados
            print(f"{len(participados)} procesos de BAC en los que participamos; "
                  f"{len(participados & conocidos)} ya tienen OC cargada")
        else:
            conocidos = db.procesos_con_ofertas(conn, "bac")
            solo = None
            print(f"Sin participaciones de Oppen: se leen todos los adjudicados ({len(conocidos)} ya cargados)")
        datos = bac_adjudicaciones.fetch(conocidos=conocidos, max_procesos=max_procesos, solo=solo)
        n = n_oc = 0
        for d in datos:
            for oc in d["ofertas"]:
                if oc.get("numero_oc") and db.guardar_oc(conn, "bac", d["numero_proceso"], oc):
                    n_oc += 1
            if db.set_ofertas_oc(conn, "bac", d["numero_proceso"], d["ofertas"]):
                n += 1
        print(f"{n_oc} ordenes de compra guardadas, {n} procesos con adjudicatario en Comparativas ({len(datos)} leidos)")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        codigo = run(int(sys.argv[1]) if len(sys.argv) > 1 else 150)
        if db_turso.ESCRITURAS_BLOQUEADAS:
            print("!! TURSO BLOQUEO LAS ESCRITURAS (cuota agotada): no se guardo nada.")
            codigo = 1
    except BaseException as e:
        print(f"! fallo: {e!r}")
        codigo = 0  # no dejar el job en rojo por un portal ajeno
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
