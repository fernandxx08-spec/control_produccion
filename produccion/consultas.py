from django.db.models import BigIntegerField, Case, F, OuterRef, Subquery, Sum, When
from django.db.models.functions import Coalesce

from .models import (
    AsignacionArmado,
    EntregaAguaLatex,
    EntregaEnrollado,
    IngresoBodegaProduccion,
    RecepcionAguaLatex,
    RecepcionArmado,
    RecepcionRefrescado,
    RegistroCorteImpresion,
    RegistroEnmasillado,
    RegistroImpresion,
    RegistroRefrescado,
    RegistroRematada,
    RegistroRepujado,
    RegistroVulcanizada,
)


ORDEN_DESDE_REFRESCADO = "recepcion__enmasillado__entrega__recepcion__entrega__orden"
ORDEN_DESDE_REPUJADO = "corte__impresion__orden"
LOTE_DESDE_REFRESCADO = ORDEN_DESDE_REFRESCADO.removesuffix("__orden")
ORDEN_DESDE_ASIGNACION = (
    "orden_pedido",
    f"refrescado__{ORDEN_DESDE_REFRESCADO}",
    f"repujado__{ORDEN_DESDE_REPUJADO}",
)


def _total_por_orden(modelo, ruta_orden, campo="cantidad", **filtros):
    orden = F(ruta_orden) if isinstance(ruta_orden, str) else ruta_orden
    totales = (
        modelo.objects.filter(**filtros)
        .annotate(orden_movimiento=orden)
        .filter(orden_movimiento=OuterRef("pk"))
        .order_by()
        .values("orden_movimiento")
        .annotate(total=Sum(campo, output_field=BigIntegerField()))
        .values("total")
    )
    return Coalesce(Subquery(totales), 0, output_field=BigIntegerField())


def _orden_desde_armado(prefijo=""):
    rutas_anteriores = (f"{prefijo}{ruta}_id" for ruta in ORDEN_DESDE_ASIGNACION[1:])
    return Case(
        When(
            **{f"{prefijo}balon_destino__isnull": False},
            then=F(f"{prefijo}orden_pedido_id"),
        ),
        default=Coalesce(*rutas_anteriores),
    )


def ordenes_con_avance(ordenes):
    desde_enmasillado = "entrega__recepcion__entrega__orden_id"
    desde_repujado = f"{ORDEN_DESDE_REPUJADO}_id"

    return ordenes.select_related("balon").annotate(
        total_enrollado=_total_por_orden(EntregaEnrollado, "orden_id"),
        total_recibido_rematada=_total_por_orden(
            RegistroRematada, "entrega__orden_id", "cantidad_recibida",
        ),
        total_rematado=_total_por_orden(
            RegistroRematada, "entrega__orden_id", "cantidad_total",
        ),
        total_recibido_latex_historico=_total_por_orden(
            RecepcionAguaLatex, "entrega__orden_id", rematada__isnull=True,
        ),
        total_recibido_latex=_total_por_orden(
            RecepcionAguaLatex, "entrega__orden_id",
        ),
        total_enviado_enmasillado=_total_por_orden(
            EntregaAguaLatex, "recepcion__entrega__orden_id",
        ),
        total_enmasillado=_total_por_orden(
            RegistroEnmasillado, desde_enmasillado,
        ),
        total_recibido_refrescado=_total_por_orden(
            RecepcionRefrescado, f"enmasillado__{desde_enmasillado}",
        ),
        total_refrescado=_total_por_orden(
            RegistroRefrescado, f"{ORDEN_DESDE_REFRESCADO}_id",
        ),
        total_previsto_corte=_total_por_orden(
            RegistroImpresion, "orden_id", "balones_previstos",
        ),
        total_obtenido_corte=_total_por_orden(
            RegistroCorteImpresion, "impresion__orden_id", "balones_obtenidos",
        ),
        total_repujado=_total_por_orden(RegistroRepujado, desde_repujado),
        total_encargado=_total_por_orden(
            AsignacionArmado, _orden_desde_armado(), "cantidad_asignada",
        ),
        total_recibido_armado=_total_por_orden(
            RecepcionArmado, _orden_desde_armado("asignacion__"),
        ),
        total_vulcanizado=_total_por_orden(
            RegistroVulcanizada, _orden_desde_armado("recepcion__asignacion__"),
        ),
        total_ingresado_bodega=_total_por_orden(
            IngresoBodegaProduccion,
            _orden_desde_armado("vulcanizada__recepcion__asignacion__"),
            "entrada__cantidad",
        ),
    )
