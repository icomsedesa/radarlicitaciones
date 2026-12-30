"""Carga en el radar las cotizaciones de IcomSalud (Oppen) para saber en que
procesos participamos.

Una cotizacion cuenta como participacion si esta enviada o mas adelante (no
borrador): Enviado, En negociacion, Aceptado, Rechazado o Vencido -- el estado
cambia cuando se adjudica o se emite la orden de compra, por eso se vuelve a
leer todos los dias. Solo clientes del grupo PU (publicos).

Entrada: un JSON con la lista de cotizaciones de Oppen (campos SerNr,
TransDate, CustCode, CustName, RefStr, Status, Total, Currency,
AcceptedDate). Como llega ese archivo (API de Oppen, script en el servidor)
es independiente de este modulo.

Uso:
    python -m src.sync_oppen cotizaciones.json
    python -m src.sync_oppen --revincular      # solo reintenta vincular
"""
import json
import os
import sys

from src import db, db_turso

ESTADOS_PARTICIPACION = tuple(db.ESTADOS_COTIZACION)  # 5, 1, 2, 3, 4 (no 0 = borrador)


def run(archivo=None, revincular=False):
    conn = db.get_connection()
    if archivo:
        with open(archivo, encoding="utf-8") as f:
            datos = json.load(f)
        cotizaciones = [c for c in datos if c.get("Status") in ESTADOS_PARTICIPACION]
        n, vinculadas, escritas = db.sincronizar_participaciones(conn, cotizaciones)
        print(f"{n} cotizaciones ({len(datos) - n} descartadas por borrador/otro estado): "
              f"{vinculadas} vinculadas con un proceso del radar, {escritas} escritas")
    if revincular or archivo:
        print(f"{db.revincular_participaciones(conn)} vinculadas ahora a procesos ingestados despues")
    sin = conn.execute("SELECT COUNT(*) c FROM participaciones WHERE licitacion_id IS NULL").fetchone()["c"]
    print(f"Participaciones sin proceso vinculado: {sin}")
    conn.close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    try:
        run(archivo=args[0] if args else None, revincular="--revincular" in sys.argv)
        codigo = 1 if db_turso.ESCRITURAS_BLOQUEADAS else 0
    except BaseException as e:
        print(f"! fallo: {e!r}")
        codigo = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
