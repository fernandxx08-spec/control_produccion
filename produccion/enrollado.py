import re

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce, Greatest
from django.shortcuts import redirect, render
from django.urls import path
from .bombas import MATERIALES, material_neumatico, medida_bomba, texto_simple
from .forms import EntregaEnrolladoForm
from .models import EntregaEnrollado, RecepcionAguaLatex


class NuevoEnrolladoForm(EntregaEnrolladoForm):
    class Meta(EntregaEnrolladoForm.Meta):
        fields = (
            "fecha", "tipo_proceso", "enrollado_por", "tamano_planilla", "medida",
            "neumatico_planilla","calidad", "cantidad", "firma_responsable",
            
        )
        widgets = {"fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}
        labels = {"cantidad": "Cantidad"}
        help_texts = {
            "medida": "Escribe la medida como está en la planilla, por ejemplo 44.5.",
            "firma_responsable": "Escribe el nombre de quien firma o confirma la fila.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop("tamano_bomba", None)
        self.fields.pop("tipo_neumatico", None)
        self.fields["calidad"].required = True

    def clean(self):
        datos = super().clean()
        tamano = medida_bomba(datos.get("tamano_planilla", "")) or medida_bomba(
            datos.get("medida", "")
        )
        neumatico = datos.get("neumatico_planilla", "")
        materiales = set(re.findall(r"\b(?:latex|butilo)\b", texto_simple(neumatico)))
        material = next(iter(materiales)) if len(materiales) == 1 else material_neumatico(neumatico)

        if tamano:
            self.instance.tamano_bomba = tamano
        elif "tamano_planilla" in datos:
            self.add_error("tamano_planilla", "Escribe un tamaño del catálogo, por ejemplo #2.")

        if material:
            self.instance.tipo_neumatico = material
        elif "neumatico_planilla" in datos:
            self.add_error("neumatico_planilla", "Escribe Látex o Butilo según corresponda al lote.")

        return datos


@login_required(login_url="ingresar")
@permission_required("produccion.view_entregaenrollado", raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    lotes = EntregaEnrollado.objects.select_related("orden")
    if busqueda:
        criterio = (
            Q(enrollado_por__icontains=busqueda)
            | Q(firma_responsable__icontains=busqueda)
            | Q(tipo_proceso__icontains=busqueda)
            | Q(tamano_planilla__icontains=busqueda)
            | Q(medida__icontains=busqueda)
            | Q(neumatico_planilla__icontains=busqueda)
            | Q(orden__numero__icontains=busqueda)
        )
        tamano = medida_bomba(busqueda)
        if tamano:
            criterio |= Q(tamano_bomba=tamano)
        material = texto_simple(busqueda)
        if material in dict(MATERIALES):
            criterio |= Q(tipo_neumatico=material)
        codigo = re.fullmatch(r"(?:LB-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(pk=int(codigo[1]))
        lotes = lotes.filter(criterio)

    recepciones_directas = (
        RecepcionAguaLatex.objects.filter(entrega_id=OuterRef("pk"), rematada__isnull=True)
        .order_by()
        .values("entrega_id")
        .annotate(total=Sum("cantidad"))
        .values("total")
    )
    lotes = lotes.annotate(
        recibidas=Sum("registros_rematada__cantidad_recibida", default=0)
        + Coalesce(Subquery(recepciones_directas), 0),
    ).annotate(
        pendientes=Greatest(F("cantidad") - F("recibidas"), 0),
    ).order_by("-fecha", "-pk")

    totales = lotes.aggregate(
        enrolladas=Sum("cantidad", default=0),
        total_recibidas=Sum("recibidas", default=0),
        total_pendientes=Sum("pendientes", default=0),
    )
    return render(request, "panel/enrollado.html", {
        "titulo": "Seguimiento de Enrollado",
        "busqueda": busqueda,
        "totales": totales,
        "lotes": Paginator(lotes, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_entregaenrollado", raise_exception=True)
def nuevo(request):
    formulario = NuevoEnrolladoForm(
        request.POST if request.method == "POST" else None,
        instance=EntregaEnrollado(tipo_proceso="Enrollado"),
    )
    if request.method == "POST" and formulario.is_valid():
        lote = formulario.save()
        messages.success(request, f"Guardaste el lote {lote.codigo_lote} con {lote.cantidad} bombas.")
        if request.user.has_perm("produccion.view_entregaenrollado"):
            return redirect("enrollado:seguimiento")
        return redirect("enrollado:nuevo")

    return render(request, "panel/enrollado.html", {
        "titulo": "Registrar Enrollado",
        "formulario": formulario,
    })


app_name = "enrollado"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nuevo/", nuevo, name="nuevo"),
]
