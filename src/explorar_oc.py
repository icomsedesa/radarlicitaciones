"""Explora donde estan las ordenes de compra (lo adjudicado) en los portales
con la cuenta de proveedor, para poder armar el conector. SOLO NAVEGA y
vuelca capturas/HTML a data/explorar/: no envia formularios ni cambia nada.

Lo corre quien tiene la cuenta (usa la credencial guardada en /configuracion).
Al ingresar acepta como notificadas las notificaciones que bloquean el
acceso (autorizado por el titular) y las imprime.

Uso:
    python -m src.explorar_oc comprar_ar        # escritorio y menus
    python -m src.explorar_oc comprar_ar_oc     # "Mis documentos contractuales" (lo adjudicado)
    python -m src.explorar_oc bac

Despues revisar data/explorar/oc_*.png / .html (o pasarselos a Claude).
"""
import re
import sys

from playwright.sync_api import sync_playwright

from src.connectors.ofertas_comunes import limpiar, volcar_debug
from src.connectors.portal_auth import (
    login_bac, login_comprar_ar, obtener_credencial,
)

PALABRAS = re.compile(r"orden(?:es)? de compra|contrato|contractual|adjudic", re.I)


def _candidatos(page):
    """Links del escritorio que parecen llevar a ordenes de compra/contratos."""
    vistos, resultado = set(), []
    for a in page.locator("a").all():
        try:
            texto = limpiar(a.inner_text())
        except Exception:
            continue
        if texto and len(texto) < 80 and PALABRAS.search(texto) and texto not in vistos:
            vistos.add(texto)
            resultado.append(texto)
    return resultado


def comprar_ar():
    from src.connectors.comprar_ar_ofertas import _ir_a_escritorio_por_nav, _esperar_sin_overlay

    usuario, password = obtener_credencial("comprar_ar")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless="--visible" not in sys.argv)
        page = browser.new_page()
        page.set_default_timeout(45000)
        try:
            login_comprar_ar(page, usuario, password)
            volcar_debug(page, "oc_comprar_ar_0_escritorio")
            candidatos = _candidatos(page)
            print(f"Links que parecen de ordenes de compra / contratos: {candidatos}")
            for i, texto in enumerate(candidatos[:6]):
                try:
                    page.get_by_role("link", name=texto, exact=True).first.click(force=True)
                    page.wait_for_load_state("networkidle")
                    _esperar_sin_overlay(page)
                    volcar_debug(page, f"oc_comprar_ar_{i + 1}_{re.sub(r'[^A-Za-z0-9]+', '_', texto)[:30]}")
                    _ir_a_escritorio_por_nav(page)
                except Exception as e:
                    print(f"  ! no se pudo abrir '{texto}': {str(e)[:120]}")
        finally:
            browser.close()


RE_DOC = re.compile(r"\d+(?:/\d+)?-\d+-[A-Z]{2,4}\d{2}")


def comprar_ar_oc():
    """Entra a "Mis documentos contractuales" (documentos generados en los
    procesos donde fuimos adjudicados), vuelca el listado y abre el primer
    documento para ver el detalle por renglon."""
    usuario, password = obtener_credencial("comprar_ar")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless="--visible" not in sys.argv)
        page = browser.new_page()
        page.set_default_timeout(45000)
        try:
            login_comprar_ar(page, usuario, password)
            page.click("#ctl00_CPH1_lnkMisDocumentosContractuales", force=True)
            page.wait_for_load_state("networkidle")
            volcar_debug(page, "oc_comprar_ar_docs_1_listado")
            enlaces = [limpiar(a.inner_text()) for a in page.locator("a").all()]
            docs = [t for t in enlaces if RE_DOC.fullmatch(t)]
            print(f"Documentos listados en esta pagina: {len(docs)}; primeros: {docs[:5]}")
            if docs:
                page.get_by_role("link", name=docs[0], exact=True).first.click(force=True)
                page.wait_for_load_state("networkidle")
                volcar_debug(page, "oc_comprar_ar_docs_2_detalle")
        finally:
            browser.close()


def bac():
    usuario, password = obtener_credencial("bac")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless="--visible" not in sys.argv)
        page = browser.new_page()
        page.set_default_timeout(45000)
        try:
            login_bac(page, usuario, password)
            volcar_debug(page, "oc_bac_0_escritorio")
            for i, menu in enumerate(("Buscar Orden de Compra", "Buscar Documento Contractual")):
                try:
                    page.get_by_text("Buscar", exact=True).first.click(force=True)
                    page.get_by_text(menu, exact=True).first.click(force=True)
                    page.wait_for_load_state("networkidle")
                    volcar_debug(page, f"oc_bac_{i + 1}_{re.sub(r'[^A-Za-z0-9]+', '_', menu)[:30]}")
                except Exception as e:
                    print(f"  ! no se pudo abrir '{menu}': {str(e)[:120]}")
        finally:
            browser.close()


if __name__ == "__main__":
    portal = sys.argv[1] if len(sys.argv) > 1 else ""
    if portal == "comprar_ar":
        comprar_ar()
    elif portal == "comprar_ar_oc":
        comprar_ar_oc()
    elif portal == "bac":
        bac()
    else:
        print(__doc__)
