from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Max, Q, Sum
from django.db.models.functions import Greatest
from django.shortcuts import redirect, render
from django.urls import path

from .consultas import ORDEN_DESDE_ASIGNACION
from .forms import IngresoBodegaProduccionForm
from .models import IngresoBodegaProduccion, RegistroVulcanizada
from .servicios import guardar_ingreso_bodega


PERMISOS_SEGUIMIENTO = (
    "produccion.view_registrovulcanizada",
    "produccion.view_ingresobodegaproduccion",
)
PERMISOS_INGRESO = (
    "produccion.add_ingresobodegaproduccion",
    "inventario.add_entradabalon",
)
ASIGNACION = "recepcion__asignacion"


def tandas_con_saldo():
    return RegistroVulcanizada.objects.select_related(
        f"{ASIGNACION}__balon_destino",
        *(f"{ASIGNACION}__{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
    ).annotate(
        ingresados=Sum("ingresos_bodega__entrada__cantidad", default=0),
        ultimo_ingreso=Max("ingresos_bodega__entrada__fecha"),
    ).annotate(
        pendientes=Greatest(F("cantidad") - F("ingresados"), 0),
    ).order_by("-fecha", "-pk")


class OpcionTanda(forms.ModelChoiceField):
    def label_from_instance(self, tanda):
        return (
            f"{tanda.recepcion.asignacion.balon} · {tanda.fecha:%d/%m/%Y} · "
            f"Tanda #{tanda.pk} · {tanda.pendientes} por ingresar"
        )


class NuevoIngresoBodegaForm(IngresoBodegaProduccionForm):
    class Meta(IngresoBodegaProduccionForm.Meta):
        field_classes = {"vulcanizada": OpcionTanda}
        labels = {"vulcanizada": "Tanda de Vulcanizado"}
        error_messages = {
            "vulcanizada": {"invalid_choice": "Escoge una tanda que todavía tenga balones por ingresar."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vulcanizada"].queryset = tandas_con_saldo().filter(pendientes__gt=0)
        self.fields["cantidad"].label = "Cantidad recibida en Bodega"


@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    tandas = tandas_con_saldo()

    if busqueda:
        referencias_anteriores = Q()
        for ruta in ORDEN_DESDE_ASIGNACION[1:]:
            referencias_anteriores |= Q(
                **{f"{ASIGNACION}__{ruta}__balon__referencia__icontains": busqueda}
            )
        tandas = tandas.filter(
            Q(recepcion__asignacion__balon_destino__referencia__icontains=busqueda)
            | (Q(recepcion__asignacion__balon_destino__isnull=True) & referencias_anteriores)
        )

    totales = tandas.aggregate(
        vulcanizados=Sum("cantidad", default=0),
        total_ingresados=Sum("ingresados", default=0),
        total_pendientes=Sum("pendientes", default=0),
    )

    return render(request, "panel/bodega.html", {
        "titulo": "Seguimiento de Bodega",
        "busqueda": busqueda,
        "totales": totales,
        "tandas": Paginator(tandas, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required(PERMISOS_INGRESO, raise_exception=True)
def nuevo(request):
    formulario = NuevoIngresoBodegaForm(
        request.POST if request.method == "POST" else None,
        initial={"vulcanizada": request.GET.get("tanda")},
    )

    if request.method == "POST":
        try:
            with transaction.atomic():
                if formulario.is_valid():
                    ingreso = guardar_ingreso_bodega(
                        formulario.save(commit=False),
                        formulario.cleaned_data["cantidad"],
                        formulario.cleaned_data["token_operacion"],
                    )
                    messages.success(request, f"Ingresaron {ingreso.entrada.cantidad} balones a Bodega.")
                    if request.user.has_perms(PERMISOS_SEGUIMIENTO):
                        return redirect("bodega:seguimiento")
                    return redirect("bodega:nuevo")
        except IntegrityError:
            token = formulario.cleaned_data.get("token_operacion")
            if not token or not IngresoBodegaProduccion.objects.filter(solicitud=token).exists():
                raise
            formulario.add_error(None, "Este ingreso ya quedó registrado.")

    return render(request, "panel/bodega.html", {
        "titulo": "Ingresar balones a Bodega",
        "formulario": formulario,
    })


app_name = "bodega"

urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]