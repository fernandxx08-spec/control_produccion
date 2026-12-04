from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .models import (
    Balon,
    EntradaBalon,
    EntradaMateriaPrima,
    MateriaPrima,
    ReservaBalon,
    SalidaBalon,
    SalidaMateriaPrima,
)


@transaction.atomic
def registrar_salida(materia_prima_id, cantidad):
    material = MateriaPrima.objects.select_for_update().get(pk=materia_prima_id)
    salida = SalidaMateriaPrima(materia_prima=material, cantidad=cantidad)
    salida.full_clean()
    recibido = EntradaMateriaPrima.objects.filter(materia_prima=material).aggregate(
        total=Sum("cantidad", default=0),
    )["total"]
    retirado = SalidaMateriaPrima.objects.filter(materia_prima=material).aggregate(
        total=Sum("cantidad", default=0),
    )["total"]
    disponible = recibido - retirado
    if salida.cantidad > disponible:
        raise ValidationError(
            {"cantidad": f"Solo hay {disponible} {material.unidad_medida} disponibles."},
        )
    salida.save()
    return salida


def _balones_disponibles(balon):
    ingresadas = EntradaBalon.objects.filter(balon=balon).aggregate(
        total=Sum("cantidad", default=0),
    )["total"]
    despachadas = SalidaBalon.objects.filter(balon=balon).aggregate(
        total=Sum("cantidad", default=0),
    )["total"]
    reservadas = ReservaBalon.objects.filter(
        balon=balon, estado=ReservaBalon.Estado.ACTIVA,
    ).aggregate(total=Sum("cantidad", default=0))["total"]
    return ingresadas - despachadas - reservadas


@transaction.atomic
def registrar_salida_balon(balon_id, cantidad, *, destino="", detalle_destino=""):
    balon = Balon.objects.select_for_update().get(pk=balon_id)
    salida = SalidaBalon(balon=balon, cantidad=cantidad, destino=destino, detalle_destino=detalle_destino)
    salida.full_clean()
    disponibles = _balones_disponibles(balon)
    if salida.cantidad > disponibles:
        raise ValidationError({"cantidad": f"Solo hay {disponibles} unidades disponibles."})
    salida.save()
    return salida


@transaction.atomic
def registrar_reserva_balon(balon_id, cantidad):
    balon = Balon.objects.select_for_update().get(pk=balon_id)
    reserva = ReservaBalon(balon=balon, cantidad=cantidad)
    reserva.full_clean()
    disponibles = _balones_disponibles(balon)
    if reserva.cantidad > disponibles:
        raise ValidationError({"cantidad": f"Solo hay {disponibles} unidades para reservar."})
    reserva.save()
    return reserva


def _bloquear_reserva_activa(reserva_id):
    balon_id = ReservaBalon.objects.values_list("balon_id", flat=True).get(pk=reserva_id)
    Balon.objects.select_for_update().get(pk=balon_id)
    reserva = ReservaBalon.objects.select_for_update().get(pk=reserva_id, balon_id=balon_id)
    if reserva.estado != ReservaBalon.Estado.ACTIVA:
        raise ValidationError("Esta reserva ya fue cancelada o despachada.")
    return reserva


@transaction.atomic
def cancelar_reserva_balon(reserva_id):
    reserva = _bloquear_reserva_activa(reserva_id)
    reserva.estado = ReservaBalon.Estado.CANCELADA
    reserva.save(update_fields=["estado"])
    return reserva


@transaction.atomic
def despachar_reserva_balon(reserva_id, *, destino="", detalle_destino=""):
    reserva = _bloquear_reserva_activa(reserva_id)
    salida = SalidaBalon(
        balon_id=reserva.balon_id, cantidad=reserva.cantidad,
        destino=destino, detalle_destino=detalle_destino,
    )
    salida.full_clean()
    salida.save()
    reserva.estado = ReservaBalon.Estado.DESPACHADA
    reserva.save(update_fields=["estado"])
    return salida
