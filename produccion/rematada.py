import re

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce, Greatest
from django.shortcuts import redirect, render
from django.urls import path

from .forms import RegistroRematadaForm
from .lotes_formulario import datos_opcion_lote
from .models import EntregaEnrollado, RecepcionAguaLatex


def lotes_rematada():
    recepciones_directas = (
        RecepcionAguaLatex.objects.filter(entrega_id=OuterRef("pk"), rematada__isnull=True)
        .order_by()
        .values("entrega_id")
        .annotate(total=Sum("cantidad"))
        .values("total")
    )
    return EntregaEnrollado.objects.select_related("orden").annotate(
        recibidas=Sum("registros_rematada__cantidad_recibida", default=0),
        enviadas=Sum("registros_rematada__cantidad_total", default=0),
        recibidas_directo=Coalesce(Subquery(recepciones_directas), 0),
    ).annotate(
        por_recibir=Greatest(F("cantidad") - F("recibidas") - F("recibidas_directo"), 0),
        por_enviar=Greatest(F("recibidas") - F("enviadas"), 0),
    ).order_by("-fecha", "-pk")


class OpcionLoteRematada(forms.ModelChoiceField):
    def label_from_instance(self, lote):
        return f"{lote} · {lote.por_recibir} por recibir · {lote.por_enviar} por enviar"


class SelectorLoteRematada(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            opcion["attrs"].update(datos_opcion_lote(value.instance))
        return opcion


class NuevaRematadaForm(RegistroRematadaForm):
    class Meta(RegistroRematadaForm.Meta):
        field_classes = {"entrega": OpcionLoteRematada}
        widgets = {
            "entrega": SelectorLoteRematada,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["entrega"].queryset = lotes_rematada().filter(
            Q(por_recibir__gt=0) | Q(por_enviar__gt=0)
        )


@login_required(login_url="ingresar")
@permission_required("produccion.view_registrorematada", raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    lotes = lotes_rematada()
    if busqueda:
        criterio = Q(enrollado_por__icontains=busqueda) | Q(orden__numero__icontains=busqueda)
        codigo = re.fullmatch(r"(?:LB-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(pk=int(codigo[1]))
        lotes = lotes.filter(criterio)

    totales = lotes.aggregate(
        total_recibidas=Sum("recibidas", default=0),
        total_enviadas=Sum("enviadas", default=0),
        total_por_recibir=Sum("por_recibir", default=0),
        total_por_enviar=Sum("por_enviar", default=0),
    )
    return render(request, "panel/rematada.html", {
        "titulo": "Seguimiento de Rematada",
        "busqueda": busqueda,
        "totales": totales,
        "lotes": Paginator(lotes, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registrorematada", raise_exception=True)
def nuevo(request):
    formulario = NuevaRematadaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                registro = formulario.save()
                messages.success(request, f"Guardaste el movimiento del lote {registro.entrega.codigo_lote}.")
                if request.user.has_perm("produccion.view_registrorematada"):
                    return redirect("rematada:seguimiento")
                return redirect("rematada:nuevo")

    return render(request, "panel/rematada.html", {
        "titulo": "Registrar Rematada",
        "formulario": formulario,
    })


app_name = "rematada"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]
