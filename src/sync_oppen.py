"""Carga en el radar las cotizaciones de IcomSalud (Oppen) para saber en que
procesos participamos.

Una cotizacion cuenta como participacion si esta enviada o mas adelante (no
borrador): Enviado, En negociacion, Aceptado, Rechazado o Vencido -- el estado
cambia cuando se adjudica o se emite la orden de compra, por eso se vuelve a
leer todos los dias. Solo clientes del grupo PU (publicos).

Entrada: la API REST de Oppen (--api, ver src/connectors/oppen.py) o un JSON
con la lista de cotizaciones (campos SerNr, TransDate, CustCode, CustName,
RefStr, Status, Total, Currency, AcceptedDate).

Uso:
    python -m src.sync_oppen --api             # lee de Oppen (OPPEN_USUARIO/OPPEN_CLAVE)
    python -m src.sync_oppen --api --probar    # lee y muestra, sin escribir en la base
    python -m src.sync_oppen cotizaciones.json
    python -m src.sync_oppen --revincular      # solo reintenta vincular
"""
import json
import os
import sys

from src import db, db_turso

ESTADOS_PARTICIPACION = tuple(db.ESTADOS_COTIZACION)  # 5, 1, 2, 3, 4 (no 0 = borrador)


def _informe_vinculo(datos):
    """Solo lectura: cuantas cotizaciones se vincularian con procesos del
    radar, por fuente, y que referencias quedan sin vincular."""
    from collections import Counter
    conn = db.get_connection()
    indice = db._indice_procesos(conn)
    fuente_de = {r["id"]: r["fuente"] for r in conn.execute("SELECT id, fuente FROM licitaciones").fetchall()}
    conn.close()
    por_fuente, sin_ref, sin_vinculo = Counter(), 0, Counter()
    for c in datos:
        ref = (c.get("RefStr") or "").strip()
        if not ref:
            sin_ref += 1
            continue
        lic = db.vincular_referencia(ref, indice)
        if lic:
            por_fuente[fuente_de.get(lic, "?")] += 1
        else:
            sin_vinculo[ref.upper()] += 1
    n_vinc = sum(por_fuente.values())
    print(f"Vinculables con un proceso del radar: {n_vinc} de {len(datos)}")
    print("  por fuente:", dict(por_fuente.most_common()))
    print(f"  sin referencia: {sin_ref} | con referencia pero sin proceso en el radar: {sum(sin_vinculo.values())}")
    print("  ejemplos sin vincular:", [r for r, _ in sin_vinculo.most_common(12)])
    ars = Counter()
    for c in datos:
        if (c.get("Currency") or "ARS") == "ARS":
            ars[db.ESTADOS_COTIZACION.get(c["Status"], c["Status"])] += c.get("Total") or 0
    print("  importe ARS por estado:", {k: round(v) for k, v in ars.items()})


def run(archivo=None, revincular=False, api=False, probar=False):
    if api:
        from src.connectors import oppen
        if not oppen.credenciales_configuradas():
            print("Oppen omitido: faltan OPPEN_USUARIO y OPPEN_CLAVE (secretos de GitHub / .env).")
            return
        if probar:
            oppen.diagnostico()
        datos = oppen.fetch_cotizaciones()
        print(f"{len(datos)} cotizaciones leidas de Oppen")
        if probar:
            from collections import Counter
            print("por estado:", dict(Counter(db.ESTADOS_COTIZACION.get(c["Status"], c["Status"]) for c in datos)))
            _informe_vinculo(datos)
            return
        archivo = None
    conn = db.get_connection()
    if api or archivo:
        if archivo:
            with open(archivo, encoding="utf-8") as f:
                datos = json.load(f)
        cotizaciones = [c for c in datos if c.get("Status") in ESTADOS_PARTICIPACION]
        n, vinculadas, escritas = db.sincronizar_participaciones(conn, cotizaciones)
        print(f"{n} cotizaciones ({len(datos) - n} descartadas por borrador/otro estado): "
              f"{vinculadas} vinculadas con un proceso del radar, {escritas} escritas")
    if revincular or archivo or api:
        print(f"{db.revincular_participaciones(conn)} vinculadas ahora a procesos ingestados despues")
    sin = conn.execute("SELECT COUNT(*) c FROM participaciones WHERE licitacion_id IS NULL").fetchone()["c"]
    print(f"Participaciones sin proceso vinculado: {sin}")
    conn.close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    try:
        run(archivo=args[0] if args else None, revincular="--revincular" in sys.argv,
            api="--api" in sys.argv, probar="--probar" in sys.argv)
        codigo = 1 if db_turso.ESCRITURAS_BLOQUEADAS else 0
    except BaseException as e:
        print(f"! fallo: {e!r}")
        codigo = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
