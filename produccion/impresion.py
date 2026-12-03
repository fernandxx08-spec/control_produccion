from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.shortcuts import redirect, render
from django.urls import path

from .models import RegistroImpresion


class NuevaImpresionForm(forms.ModelForm):
    class Meta:
        model = RegistroImpresion
        fields = (
            "orden", "fecha", "diseno", "tamano", "tipo_material", "rollo",
            "cantidad_impresiones", "balones_previstos", "responsable",
        )
        labels = {"orden": "Orden de producción"}
        help_texts = {
            "balones_previstos": "Multiplica la cantidad de impresiones por los balones que rinde este formato.",
        }
        widgets = {"fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}


@login_required(login_url="ingresar")
@permission_required("produccion.view_registroimpresion", raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    registros = RegistroImpresion.objects.select_related("orden", "corte")

    if busqueda:
        registros = registros.filter(
            Q(orden__numero__icontains=busqueda)
            | Q(diseno__icontains=busqueda)
            | Q(rollo__icontains=busqueda)
            | Q(responsable__icontains=busqueda)
        )

    registros = registros.annotate(
        diferencia=F("corte__balones_obtenidos") - F("balones_previstos"),
    ).order_by("-fecha", "-pk")

    totales = registros.aggregate(
        impresiones=Sum("cantidad_impresiones", default=0),
        previstos=Sum("balones_previstos", default=0),
        obtenidos=Sum("corte__balones_obtenidos", default=0),
        pendientes=Count("pk", filter=Q(corte__isnull=True)),
    )

    return render(request, "panel/impresion.html", {
        "titulo": "Seguimiento de Impresión",
        "busqueda": busqueda,
        "totales": totales,
        "registros": Paginator(registros, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registroimpresion", raise_exception=True)
def nuevo(request):
    formulario = NuevaImpresionForm(request.POST if request.method == "POST" else None)

    if request.method == "POST" and formulario.is_valid():
        registro = formulario.save()
        messages.success(request, f"Guardaste la impresión de {registro.diseno}.")
        if request.user.has_perm("produccion.view_registroimpresion"):
            return redirect("impresion:seguimiento")
        return redirect("impresion:nuevo")

    return render(request, "panel/impresion.html", {
        "titulo": "Registrar impresión",
        "formulario": formulario,
    })


app_name = "impresion"

urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]