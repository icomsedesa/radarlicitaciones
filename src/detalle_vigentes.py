"""Lee el detalle de los procesos VIGENTES (renglones + texto) y busca en el
texto las palabras clave guardadas.

Es incremental: solo procesa los vigentes que nunca se leyeron, o que se
leyeron con otra lista de palabras clave (al agregar una palabra, se vuelven
a revisar los vigentes para buscarla). Lo que se guarda es chico: los
renglones nuevos y, por cada palabra encontrada, un fragmento de contexto.

Uso:
    python -m src.detalle_vigentes                  # BAC y COMPR.AR
    python -m src.detalle_vigentes --solo bac --max 20
"""
import argparse
import os
import sys

from src import coincidencias, db, db_turso
from src.connectors import bac_detalle, comprar_ar_items


def _leer_bac(numeros):
    return bac_detalle.fetch(numeros)


def _leer_comprar_ar(numeros):
    return comprar_ar_items.fetch_renglones_batch(numeros)


FUENTES = {
    "bac": _leer_bac,
    "comprar_ar": _leer_comprar_ar,
}


# tope por corrida y fuente (COMPR.AR no tiene presupuesto de tiempo propio y
# es lento: 80 procesos por dia alcanzan, la carga es incremental)
LIMITES = {"comprar_ar": 80}


def run(solo=None, max_procesos=150):
    conn = db.get_connection()
    palabras = db.listar_palabras_clave(conn)
    huella = coincidencias.hash_palabras(palabras)
    print(f"{len(palabras)} palabras clave (huella {huella})")
    total_leidos = 0
    for fuente, leer in FUENTES.items():
        if solo and fuente not in solo:
            continue
        if db_turso.ESCRITURAS_BLOQUEADAS:
            print(f"== {fuente} == (omitida: la base rechaza escrituras)")
            continue
        pendientes = db.procesos_para_detalle(conn, fuente, huella, limite=LIMITES.get(fuente, max_procesos))
        print(f"== {fuente}: {len(pendientes)} procesos vigentes por leer ==")
        if not pendientes:
            continue
        ids = {numero: lic_id for lic_id, numero in pendientes}
        try:
            leidos = leer(list(ids))
        except Exception as e:
            print(f"  ! error leyendo {fuente}: {e!r}")
            continue
        n_items = n_coinc = 0
        for numero, dato in leidos.items():
            texto = dato.get("texto")
            if texto is None:
                continue  # no se pudo leer: queda pendiente para la proxima corrida
            encontradas = coincidencias.buscar(texto, palabras)
            db.guardar_detalle(
                conn, fuente, numero, ids[numero], dato.get("items") or [],
                encontradas, huella, url=dato.get("url"),
            )
            total_leidos += 1
            n_items += len(dato.get("items") or [])
            n_coinc += len(encontradas)
        print(f"  {len(leidos)} leidos: {n_items} renglones, {n_coinc} coincidencias de palabras clave")
    conn.close()
    print(f"\nTotal: {total_leidos} procesos leidos")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--solo", default="", help="solo estas fuentes (bac,comprar_ar)")
    parser.add_argument("--max", type=int, default=150)
    args = parser.parse_args()
    solo = [x.strip() for x in args.solo.split(",") if x.strip()]
    try:
        run(solo=solo, max_procesos=args.max)
        codigo = 1 if db_turso.ESCRITURAS_BLOQUEADAS else 0
    except BaseException as e:
        print(f"! fallo: {e!r}")
        codigo = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
