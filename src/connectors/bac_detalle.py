"""Renglones y texto de los procesos VIGENTES de BAC (CABA), sin login.

La lista en vivo de BAC (ListarAperturaProxima) no trae renglones, y el CSV
anual solo cubre procesos viejos: por eso los vigentes aparecian sin
renglones. La pagina publica de cada proceso (VistaPreviaPliegoCiudadano)
si muestra "Detalle de productos o servicios" y todo el texto del proceso
(objeto, condiciones, requisitos). Los PDF de los pliegos no son publicos.

Los links de la lista son postbacks de ASP.NET (sin URL directa), asi que se
navega la UI y se vuelve con go_back, igual que bac_adjudicaciones.py.
"""
import re
import time

from playwright.sync_api import sync_playwright

from src.connectors.bac_adjudicaciones import (
    FILAS_POR_PAGINA, HOME_URL, TABLA, _esperar_lista, _filas, _total_paginas,
)

URLS_LISTAS = [
    "https://buenosairescompras.gob.ar/ListarAperturaProxima.aspx",
]
TABLA_RENGLONES = "table[id$='gvLineaPliego']"


def _num_ar(texto: str):
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _parse_cantidad(texto: str):
    m = re.match(r"\s*([\d.,]+)\s*(.*)", texto or "")
    if not m:
        return None, None
    return _num_ar(m.group(1)), (m.group(2).strip() or None)


def _leer_proceso(page) -> dict:
    """Lee la pagina de proceso abierta: renglones + texto SIN los renglones
    (el texto de los renglones se busca aparte, en la vista Renglones)."""
    items = []
    texto_renglones = ""
    tabla = page.locator(TABLA_RENGLONES)
    if tabla.count():
        texto_renglones = tabla.first.inner_text()
        for tr in tabla.first.locator("tr").all():
            tds = tr.locator("td").all()
            if len(tds) < 5:
                continue  # encabezado o fila de paginado
            cantidad, unidad = _parse_cantidad(tds[4].text_content())
            # el portal trunca la descripcion en pantalla ("... Ver mas"); el
            # texto completo esta en el tooltip del "Ver mas".
            ver_mas = tds[3].locator("span[id$='lblVerMasDescripcion']")
            completa = ver_mas.first.get_attribute("data-original-title") if ver_mas.count() else None
            descripcion = " ".join((completa or tds[3].text_content() or "").split())
            items.append({
                "numero_renglon": (tds[0].text_content() or "").strip(),
                "codigo_item": (tds[2].text_content() or "").strip(),
                "descripcion": descripcion,
                "cantidad": cantidad,
                "unidad": unidad,
                "precio_unitario": None,
                "moneda": None,
                "clasificacion": (tds[1].text_content() or "").strip(),
            })
    cuerpo = page.inner_text("body")
    i = cuerpo.find("Proceso de compra")  # descarta el menu del portal
    if i > 0:
        cuerpo = cuerpo[i:]
    if texto_renglones:
        cuerpo = cuerpo.replace(texto_renglones, " ")
    return {"items": items, "texto": cuerpo, "url": page.url}


def _ir_a_pagina(page, url: str, pagina: int):
    page.goto(HOME_URL, wait_until="domcontentloaded")
    page.goto(url, wait_until="domcontentloaded")
    _esperar_lista(page)
    if pagina > 1:
        page.evaluate("__doPostBack('ctl00$CPH1$GridListaPliegos', 'Page$" + str(pagina) + "')")
        _esperar_lista(page)


def fetch(numeros, presupuesto_seg: float | None = 1500) -> dict[str, dict]:
    """{numero_proceso: {"items", "texto", "url"}} para los `numeros`
    pedidos que se encuentren en las listas vigentes del portal. Los que no
    aparecen (ya cerraron, o el portal no los lista) quedan fuera."""
    inicio = time.time()
    pendientes = set(numeros)
    resultado = {}

    def sin_tiempo():
        return presupuesto_seg is not None and time.time() - inicio > presupuesto_seg

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        try:
            for url in URLS_LISTAS:
                if not pendientes or sin_tiempo():
                    break
                _ir_a_pagina(page, url, 1)
                total = _total_paginas(page)
                for pagina in range(1, total + 1):
                    if not pendientes or sin_tiempo():
                        break
                    try:
                        if pagina > 1:
                            page.evaluate("__doPostBack('ctl00$CPH1$GridListaPliegos', 'Page$" + str(pagina) + "')")
                            _esperar_lista(page)
                        objetivos = [n for n, _ in _filas(page) if n in pendientes]
                    except Exception as e:
                        print(f"  ! error leyendo pagina {pagina}: {str(e)[:100]}")
                        continue
                    for numero in objetivos:
                        if sin_tiempo():
                            break
                        try:
                            with page.expect_navigation(timeout=30000):
                                page.locator(TABLA).get_by_role("link", name=numero, exact=True).click()
                            page.wait_for_selector("text=Detalle de productos o servicios", timeout=20000)
                            resultado[numero] = _leer_proceso(page)
                            pendientes.discard(numero)
                            page.go_back(wait_until="domcontentloaded")
                            _esperar_lista(page)
                            print(f"  {numero}: {len(resultado[numero]['items'])} renglones")
                        except Exception as e:
                            print(f"  ! {numero}: {str(e)[:120]}")
                            for intento in range(3):  # recuperar la lista donde estabamos
                                try:
                                    _ir_a_pagina(page, url, pagina)
                                    break
                                except Exception as e2:
                                    print(f"  (recuperando la lista, intento {intento + 1}: {str(e2)[:80]})")
                                    page.wait_for_timeout(5000)
                            else:
                                print("  ! no se pudo volver a la lista, se corta la corrida")
                                return resultado
        finally:
            browser.close()
    return resultado


if __name__ == "__main__":
    import sys

    nums = sys.argv[1:] or ["434-4292-CME26"]
    for n, d in fetch(nums).items():
        print(n, d["url"], len(d["items"]), "renglones;", len(d["texto"]), "caracteres de texto")
        print(d["items"][:1])
