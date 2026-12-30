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
    por_fuente, sin_ref = Counter(), 0
    licit_sin_proceso, no_licit = Counter(), Counter()
    ars = Counter()
    for c in datos:
        ref = (c.get("RefStr") or "").strip()
        if not ref:
            sin_ref += 1
            continue
        lic = db.vincular_referencia(ref, indice, c.get("CustName"), c.get("TransDate"))
        if lic:
            por_fuente[fuente_de.get(lic, "?")] += 1
        elif db.es_referencia_licitatoria(ref):
            licit_sin_proceso[ref.upper()] += 1
        else:
            no_licit[ref.upper()] += 1
            continue
        if (c.get("Currency") or "ARS") == "ARS":
            ars[db.ESTADOS_COTIZACION.get(c["Status"], c["Status"])] += c.get("Total") or 0
    n_vinc = sum(por_fuente.values())
    n_lic = n_vinc + sum(licit_sin_proceso.values())
    print(f"Cotizaciones con Referencia licitatoria (cuentan): {n_lic} de {len(datos)}")
    print(f"  vinculadas con un proceso del radar: {n_vinc}  por fuente: {dict(por_fuente.most_common())}")
    print(f"  licitatorias que todavia no estan en el radar: {sum(licit_sin_proceso.values())}"
          f"  ej: {[r for r, _ in licit_sin_proceso.most_common(8)]}")
    print(f"Excluidas: {sin_ref} sin Referencia + {sum(no_licit.values())} con Referencia que no es un proceso")
    print(f"  ejemplos excluidos: {[r for r, _ in no_licit.most_common(15)]}")
    print("Importe ARS por estado (solo licitatorias, lo que muestra la torta):",
          {k: round(v) for k, v in ars.items()})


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
        n, vinculadas, escritas, descartadas = db.sincronizar_participaciones(conn, cotizaciones)
        print(f"{n} cotizaciones con Referencia licitatoria ({descartadas} descartadas por no serlo, "
              f"{len(datos) - len(cotizaciones)} por borrador/otro estado): "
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
