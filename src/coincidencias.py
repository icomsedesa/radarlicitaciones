"""Busqueda de palabras clave dentro del texto de un proceso.

Se guarda SOLO donde aparecio cada palabra (un fragmento corto), nunca el
texto completo: en Turso cada fila escrita cuenta contra la cuota mensual.
"""
import hashlib
import unicodedata


def _base(c: str) -> str:
    """Letra sin tilde y en minuscula, siempre de 1 caracter (para que las
    posiciones del texto normalizado coincidan con las del original). La ñ
    se conserva: 'pañal' y 'panal' no son lo mismo."""
    if c in "ñÑ":
        return "ñ"
    return unicodedata.normalize("NFD", c)[0].lower()[:1]


def normalizar(texto: str) -> str:
    return "".join(_base(c) for c in texto)


def buscar(texto: str, palabras, ancho: int = 70):
    """[(palabra, fragmento)] de cada palabra clave que aparece en `texto`
    (sin distinguir mayusculas ni tildes). El fragmento es el contexto de la
    primera aparicion."""
    if not texto:
        return []
    normal = normalizar(texto)
    resultado = []
    for palabra in palabras:
        buscada = normalizar(palabra.strip())
        if not buscada:
            continue
        i = normal.find(buscada)
        if i < 0:
            continue
        fragmento = " ".join(texto[max(0, i - ancho): i + len(buscada) + ancho].split())
        resultado.append((palabra, fragmento))
    return resultado


def hash_palabras(palabras) -> str:
    """Huella de la lista de palabras clave: si cambia, hay que volver a
    leer los procesos ya revisados para buscar las palabras nuevas."""
    base = "|".join(sorted(normalizar(p.strip()) for p in palabras if p.strip()))
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
