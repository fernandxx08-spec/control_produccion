from django import forms
from django.contrib import admin
from django.db import transaction
from django.db.models import F, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils.html import format_html

from .consultas import (
    LOTE_DESDE_REFRESCADO, ORDEN_DESDE_ASIGNACION, ORDEN_DESDE_REFRESCADO, ordenes_con_avance,
)
from .forms import (
    AsignacionArmadoForm,
    EntregaAguaLatexForm,
    EntregaEnrolladoForm,
    IngresoBodegaProduccionForm,
    RecepcionAguaLatexForm,
    RecepcionArmadoForm,
    RecepcionRefrescadoForm,
    RegistroCorteImpresionForm,
    RegistroEnmasilladoForm,
    RegistroRefrescadoForm,
    RegistroRematadaForm,
    RegistroRepujadoForm,
    RegistroVulcanizadaForm,
    rematada_con_saldo,
)
from .servicios import guardar_ingreso_bodega
from .models import (
    AsignacionArmado,
    EntregaAguaLatex,
    EntregaEnrollado,
    IngresoBodegaProduccion,
    OrdenProduccion,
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
    Trabajador,
)


class OrdenProduccionAdminForm(forms.ModelForm):
    class Meta:
        model = OrdenProduccion
        exclude = ("foto_orden",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.balon_id:
            self.fields["balon"].required = True

    def clean(self):
        datos = super().clean()
        if not datos.get("balon") and not datos.get("referencia_escrita"):
            self.add_error("referencia_escrita", "Escribe la referencia o elige un balón del catálogo.")
        return datos


@admin.register(OrdenProduccion)
class OrdenProduccionAdmin(admin.ModelAdmin):
    form = OrdenProduccionAdminForm
    list_display = (
        "numero", "pedido", "referencia", "balon", "cantidad_programada",
        "avance_enrollado", "avance_rematada", "avance_agua_latex", "avance_enmasillado",
        "avance_refrescado",
        "avance_impresion", "avance_repujado", "avance_armado",
        "avance_vulcanizada", "avance_bodega", "fecha",
    )
    search_fields = ("numero", "pedido", "referencia_escrita", "balon__referencia")
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return ordenes_con_avance(super().get_queryset(request))

    @admin.display(description="Referencia")
    def referencia(self, orden):
        return orden.referencia_visible

    @admin.display(description="Enrollado", ordering="total_enrollado")
    def avance_enrollado(self, orden):
        pendientes = max(0, orden.cantidad_programada - orden.total_enrollado)
        return format_html("{} enrolladas<br>{} por enrollar", orden.total_enrollado, pendientes)

    @admin.display(description="Rematada", ordering="total_rematado")
    def avance_rematada(self, orden):
        por_recibir = (
            orden.total_enrollado - orden.total_recibido_rematada
            - orden.total_recibido_latex_historico
        )
        por_rematar = orden.total_recibido_rematada - orden.total_rematado
        return format_html(
            "{} recibidas · {} por recibir<br>{} enviadas · {} por rematar",
            orden.total_recibido_rematada, por_recibir, orden.total_rematado, por_rematar,
        )

    @admin.display(description="Agua látex", ordering="total_recibido_latex")
    def avance_agua_latex(self, orden):
        recibidas_de_rematada = orden.total_recibido_latex - orden.total_recibido_latex_historico
        por_confirmar = orden.total_rematado - recibidas_de_rematada
        por_enviar = orden.total_recibido_latex - orden.total_enviado_enmasillado
        return format_html(
            "{} recibidos · {} por confirmar<br>{} a Enmasillado · {} por enviar",
            orden.total_recibido_latex, por_confirmar,
            orden.total_enviado_enmasillado, por_enviar,
        )

    @admin.display(description="Enmasillado", ordering="total_enmasillado")
    def avance_enmasillado(self, orden):
        pendientes = orden.total_enviado_enmasillado - orden.total_enmasillado
        return format_html(
            "{} enmasillados<br>{} pendientes", orden.total_enmasillado, pendientes,
        )

    @admin.display(description="Refrescado", ordering="total_refrescado")
    def avance_refrescado(self, orden):
        por_recibir = orden.total_enmasillado - orden.total_recibido_refrescado
        por_terminar = orden.total_recibido_refrescado - orden.total_refrescado
        return format_html(
            "{} recibidas · {} por recibir<br>{} terminadas · {} por terminar",
            orden.total_recibido_refrescado, por_recibir,
            orden.total_refrescado, por_terminar,
        )

    @admin.display(description="Impresión y corte", ordering="total_obtenido_corte")
    def avance_impresion(self, orden):
        return format_html(
            "{} previstos para corte<br>{} obtenidos",
            orden.total_previsto_corte, orden.total_obtenido_corte,
        )

    @admin.display(description="Repujado", ordering="total_repujado")
    def avance_repujado(self, orden):
        pendientes = orden.total_obtenido_corte - orden.total_repujado
        return format_html("{} repujados<br>{} pendientes", orden.total_repujado, pendientes)

    @admin.display(description="Armado", ordering="total_recibido_armado")
    def avance_armado(self, orden):
        por_asignar = max(0, orden.cantidad_programada - orden.total_encargado)
        por_recibir = orden.total_encargado - orden.total_recibido_armado
        return format_html(
            "{} encargados · {} por asignar<br>{} recibidos · {} pendientes del armador",
            orden.total_encargado, por_asignar, orden.total_recibido_armado, por_recibir,
        )

    @admin.display(description="Vulcanizada", ordering="total_vulcanizado")
    def avance_vulcanizada(self, orden):
        pendientes = orden.total_recibido_armado - orden.total_vulcanizado
        return format_html(
            "{} vulcanizados<br>{} pendientes", orden.total_vulcanizado, pendientes,
        )

    @admin.display(description="Bodega", ordering="total_ingresado_bodega")
    def avance_bodega(self, orden):
        pendientes = orden.total_vulcanizado - orden.total_ingresado_bodega
        return format_html(
            "{} ingresados<br>{} por ingresar", orden.total_ingresado_bodega, pendientes,
        )


@admin.register(EntregaEnrollado)
class EntregaEnrolladoAdmin(admin.ModelAdmin):
    form = EntregaEnrolladoForm
    list_display = (
        "lote", "orden", "fecha", "tipo_proceso", "enrollado_por",
        "tamano_planilla", "tamano_bomba", "medida", "neumatico_planilla",
        "tipo_neumatico", "cantidad", "firma_responsable",
    )
    search_fields = ("orden__numero", "enrollado_por", "=id")
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("orden")

    @admin.display(description="Lote", ordering="pk")
    def lote(self, entrega):
        return entrega.codigo_lote

    def get_fields(self, request, obj=None):
        campos = (
            "fecha", "tipo_proceso", "enrollado_por", "tamano_planilla", "medida",
            "neumatico_planilla", "cantidad", "firma_responsable",
            "tamano_bomba", "tipo_neumatico",
        )
        if obj and obj.orden_id:
            return ("orden", *campos)
        return campos


@admin.register(RegistroRematada)
class RegistroRematadaAdmin(admin.ModelAdmin):
    form = RegistroRematadaForm
    list_display = ("entrega", "fecha", "cantidad_recibida", "enrollado_por", "cantidad_total")
    autocomplete_fields = ("entrega",)
    list_filter = ("fecha",)
    search_fields = ("entrega__orden__numero", "entrega__enrollado_por")
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("entrega__orden")

    @admin.display(description="Enrollado por", ordering="entrega__enrollado_por")
    def enrollado_por(self, rematada):
        return rematada.entrega.enrollado_por

    def changelist_view(self, request, extra_context=None):
        respuesta = super().changelist_view(request, extra_context)
        contexto = getattr(respuesta, "context_data", None)
        if contexto and "cl" in contexto:
            contexto["total_enviado"] = contexto["cl"].queryset.aggregate(
                total=Sum("cantidad_total", default=0),
            )["total"]
        return respuesta

    def response_action(self, request, queryset):
        with transaction.atomic():
            return super().response_action(request, queryset)

    def get_deleted_objects(self, objs, request):
        registros = list(objs)
        entregas = EntregaEnrollado.objects.filter(
            pk__in={registro.entrega_id for registro in registros},
        ).order_by("pk")
        if request.method == "POST":
            entregas = entregas.select_for_update()
        entregas = list(entregas)
        seleccionados = {registro.pk for registro in registros}
        resultado = super().get_deleted_objects(registros, request)
        protegidos = resultado[3]
        for entrega in entregas:
            restantes = entrega.registros_rematada.exclude(pk__in=seleccionados).values_list(
                "fecha", "cantidad_recibida", "cantidad_total",
            )
            if not rematada_con_saldo(restantes):
                protegidos.append(
                    f"La entrega {entrega} tiene envíos de Rematada que dependen de esa recepción."
                )
        return resultado


@admin.register(RecepcionAguaLatex)
class RecepcionAguaLatexAdmin(admin.ModelAdmin):
    form = RecepcionAguaLatexForm
    list_display = (
        "origen", "fecha", "calidad", "cantidad", "enviado", "pendiente",
    )
    autocomplete_fields = ("rematada",)
    list_select_related = ("entrega__orden", "rematada__entrega__orden")
    search_fields = ("entrega__orden__numero", "calidad")
    ordering = ("-fecha", "-pk")

    def get_fields(self, request, obj=None):
        if obj and obj.rematada_id is None:
            return ("entrega", "fecha", "calidad", "cantidad")
        return ("rematada", "fecha", "calidad", "cantidad")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.rematada_id is None:
            return ("entrega",)
        return super().get_readonly_fields(request, obj)

    @admin.display(description="Origen", ordering="entrega__orden__numero")
    def origen(self, recepcion):
        return recepcion.rematada or recepcion.entrega

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            total_enviado=Sum("entregas_enmasillado__cantidad", default=0),
        )

    @admin.display(description="Enviado a Enmasillado")
    def enviado(self, recepcion):
        return recepcion.total_enviado

    @admin.display(description="Pendiente en Agua látex")
    def pendiente(self, recepcion):
        return recepcion.cantidad - recepcion.total_enviado


@admin.register(EntregaAguaLatex)
class EntregaAguaLatexAdmin(admin.ModelAdmin):
    form = EntregaAguaLatexForm
    list_display = (
        "recepcion", "fecha", "cantidad", "enmasilladas", "pendientes",
    )
    search_fields = ("recepcion__entrega__orden__numero",)
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            total_enmasillado=Sum("registros_enmasillado__cantidad", default=0),
        )

    @admin.display(description="Enmasilladas")
    def enmasilladas(self, entrega):
        return entrega.total_enmasillado

    @admin.display(description="Pendientes de Enmasillado")
    def pendientes(self, entrega):
        return entrega.cantidad - entrega.total_enmasillado


@admin.register(RegistroEnmasillado)
class RegistroEnmasilladoAdmin(admin.ModelAdmin):
    form = RegistroEnmasilladoForm
    list_display = (
        "entrega", "fecha", "tamano", "masilla", "capas", "cantidad",
        "recibidas_refrescado", "por_recibir_refrescado",
    )
    list_select_related = ("entrega__recepcion__entrega__orden",)
    search_fields = ("entrega__recepcion__entrega__orden__numero",)
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            total_recibido_refrescado=Sum("recepciones_refrescado__cantidad", default=0),
        )

    @admin.display(description="Recibidas en Refrescado", ordering="total_recibido_refrescado")
    def recibidas_refrescado(self, registro):
        return registro.total_recibido_refrescado

    @admin.display(description="Por recibir en Refrescado")
    def por_recibir_refrescado(self, registro):
        return registro.cantidad - registro.total_recibido_refrescado


@admin.register(RecepcionRefrescado)
class RecepcionRefrescadoAdmin(admin.ModelAdmin):
    form = RecepcionRefrescadoForm
    list_display = (
        "origen", "fecha", "tamano_bomba", "tipo_neumatico", "cantidad",
        "terminadas", "pendientes",
    )
    autocomplete_fields = ("enmasillado",)
    search_fields = ("enmasillado__entrega__recepcion__entrega__orden__numero", "tipo_neumatico")
    ordering = ("-fecha", "-pk")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.reserva_id:
            return ("reserva", "fecha", "tamano_bomba", "tipo_neumatico", "cantidad")
        return ()

    def get_fields(self, request, obj=None):
        if obj and obj.reserva_id:
            return self.get_readonly_fields(request, obj)
        return self.form.Meta.fields

    @admin.display(description="Origen")
    def origen(self, recepcion):
        return recepcion.reserva or recepcion.enmasillado

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "enmasillado__entrega__recepcion__entrega__orden", "reserva",
        ).annotate(
            total_terminado=Sum("registros_refrescado__cantidad", default=0),
        )

    @admin.display(description="Terminadas", ordering="total_terminado")
    def terminadas(self, recepcion):
        return recepcion.total_terminado

    @admin.display(description="Por terminar")
    def pendientes(self, recepcion):
        return recepcion.cantidad - recepcion.total_terminado


@admin.register(RegistroRefrescado)
class RegistroRefrescadoAdmin(admin.ModelAdmin):
    form = RegistroRefrescadoForm
    list_display = (
        "recepcion", "fecha", "tamano_bomba", "tipo_neumatico", "encargado_por", "cantidad",
        "disponibles_armado",
    )
    autocomplete_fields = ("recepcion",)
    date_hierarchy = "fecha"
    list_filter = (f"{LOTE_DESDE_REFRESCADO}__tamano_bomba", f"{LOTE_DESDE_REFRESCADO}__tipo_neumatico")
    search_fields = (f"{ORDEN_DESDE_REFRESCADO}__numero", "encargado_por", f"={LOTE_DESDE_REFRESCADO}__id")
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(ORDEN_DESDE_REFRESCADO).annotate(
            total_asignado=Sum("asignaciones_armado__cantidad_asignada", default=0),
        )

    @admin.display(description="Bombas por asignar a armado")
    def disponibles_armado(self, registro):
        return registro.cantidad - registro.total_asignado

    @admin.display(description="Tamaño de la bomba", ordering="recepcion__tamano_bomba")
    def tamano_bomba(self, registro):
        return registro.recepcion.tamano_bomba

    @admin.display(description="Tipo de neumático", ordering="recepcion__tipo_neumatico")
    def tipo_neumatico(self, registro):
        return registro.recepcion.tipo_neumatico

    def changelist_view(self, request, extra_context=None):
        respuesta = super().changelist_view(request, extra_context)
        contexto = getattr(respuesta, "context_data", None)
        if contexto and "cl" in contexto:
            consulta = contexto["cl"].queryset
            contexto.update(consulta.aggregate(
                total_terminado=Sum("cantidad", default=0),
                total_disponible=Sum(F("cantidad") - F("total_asignado"), default=0),
            ))
        return respuesta


class RegistroCorteImpresionInline(admin.StackedInline):
    model = RegistroCorteImpresion
    form = RegistroCorteImpresionForm
    extra = 1
    max_num = 1


@admin.register(RegistroImpresion)
class RegistroImpresionAdmin(admin.ModelAdmin):
    inlines = (RegistroCorteImpresionInline,)
    list_display = (
        "orden",
        "fecha",
        "diseno",
        "rollo",
        "cantidad_impresiones",
        "balones_previstos",
        "obtenidos",
        "diferencia",
        "repujados",
        "pendientes_repujado",
        "responsable",
    )
    search_fields = ("orden__numero", "diseno", "rollo", "responsable")
    ordering = ("-fecha", "-pk")

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("corte", "orden__balon")
            .annotate(
                total_repujado=Sum("corte__registros_repujado__cantidad", default=0),
            )
        )

    @admin.display(description="Balones obtenidos", empty_value="Pendiente")
    def obtenidos(self, impresion):
        corte = getattr(impresion, "corte", None)
        if corte is not None:
            return corte.balones_obtenidos
        return None

    @admin.display(description="Diferencia", empty_value="Pendiente")
    def diferencia(self, impresion):
        corte = getattr(impresion, "corte", None)
        if corte is not None:
            return corte.balones_obtenidos - impresion.balones_previstos
        return None

    @admin.display(description="Repujados", empty_value="Pendiente de corte")
    def repujados(self, impresion):
        if getattr(impresion, "corte", None) is not None:
            return impresion.total_repujado
        return None

    @admin.display(description="Pendientes de Repujado", empty_value="Pendiente de corte")
    def pendientes_repujado(self, impresion):
        corte = getattr(impresion, "corte", None)
        if corte is not None:
            return corte.balones_obtenidos - impresion.total_repujado
        return None


@admin.register(RegistroCorteImpresion)
class RegistroCorteImpresionAdmin(admin.ModelAdmin):
    form = RegistroCorteImpresionForm
    fields = ("impresion", "fecha", "balones_obtenidos")
    list_display = ("impresion", "fecha", "balones_obtenidos")
    autocomplete_fields = ("impresion",)
    search_fields = ("impresion__orden__numero", "impresion__diseno", "impresion__rollo")
    list_select_related = ("impresion__orden",)
    ordering = ("-fecha", "-pk")

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ("impresion",)
        return ()


@admin.register(RegistroRepujado)
class RegistroRepujadoAdmin(admin.ModelAdmin):
    form = RegistroRepujadoForm
    list_display = (
        "referencia_balon", "corte", "fecha", "modelo", "tamano_balon", "tipo_material", "responsable",
        "cantidad_rebajada_clicset", "cantidad_rebajada_reborde", "cantidad",
    )
    search_fields = (
        "referencia_balon", "tamano_balon", "tipo_material", "modelo", "responsable",
        "corte__impresion__orden__numero", "corte__impresion__diseno",
    )
    ordering = ("-fecha", "-pk")
    
@admin.register(Trabajador)
class TrabajadorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo")
    list_filter = ("tipo",)
    search_fields = ("nombre",)
    ordering = ("nombre",)
    
    
@admin.register(AsignacionArmado)
class AsignacionArmadoAdmin(admin.ModelAdmin):
    form = AsignacionArmadoForm
    list_display = (
        "origen", "referencia_armada", "orden_pedido", "trabajador", "fecha", "calidad",
        "cantidad_asignada", "recibidos", "pendientes",
    )
    autocomplete_fields = ("refrescado", "balon_destino", "orden_pedido")
    list_filter = ("trabajador__tipo",)
    search_fields = (
        "trabajador__nombre",
        "balon_destino__referencia",
        *(f"{ruta}__numero" for ruta in ORDEN_DESDE_ASIGNACION),
    )
    ordering = ("-fecha", "-pk")

    def get_autocomplete_fields(self, request):
        campos = super().get_autocomplete_fields(request)
        if request.user.has_perm("produccion.view_ordenproduccion"):
            return campos
        return tuple(campo for campo in campos if campo != "orden_pedido")

    def get_fields(self, request, obj=None):
        datos_armado = ("trabajador", "fecha", "calidad", "tipo_material")
        if obj and obj.repujado_id:
            return ("repujado", *datos_armado, "material_entregado", "cantidad_asignada")
        if obj and not obj.balon_destino_id:
            return ("refrescado", *datos_armado, "cantidad_asignada")
        return (
            "refrescado", "balon_destino", "orden_pedido", *datos_armado,
            "material_entregado", "cantidad_asignada",
        )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "trabajador", "balon_destino", *ORDEN_DESDE_ASIGNACION,
        ).annotate(
            total_recibido=Sum("recepciones_armado__cantidad", default=0),
        )

    @admin.display(description="Origen de la asignación")
    def origen(self, asignacion):
        return asignacion.refrescado or asignacion.repujado

    @admin.display(description="Balón a armar")
    def referencia_armada(self, asignacion):
        return asignacion.balon

    @admin.display(description="Balones aprobados")
    def recibidos(self, asignacion):
        return asignacion.total_recibido

    @admin.display(description="Pendientes de entrega")
    def pendientes(self, asignacion):
        return asignacion.cantidad_asignada - asignacion.total_recibido


def _resumen_armado(campo, valor):
    return format_html('<span data-resumen-armado="{}">{}</span>', campo, valor)


@admin.register(RecepcionArmado)
class RecepcionArmadoAdmin(admin.ModelAdmin):
    form = RecepcionArmadoForm
    fields = (
        "asignacion", "nombre_armadora", "referencia_devuelta",
        "aprobados_acumulados", "saldo_devolucion", "fecha", "cantidad", "cantidad_devuelta",
    )
    readonly_fields = ("nombre_armadora", "referencia_devuelta", "aprobados_acumulados", "saldo_devolucion")
    list_display = (
        "nombre_armadora", "referencia_devuelta", "aprobados_acumulados", "pendientes",
        "cantidad", "cantidad_devuelta", "fecha",
        "vulcanizados", "pendientes_vulcanizada",
    )
    search_fields = (
        "asignacion__trabajador__nombre",
        "asignacion__balon_destino__referencia",
        *(f"asignacion__{ruta}__numero" for ruta in ORDEN_DESDE_ASIGNACION),
        *(f"asignacion__{ruta}__balon__referencia" for ruta in ORDEN_DESDE_ASIGNACION),
    )
    ordering = ("-fecha", "-pk")

    class Media:
        js = ("produccion/recepcion_armado.js",)

    def get_queryset(self, request):
        totales = (
            RegistroVulcanizada.objects.filter(recepcion_id=OuterRef("pk"))
            .order_by()
            .values("recepcion_id")
            .annotate(total=Sum("cantidad"))
            .values("total")
        )
        return super().get_queryset(request).select_related(
            "asignacion__trabajador", "asignacion__balon_destino",
            *(f"asignacion__{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
        ).annotate(
            total_recibido=Sum("asignacion__recepciones_armado__cantidad", default=0),
            total_vulcanizado=Coalesce(Subquery(totales), 0),
        )

    @admin.display(description="Pendientes del armador")
    def pendientes(self, recepcion):
        return recepcion.asignacion.cantidad_asignada - recepcion.total_recibido

    @admin.display(description="Nombre de la armadora", ordering="asignacion__trabajador__nombre")
    def nombre_armadora(self, recepcion):
        valor = recepcion.asignacion.trabajador.nombre if recepcion and recepcion.pk else "—"
        return _resumen_armado("nombre", valor)

    @admin.display(description="Referencia")
    def referencia_devuelta(self, recepcion):
        valor = recepcion.asignacion.balon if recepcion and recepcion.pk else "—"
        return _resumen_armado("referencia", valor)

    @admin.display(description="Aprobados acumulados", ordering="total_recibido")
    def aprobados_acumulados(self, recepcion):
        valor = recepcion.total_recibido if recepcion and recepcion.pk else "—"
        return _resumen_armado("aprobados", valor)

    @admin.display(description="Pendientes de devolución")
    def saldo_devolucion(self, recepcion):
        valor = self.pendientes(recepcion) if recepcion and recepcion.pk else "—"
        return _resumen_armado("pendientes", valor)

    @admin.display(description="Vulcanizados")
    def vulcanizados(self, recepcion):
        return recepcion.total_vulcanizado

    @admin.display(description="Pendientes de Vulcanizada")
    def pendientes_vulcanizada(self, recepcion):
        return recepcion.cantidad - recepcion.total_vulcanizado


@admin.register(RegistroVulcanizada)
class RegistroVulcanizadaAdmin(admin.ModelAdmin):
    form = RegistroVulcanizadaForm
    fields = ("recepcion", "fecha", "referencia", "talla", "calidad", "disponibles", "cantidad", "responsable")
    readonly_fields = ("referencia", "talla", "disponibles")
    list_display = (
        "recepcion", "fecha", "calidad", "cantidad", "responsable",
        "ingresados_bodega", "pendientes_bodega",
    )
    search_fields = (
        *(f"recepcion__asignacion__{ruta}__numero" for ruta in ORDEN_DESDE_ASIGNACION),
        "recepcion__asignacion__balon_destino__referencia",
        "responsable__nombre",
    )
    ordering = ("-fecha", "-pk")

    class Media:
        js = ("produccion/recepcion_armado.js",)

    @admin.display(description="Referencia")
    def referencia(self, registro):
        valor = registro.recepcion.asignacion.balon.referencia if registro and registro.pk else "—"
        return _resumen_armado("referencia", valor)

    @admin.display(description="Tamaño")
    def talla(self, registro):
        valor = registro.recepcion.asignacion.balon.talla if registro and registro.pk else "—"
        return _resumen_armado("talla", valor)

    @admin.display(description="Disponibles para vulcanizar")
    def disponibles(self, registro):
        if not registro or not registro.pk:
            return _resumen_armado("disponibles", "—")
        recepcion = registro.recepcion
        otras_tandas = recepcion.registros_vulcanizada.exclude(pk=registro.pk).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        return _resumen_armado("disponibles", recepcion.cantidad - otras_tandas)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            total_ingresado=Sum("ingresos_bodega__entrada__cantidad", default=0),
        )

    @admin.display(description="Ingresados a bodega")
    def ingresados_bodega(self, registro):
        return registro.total_ingresado

    @admin.display(description="Pendientes de ingreso")
    def pendientes_bodega(self, registro):
        return registro.cantidad - registro.total_ingresado


@admin.register(IngresoBodegaProduccion)
class IngresoBodegaProduccionAdmin(admin.ModelAdmin):
    form = IngresoBodegaProduccionForm
    list_display = ("vulcanizada", "entrada", "fecha")
    readonly_fields = ("entrada",)

    def get_fields(self, request, obj=None):
        if obj is not None:
            return ("vulcanizada", "entrada")
        return ("vulcanizada", "cantidad", "token_operacion")

    def has_add_permission(self, request):
        return super().has_add_permission(request) and request.user.has_perm(
            "inventario.add_entradabalon",
        )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Fecha de ingreso", ordering="entrada__fecha")
    def fecha(self, ingreso):
        return ingreso.entrada.fecha

    def save_model(self, request, obj, form, change):
        guardar_ingreso_bodega(
            obj, form.cleaned_data["cantidad"], form.cleaned_data["token_operacion"],
        )
