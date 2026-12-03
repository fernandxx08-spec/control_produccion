from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import redirect, render
from django.urls import path

from .forms import RegistroRepujadoForm
from .models import RegistroRepujado


PERMISO_SEGUIMIENTO = "produccion.view_registrorepujado"


class NuevoRepujadoForm(RegistroRepujadoForm):
    class Meta(RegistroRepujadoForm.Meta):
        widgets = {
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }


@login_required(login_url="ingresar")
@permission_required(PERMISO_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    registros = RegistroRepujado.objects.order_by("-fecha", "-pk")

    if busqueda:
        registros = registros.filter(
            Q(referencia_balon__icontains=busqueda)
            | Q(modelo__icontains=busqueda)
            | Q(tamano_balon__icontains=busqueda)
            | Q(tipo_material__icontains=busqueda)
            | Q(responsable__icontains=busqueda)
        )

    totales = registros.aggregate(
        total_repujados=Sum("cantidad", default=0),
        total_clicset=Sum("cantidad_rebajada_clicset", default=0),
        total_reborde=Sum("cantidad_rebajada_reborde", default=0),
    )

    return render(request, "panel/repujado.html", {
        "titulo": "Seguimiento de Repujado",
        "busqueda": busqueda,
        "totales": totales,
        "registros": Paginator(registros, 20).get_page(request.GET.get("registros")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registrorepujado", raise_exception=True)
def nuevo(request):
    formulario = NuevoRepujadoForm(
        request.POST if request.method == "POST" else None,
    )
    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                formulario.save()
                messages.success(request, "Guardaste el trabajo de Repujado.")
                if request.user.has_perm(PERMISO_SEGUIMIENTO):
                    return redirect("repujado:seguimiento")
                return redirect("repujado:nuevo")

    return render(request, "panel/repujado.html", {
        "titulo": "Registrar repujado",
        "formulario": formulario,
    })


app_name = "repujado"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]
