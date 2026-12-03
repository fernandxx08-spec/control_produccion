from django.db import transaction

from inventario.models import EntradaBalon


@transaction.atomic
def guardar_ingreso_bodega(ingreso, cantidad, solicitud):
    ingreso.entrada = EntradaBalon.objects.create(
        balon=ingreso.vulcanizada.recepcion.asignacion.balon,
        cantidad=cantidad,
    )
    ingreso.solicitud = solicitud
    ingreso.save()
    return ingreso