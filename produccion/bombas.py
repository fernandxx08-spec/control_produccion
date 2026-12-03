import re
import unicodedata

MEDIDAS = tuple((numero, f"N.º {numero}") for numero in ("1", "2", "3", "4", "5", "7"))
MATERIALES = (("butilo", "Butilo"), ("latex", "Látex"))
CALIDADES = (
    ("profesional", "Profesional"),
    ("semiprofesional", "Semiprofesional"),
    ("Termosellada", "termosellada"),
    ("economica", "Economica"),
    
)

def texto_simple(texto):
    return "".join(
        letra for letra in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(letra)
    ).strip()

def medida_bomba(texto):
    coincidencia = re.fullmatch(
        r"(?:n[. ]*(?:ro|o|umero)?[.°# ]*|#\s*)?([123457])",
        texto_simple(texto)
    )
    return coincidencia[1] if coincidencia else None

def material_neumatico(texto):
    return {
        "butilo": "butilo",
        "profesional": "butilo",
        "semiprofesional": "butilo",
        "premium": "butilo",
        "termosellada": "butilo",
        "latex": "latex",
        "economica": "latex",
    }.get(texto_simple(texto))
    
def es_baloncesto(tipo):
    palabras= set(re.findall(r"[a-z]+", texto_simple(tipo)))
    return not palabras.isdisjoint({"baloncesto", "basketball", "basquetbol", "basquet"})    