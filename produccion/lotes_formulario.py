from .bombas import MATERIALES


def datos_opcion_lote(lote, calidad=""):
    if not calidad and getattr(lote, "calidad", ""):
        calidad = lote.get_calidad_display()
    return {
        "data-lote-origen": lote.etiqueta_origen,
        "data-lote-tamano": getattr(lote, "tamano_planilla", "") or lote.tamano_bomba,
        "data-lote-medida": lote.medida,
        "data-lote-calidad": calidad,
        "data-lote-neumatico": getattr(lote, "neumatico_planilla", "") or dict(MATERIALES).get(
            lote.tipo_neumatico, lote.tipo_neumatico,
        ),
    }
