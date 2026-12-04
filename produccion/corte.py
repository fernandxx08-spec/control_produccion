from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.shortcuts import redirect, render
from django.urls import path

from .forms import RegistroCorteImpresionForm
from .models import RegistroCorteImpresion, RegistroImpresion


PERMISOS_SEGUIMIENTO = (
    "produccion.view_registroimpresion",
    "produccion.view_registrocorteimpresion",
)


class OpcionImpresion(forms.ModelChoiceField):
    def label_from_instance(self, tirada):
        return (
            f"{tirada.orden.numero} · {tirada.diseno} · "
            f"Tamaño {tirada.tamano} · {tirada.tipo_material} · "
            f"{tirada.rollo or 'Sin rollo'} · #{tirada.pk} · "
            f"{tirada.balones_previstos} previstos"
        )


class NuevoCorteForm(RegistroCorteImpresionForm):
    class Meta(RegistroCorteImpresionForm.Meta):
        fields = ("impresion", "fecha", "balones_obtenidos")
        labels = {"impresion": "Tirada de Impresión"}
        field_classes = {"impresion": OpcionImpresion}
        widgets = {"fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}
        error_messages = {
            "impresion": {"invalid_choice": "Escoge una tirada que todavía esté pendiente de Corte."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["impresion"].queryset = RegistroImpresion.objects.filter(
            corte__isnull=True,
        ).select_related("orden").order_by("-fecha", "-pk")


@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    tiradas = RegistroImpresion.objects.select_related("orden", "corte")

    if busqueda:
        tiradas = tiradas.filter(
            Q(orden__numero__icontains=busqueda)
            | Q(diseno__icontains=busqueda)
            | Q(rollo__icontains=busqueda)
        )

    tiradas = tiradas.annotate(
        diferencia=F("corte__balones_obtenidos") - F("balones_previstos"),
    ).order_by("-fecha", "-pk")

    totales = tiradas.aggregate(
        pendientes=Count("pk", filter=Q(corte__isnull=True)),
        registrados=Count("corte"),
        obtenidos=Sum("corte__balones_obtenidos", default=0),
    )

    return render(request, "panel/corte.html", {
        "titulo": "Seguimiento de Corte",
        "busqueda": busqueda,
        "totales": totales,
        "tiradas": Paginator(tiradas, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registrocorteimpresion", raise_exception=True)
def nuevo(request):
    formulario = NuevoCorteForm(
        request.POST if request.method == "POST" else None,
        initial={"impresion": request.GET.get("tirada")},
    )

    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        corte, creado = RegistroCorteImpresion.objects.get_or_create(
            impresion=datos["impresion"],
            defaults={"fecha": datos["fecha"], "balones_obtenidos": datos["balones_obtenidos"]},
        )

        if creado:
            messages.success(request, f"Guardaste el corte con {corte.balones_obtenidos} balones obtenidos.")
            if request.user.has_perms(PERMISOS_SEGUIMIENTO):
                return redirect("corte:seguimiento")
            return redirect("corte:nuevo")

        formulario.add_error("impresion", "Esta tirada ya tiene un corte registrado.")

    return render(request, "panel/corte.html", {
        "titulo": "Registrar corte",
        "formulario": formulario,
    })


app_name = "corte"

urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]