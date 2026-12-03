from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Greatest
from django.shortcuts import redirect, render
from django.urls import path

from .consultas import ORDEN_DESDE_ASIGNACION
from .forms import RegistroVulcanizadaForm
from .models import RecepcionArmado, RegistroVulcanizada


PERMISOS_SEGUIMIENTO = (
    "produccion.view_recepcionarmado",
    "produccion.view_registrovulcanizada",
)
RELACIONES_RECEPCION = (
    "asignacion__trabajador",
    "asignacion__balon_destino",
    *(f"asignacion__{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
)


class OpcionRecepcionArmado(forms.ModelChoiceField):
    def label_from_instance(self, recepcion):
        pendientes = recepcion.cantidad - recepcion.total_vulcanizado
        return (
            f"{recepcion.asignacion.balon} · {recepcion.asignacion.trabajador.nombre} · "
            f"Recepción #{recepcion.pk} · {pendientes} por vulcanizar"
        )


class NuevoVulcanizadoForm(RegistroVulcanizadaForm):
    class Meta(RegistroVulcanizadaForm.Meta):
        field_classes = {"recepcion": OpcionRecepcionArmado}
        widgets = {
            **RegistroVulcanizadaForm.Meta.widgets,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
        error_messages = {
            "recepcion": {"invalid_choice": "Escoge una recepción que aún tenga balones por vulcanizar."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["recepcion"]
        campo.queryset = campo.queryset.select_related(*RELACIONES_RECEPCION).annotate(
            total_vulcanizado=Sum("registros_vulcanizada__cantidad", default=0),
        ).filter(cantidad__gt=F("total_vulcanizado")).order_by("-fecha", "-pk")
        
        
@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    recepciones = RecepcionArmado.objects.filter(cantidad__gt=0)

    if busqueda:
        referencias_anteriores = Q()
        for ruta in ORDEN_DESDE_ASIGNACION[1:]:
            referencias_anteriores |= Q(
                **{f"asignacion__{ruta}__balon__referencia__icontains": busqueda}
            )
        recepciones = recepciones.filter(
            Q(asignacion__trabajador__nombre__icontains=busqueda)
            | Q(asignacion__balon_destino__referencia__icontains=busqueda)
            | (Q(asignacion__balon_destino__isnull=True) & referencias_anteriores)
        )

    tandas = RegistroVulcanizada.objects.filter(
        recepcion_id__in=recepciones.values("pk"),
    ).select_related(
        "responsable", *(f"recepcion__{ruta}" for ruta in RELACIONES_RECEPCION),
    ).order_by("-fecha", "-pk")

    recepciones = recepciones.select_related(*RELACIONES_RECEPCION).annotate(
        vulcanizados=Sum("registros_vulcanizada__cantidad", default=0),
    ).annotate(
        pendientes=Greatest(F("cantidad") - F("vulcanizados"), 0),
    ).order_by("-fecha", "-pk")

    totales = recepciones.aggregate(
        aprobados=Sum("cantidad", default=0),
        total_vulcanizados=Sum("vulcanizados", default=0),
        total_pendientes=Sum("pendientes", default=0),
    )

    return render(request, "panel/vulcanizado.html", {
        "titulo": "Seguimiento de Vulcanizado",
        "busqueda": busqueda,
        "totales": totales,
        "recepciones": Paginator(recepciones, 20).get_page(request.GET.get("recepciones")),
        "tandas": Paginator(tandas, 20).get_page(request.GET.get("tandas")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registrovulcanizada", raise_exception=True)
def nuevo(request):
    formulario = NuevoVulcanizadoForm(
        request.POST if request.method == "POST" else None,
        initial={"recepcion": request.GET.get("recepcion")},
    )

    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                registro = formulario.save()
                messages.success(request, f"Guardaste {registro.cantidad} balones vulcanizados.")
                if request.user.has_perms(PERMISOS_SEGUIMIENTO):
                    return redirect("vulcanizado:seguimiento")
                return redirect("vulcanizado:nuevo")

    return render(request, "panel/vulcanizado.html", {
        "titulo": "Registrar Vulcanizado",
        "formulario": formulario,
    })


app_name = "vulcanizado"

urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]