"""Ordenes de compra adjudicadas a IcomSalud en COMPR.AR (Nacion): total y
detalle por renglon.

Requiere la cuenta de proveedor (usa la credencial guardada en /configuracion):
"Mi escritorio" -> "Mis documentos contractuales" lista los documentos
contractuales generados en procesos donde fuimos adjudicados (hoy ~30, en
paginas de 10), y cada uno abre la ficha "Ver documento contractual" con el
numero de OC, el numero de proceso, el adjudicatario, los renglones (cantidad,
precio unitario, total) y el importe total.

Estructura verificada con las capturas del 30-dic-2026 (src/explorar_oc.py).
La navegacion es por postbacks de ASP.NET, y revisitar URLs con `qs=` no es
confiable en este portal: se vuelve al listado por el menu, no por goto().
"""
import re

from playwright.sync_api import sync_playwright

from src.connectors.ofertas_comunes import limpiar, volcar_debug
from src.connectors.portal_auth import login_comprar_ar, obtener_credencial

TABLA = "#ctl00_CPH1_gridResultado"
GRILLA = "ctl00$CPH1$gridResultado"
TARJETA = "#ctl00_CPH1_lnkMisDocumentosContractuales"
RE_OC = re.compile(r"^\d+(?:/\d+)?-\d+-OC\d{2}$")

MONEDAS = (("PESO", "ARS"), ("DOLAR", "USD"), ("DÓLAR", "USD"), ("EURO", "EUR"))


def _num_ar(texto):
    """'812.500,00' -> 812500.0"""
    m = re.search(r"[\d.]+,\d{2}|\d+", texto or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _moneda(texto):
    t = (texto or "").upper()
    for clave, codigo in MONEDAS:
        if clave in t:
            return codigo
    return None


def parsear_listado(page) -> list[dict]:
    """Filas de la pagina actual del listado: [{numero_oc, numero_proceso, estado}]."""
    filas = []
    for tr in page.locator(f"{TABLA} > tbody > tr").all():
        tds = tr.locator("> td").all()
        if len(tds) < 9:
            continue  # encabezado o fila del paginado
        numero_oc = limpiar(tds[0].inner_text())
        if RE_OC.match(numero_oc):
            filas.append({
                "numero_oc": numero_oc,
                "numero_proceso": limpiar(tds[2].inner_text()),
                "estado": limpiar(tds[8].inner_text()),
            })
    return filas


def _paginas(page) -> list[int]:
    """Numeros de pagina del paginado (la actual no es un link)."""
    nums = {1}
    for a in page.locator(f"{TABLA} tr.pagination-gv a").all():
        t = limpiar(a.inner_text())
        if t.isdigit():
            nums.add(int(t))
    return sorted(nums)


def parsear_detalle(page) -> dict | None:
    """Datos de la ficha "Ver documento contractual" abierta, en el formato
    que espera db.guardar_oc, o None si no se reconoce la estructura."""
    cuerpo = page.inner_text("body")
    m_oc = re.search(r"N[uú]mero Orden de compra:\s*\n*\s*(\S+)", cuerpo)
    if not m_oc:
        return None

    def despues(etiqueta, desde=0, patron=r"(.+)"):
        m = re.search(re.escape(etiqueta) + r"\s*\n*\s*" + patron, cuerpo[desde:])
        return m.group(1).strip() if m else None

    i_adj = cuerpo.find("Datos adjudicatario")
    i_tot = cuerpo.find("Total documento contractual")
    m_total = re.search(r"Importe total\s*\n*\s*([\d.]+,\d{2})", cuerpo[max(i_tot, 0):])
    m_mon = re.search(r"Moneda\s*\n*\s*([^\n]+)", cuerpo[max(i_tot, 0):])
    return {
        "numero_oc": m_oc.group(1),
        "numero_proceso": despues("Número procedimiento:", patron=r"(\S+)"),
        "proveedor": despues("Razón social:", max(i_adj, 0)),
        "cuit": despues("Número CUIT/CUIL/NIT:", max(i_adj, 0), r"([\d-]+)"),
        "monto": _num_ar(m_total.group(1)) if m_total else None,
        "moneda": _moneda(m_mon.group(1)) if m_mon else None,
        "fecha_oferta": despues("Fecha autorización:", patron=r"(\d{2}/\d{2}/\d{4})"),
        "es_ganadora": True,
        "renglones": _renglones(page),
    }


def _renglones(page) -> list[dict]:
    """Tabla "Detalle del Documento Contractual" (la de "Detalle de entrega"
    no tiene precios y se descarta por no tener la columna 'precio unitario')."""
    renglones = []
    for tabla in page.locator("table").all():
        filas = tabla.locator("tr").all()
        if not filas:
            continue
        cab = [" ".join((c.text_content() or "").split()).lower() for c in filas[0].locator("th, td").all()]
        if not ("precio unitario" in cab and "total" in cab and "renglón" in cab):
            continue
        col = {nombre: i for i, nombre in enumerate(cab)}
        for tr in filas[1:]:
            tds = tr.locator("> td").all()
            if len(tds) < len(cab):
                continue

            def cel(nombre):
                i = col.get(nombre)
                return " ".join((tds[i].text_content() or "").split()) if i is not None else ""

            renglones.append({
                "numero_renglon": cel("renglón"),
                "codigo_item": cel("código catálogo"),
                "descripcion": cel("descripción"),
                "cantidad": _num_ar(cel("cantidad")),
                "unidad": cel("unidad medida") or None,
                "precio_unitario": _num_ar(cel("precio unitario")),
                "total": _num_ar(cel("total")),
                "moneda": _moneda(cel("moneda")),
            })
        if renglones:
            break
    return renglones


def _esperar(page, timeout=15000):
    try:
        page.wait_for_selector("#divPanelFondoTransparente", state="hidden", timeout=timeout)
    except Exception:
        pass


def _entrar_listado(page):
    """Desde el escritorio, abre "Mis documentos contractuales"."""
    page.click(TARJETA, force=True)
    page.wait_for_load_state("networkidle")
    _esperar(page)
    page.wait_for_selector(TABLA, timeout=30000)


def _ir_a_pagina(page, pagina: int):
    if pagina > 1:
        page.evaluate(f"__doPostBack('{GRILLA}', 'Page${pagina}')")
        page.wait_for_load_state("networkidle")
        _esperar(page)
        page.wait_for_selector(TABLA, timeout=30000)


def _ubicar(page, pagina: int):
    """Deja el navegador en el listado, en la pagina pedida, partiendo siempre
    del escritorio (con el link real de navegacion, no con goto())."""
    from src.connectors.comprar_ar_ofertas import _ir_a_escritorio_por_nav
    _ir_a_escritorio_por_nav(page)
    _entrar_listado(page)
    _ir_a_pagina(page, pagina)


def listar(page) -> list[dict]:
    """Todos los documentos del listado, con su pagina: [{numero_oc,
    numero_proceso, estado, pagina}]."""
    _entrar_listado(page)
    resultado = []
    for pagina in _paginas(page):
        _ir_a_pagina(page, pagina)
        resultado += [{**f, "pagina": pagina} for f in parsear_listado(page)]
    return resultado


def fetch(conocidos=None, procesos_validos=None, max_docs: int = 60, headless: bool = True) -> list[dict]:
    """[{numero_proceso, oc: {...}}] de las OC adjudicadas a IcomSalud que
    todavia no estan en `conocidos` (set de numero_oc) y, si se indica,
    cuyo proceso este en `procesos_validos` (los que existen en el radar)."""
    conocidos = set(conocidos or [])
    usuario, password = obtener_credencial("comprar_ar")
    resultado = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        page = browser.new_page()
        page.set_default_timeout(45000)
        try:
            login_comprar_ar(page, usuario, password)
            documentos = listar(page)
            nuevos = [d for d in documentos
                      if d["numero_oc"] not in conocidos
                      and (procesos_validos is None or d["numero_proceso"] in procesos_validos)]
            print(f"  {len(documentos)} documentos contractuales en el portal; {len(nuevos)} nuevos para cargar")
            for d in nuevos[:max_docs]:
                try:
                    _ubicar(page, d["pagina"])
                    page.get_by_role("link", name=d["numero_oc"], exact=True).first.click(force=True)
                    page.wait_for_load_state("networkidle")
                    _esperar(page)
                    page.wait_for_selector("text=Ver documento contractual", timeout=30000)
                    oc = parsear_detalle(page)
                    if not oc:
                        print(f"  ! {d['numero_oc']}: no se reconocio la ficha")
                        volcar_debug(page, f"oc_comprar_ar_sin_datos_{d['numero_oc'].replace('/', '_')}")
                        continue
                    oc["numero_proceso"] = d["numero_proceso"] or oc.get("numero_proceso")
                    resultado.append({"numero_proceso": oc["numero_proceso"], "oc": oc})
                    print(f"  {d['numero_oc']} ({oc['numero_proceso']}): {len(oc['renglones'])} renglones, total {oc['monto']}")
                except Exception as e:
                    print(f"  ! {d['numero_oc']}: {str(e)[:120]}")
        finally:
            browser.close()
    return resultado
