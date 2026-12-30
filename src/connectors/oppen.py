"""Cliente de la API REST de Oppen (ERP de IcomSalud) para leer cotizaciones.

La API es la aplicacion "RADARLIC" de Generic API (solo lectura del registro
Quote). Docs: https://icomsalud.oppen.io/genericapi/RADARLIC/docs/

Credenciales (variables de entorno / secretos de GitHub -- nunca en el codigo):
    OPPEN_USUARIO   usuario de Oppen con acceso a la API
    OPPEN_CLAVE     su contraseña
    OPPEN_URL       opcional, por defecto https://icomsalud.oppen.io
    OPPEN_API       opcional, por defecto RADARLIC

Limite de la API: 60 pedidos por minuto. Una carga completa son ~6 pedidos.
"""
import os
import time

import requests

URL_POR_DEFECTO = "https://icomsalud.oppen.io"
API_POR_DEFECTO = "RADARLIC"
PAGINA = 200
CAMPOS = (
    "SerNr", "TransDate", "CustCode", "CustName", "RefStr", "Status",
    "Total", "Currency", "AcceptedDate",
)


class OppenError(RuntimeError):
    def __init__(self, mensaje, status=None):
        super().__init__(mensaje)
        self.status = status


def _motivo(r) -> str:
    """Texto de error que devuelve el servidor (campos error/code), sin el
    cuerpo completo: nunca incluye credenciales ni tokens."""
    try:
        d = r.json()
        partes = [str(d.get(k)) for k in ("error", "code") if d.get(k)]
        if not partes and d.get("errors"):
            partes = [str(d["errors"][0].get("message", ""))]
        return " - ".join(partes)[:200]
    except Exception:
        return ""


def _base():
    url = os.environ.get("OPPEN_URL", URL_POR_DEFECTO).rstrip("/")
    return f"{url}/genericapi/{os.environ.get('OPPEN_API', API_POR_DEFECTO)}"


def credenciales_configuradas() -> bool:
    return bool(os.environ.get("OPPEN_USUARIO") and os.environ.get("OPPEN_CLAVE"))


def autenticar(sesion) -> str:
    """Token Bearer (dura 1 hora)."""
    r = sesion.post(
        f"{_base()}/authenticate",
        json={"username": os.environ["OPPEN_USUARIO"], "password": os.environ["OPPEN_CLAVE"], "mode": "user"},
        timeout=60,
    )
    if r.status_code != 200 or not r.json().get("token"):
        # no se imprime el cuerpo completo: puede traer datos de la cuenta
        raise OppenError(f"no se pudo autenticar en Oppen (HTTP {r.status_code}) {_motivo(r)}".strip(), r.status_code)
    return r.json()["token"]


def _get(sesion, token, ruta, params):
    for intento in range(4):
        r = sesion.get(f"{_base()}{ruta}", params=params, headers={"Authorization": f"Bearer {token}"}, timeout=120)
        if r.status_code == 429:  # limite de 60 pedidos por minuto
            try:
                espera = int(r.json().get("retryAfterSeconds", 30))
            except Exception:
                espera = 30
            time.sleep(min(espera, 70) + 1)
            continue
        if r.status_code >= 500:
            time.sleep(3 * (intento + 1))
            continue
        if r.status_code != 200:
            raise OppenError(f"Oppen respondio HTTP {r.status_code} en {ruta}: {_motivo(r)}".strip(), r.status_code)
        return r.json()
    raise OppenError(f"Oppen no respondio correctamente en {ruta} tras varios intentos")


GRUPO_PUBLICOS = "PU"


def clientes_del_grupo(sesion, token, grupo: str = GRUPO_PUBLICOS):
    """Codigos de los clientes del grupo `grupo` (PU = publicos), o None si la
    API todavia no expone el registro Customer (en ese caso no se filtra)."""
    codigos, offset = set(), 0
    while True:
        try:
            datos = _get(sesion, token, "/Customer",
                         {"GroupCode": grupo, "__limit__": 500, "__offset__": offset})
        except OppenError as e:
            if e.status in (403, 404, 422):  # el registro Customer no esta habilitado en la API
                return None
            raise
        registros = datos.get("data") or []
        codigos |= {r.get("Code") for r in registros if r.get("Code")}
        if not datos.get("has_more") or not registros:
            return codigos
        offset += len(registros)


def diagnostico() -> None:
    """Autentica y consulta /my_user_code: sirve para ver si el token es
    aceptado y para que usuario de Oppen (no imprime el token)."""
    sesion = requests.Session()
    token = autenticar(sesion)
    print("  autenticacion: OK")
    r = sesion.get(f"{_base()}/my_user_code", headers={"Authorization": f"Bearer {token}"}, timeout=60)
    print(f"  /my_user_code -> HTTP {r.status_code} {_motivo(r) if r.status_code != 200 else r.text[:80]}")


def fetch_cotizaciones(desde: str = "2025-01-01") -> list[dict]:
    """Cotizaciones validas y NO borrador (Status >= 1) desde `desde`
    (YYYY-MM-DD), con los campos que usa el radar. Si la API expone el
    registro Customer, solo las de clientes del grupo PU (publicos)."""
    sesion = requests.Session()
    token = autenticar(sesion)
    publicos = clientes_del_grupo(sesion, token)
    if publicos is None:
        print("  (la API no expone Customer: no se filtra por grupo PU)")
    else:
        print(f"  {len(publicos)} clientes del grupo {GRUPO_PUBLICOS}")
    resultado = []
    offset = 0
    while True:
        datos = _get(sesion, token, "/Quote", {
            "Status__gte": 1,
            "Invalid": 0,
            "TransDate__gte": desde,
            "__sort__": "SerNr",
            "__limit__": PAGINA,
            "__offset__": offset,
        })
        registros = datos.get("data") or []
        resultado += [{k: r.get(k) for k in CAMPOS} for r in registros
                      if publicos is None or r.get("CustCode") in publicos]
        if not datos.get("has_more") or not registros:
            break
        offset += len(registros)
    return resultado
