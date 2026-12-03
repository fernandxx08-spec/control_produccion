from .bombas import MATERIALES


def datos_opcion_lote(lote):
    return {
        "data-lote-origen": lote.etiqueta_origen,
        "data-lote-tamano": getattr(lote, "tamano_planilla", "") or lote.tamano_bomba,
        "data-lote-medida": lote.medida,
        "data-lote-neumatico": getattr(lote, "neumatico_planilla", "") or dict(MATERIALES).get(
            lote.tipo_neumatico, lote.tipo_neumatico,
        ),
    }
