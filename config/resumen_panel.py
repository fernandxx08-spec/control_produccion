from datetime import timedelta

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.utils.timezone import localdate

from produccion.consultas import ordenes_con_avance
from produccion.models import IngresoBodegaProduccion, OrdenProduccion


def resumen_produccion():
    hoy = localdate()
    desde = hoy - timedelta(days=6)
    entradas_por_dia = dict(
        IngresoBodegaProduccion.objects.filter(entrada__fecha__date__range=(desde, hoy))
        .annotate(dia=TruncDate("entrada__fecha"))
        .order_by()
        .values("dia")
        .annotate(total=Sum("entrada__cantidad"))
        .values_list("dia", "total")
    )

    maximo = max(entradas_por_dia.values(), default=1)
    dias = []
    for indice in range(7):
        fecha = desde + timedelta(days=indice)
        cantidad = entradas_por_dia.get(fecha, 0)
        dias.append({
            "fecha": fecha,
            "cantidad": cantidad,
            "porcentaje": round(100 * cantidad / maximo),
        })

    ordenes = ordenes_con_avance(OrdenProduccion.objects.all()).aggregate(
        total=Count("pk"),
        sin_ingreso=Count("pk", filter=Q(total_ingresado_bodega=0)),
        completas=Count("pk", filter=Q(total_ingresado_bodega__gte=F("cantidad_programada"))),
    )

    total = ordenes["total"]
    parciales = total - ordenes["sin_ingreso"] - ordenes["completas"]
    estados = [
        {
            "clase": clase,
            "nombre": nombre,
            "cantidad": cantidad,
            "porcentaje": round(100 * cantidad / max(total, 1)),
        }
        for clase, nombre, cantidad in (
            ("sin-ingreso", "Sin ingreso a Bodega", ordenes["sin_ingreso"]),
            ("parcial", "Ingreso parcial", parciales),
            ("completa", "Completas", ordenes["completas"]),
        )
    ]

    return {
        "dias": dias,
        "total_entradas": sum(entradas_por_dia.values()),
        "estados": estados,
        "total_ordenes": total,
    }