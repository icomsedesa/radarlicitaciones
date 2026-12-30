"""Login autenticado en COMPR.AR/BAC, compartido entre los conectores de
comparativas (comprar_ar_ofertas.py, bac_ofertas.py) y src/explorar_login.py.

Selectores verificados contra capturas reales del login logueandose con la
cuenta de IcomSalud (25-sep-2026 / 28-sep-2026).
"""
import re

from src import db, secrets_store

# Botones con los que los portales piden "dar por notificado" al usuario.
_BOTON_NOTIFICACION = re.compile(
    r"^\s*(aceptar|acepto|notificad[oa]|notificarme|entendido|continuar|ok|cerrar)\s*$", re.I
)
_DIALOGOS = "[role=dialog]:visible, .modal.in:visible, .modal.show:visible, .ui-dialog:visible"


def aceptar_notificaciones(page, max_rondas: int = 10) -> list[str]:
    """Si al ingresar el portal muestra notificaciones que bloquean el avance
    (un cuadro que exige "Notificado"/"Aceptar"), las da por notificadas.
    Autorizado expresamente por el titular de la cuenta.

    Solo toca cuadros visibles cuyo texto habla de una notificacion/aviso/
    comunicado, y solo sus botones de aceptacion (nunca otros). Devuelve el
    comienzo del texto de cada notificacion aceptada, y lo imprime: queda a la
    vista que se acuso recibo."""
    aceptadas = []
    for _ in range(max_rondas):
        page.wait_for_timeout(900)
        dialogos = page.locator(_DIALOGOS)
        if dialogos.count() == 0:
            break
        dialogo = dialogos.first
        texto = " ".join(dialogo.inner_text().split())
        if not re.search(r"notific|comunicad|aviso|novedad", texto, re.I):
            break  # no es una notificacion: no se toca
        boton = None
        for rol in ("button", "link"):
            for cand in dialogo.get_by_role(rol).all():
                if cand.is_visible() and _BOTON_NOTIFICACION.match(cand.inner_text() or cand.get_attribute("value") or ""):
                    boton = cand
                    break
            if boton:
                break
        if boton is None:
            for cand in dialogo.locator("input[type=button], input[type=submit]").all():
                if cand.is_visible() and _BOTON_NOTIFICACION.match(cand.get_attribute("value") or ""):
                    boton = cand
                    break
        if boton is None:
            print(f"  (notificacion sin boton de aceptacion reconocido: {texto[:100]!r})")
            break
        print(f"  (notificacion aceptada: {texto[:120]!r})")
        aceptadas.append(texto[:200])
        boton.click(force=True)
        page.wait_for_load_state("networkidle")
    return aceptadas


def obtener_credencial(portal: str):
    """Usuario + password ya descifrada para `portal` ('comprar_ar' o
    'bac'), leidos de la tabla credenciales_portal. Lanza RuntimeError si
    no hay nada guardado en /configuracion."""
    conn = db.get_connection()
    row = db.obtener_credencial(conn, portal)
    conn.close()
    if not row or not row["password_cifrada"]:
        raise RuntimeError(f"No hay credencial guardada para '{portal}' -- cargala en /configuracion.")
    usuario = row["usuario"]
    password = secrets_store.decrypt(row["password_cifrada"])
    if not password:
        raise RuntimeError(f"No se pudo descifrar la credencial de '{portal}' (¿cambio SECRETS_ENCRYPTION_KEY?).")
    return usuario, password


def login_comprar_ar(page, usuario: str, password: str):
    page.goto("https://comprar.gob.ar/Login.aspx", wait_until="domcontentloaded")
    page.fill("#txtUsername_txtTextBox", usuario)
    page.click("#lnkConfirmar")
    page.wait_for_load_state("networkidle")

    page.wait_for_selector("input[type=password]", timeout=15000)
    page.fill("input[type=password]", password)
    page.keyboard.press("Enter")
    page.wait_for_load_state("networkidle")
    _notificaciones_sin_romper(page)


def _notificaciones_sin_romper(page):
    try:
        aceptar_notificaciones(page)
    except Exception as e:  # nunca debe impedir el login
        print(f"  (no se pudieron procesar las notificaciones: {str(e)[:100]})")


def login_bac(page, usuario: str, password: str):
    page.goto("https://buenosairescompras.gob.ar/Default.aspx", wait_until="domcontentloaded")
    page.click("#ctl00_CtrlMenuPortal_lnkIngresar")
    page.wait_for_load_state("networkidle")

    page.wait_for_selector("input[type=text], input[type=email]", timeout=15000)
    campos_texto = page.locator("input[type=text]:visible, input[type=email]:visible")
    campos_texto.first.fill(usuario)
    page.fill("input[type=password]", password)
    page.keyboard.press("Enter")
    page.wait_for_load_state("networkidle")
    _notificaciones_sin_romper(page)
