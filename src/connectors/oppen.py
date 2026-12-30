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
    pass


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
        raise OppenError(f"no se pudo autenticar en Oppen (HTTP {r.status_code})")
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
            raise OppenError(f"Oppen respondio HTTP {r.status_code} en {ruta}")
        return r.json()
    raise OppenError(f"Oppen no respondio correctamente en {ruta} tras varios intentos")


def fetch_cotizaciones(desde: str = "2025-01-01") -> list[dict]:
    """Cotizaciones validas y NO borrador (Status >= 1) desde `desde`
    (YYYY-MM-DD), con los campos que usa el radar."""
    sesion = requests.Session()
    token = autenticar(sesion)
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
        resultado += [{k: r.get(k) for k in CAMPOS} for r in registros]
        if not datos.get("has_more") or not registros:
            break
        offset += len(registros)
    return resultado
