import re

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Greatest
from django.shortcuts import redirect, render
from django.utils.timezone import localdate

from .forms import RegistroEnmasilladoForm
from .lotes_formulario import datos_opcion_lote
from .bombas import MATERIALES, MEDIDAS
from .models import (
    EnmasilladoIndependiente, EntregaAguaLatex,
    RegistroEnmasillado, ReservaRefrescado,
)


PERMISOS_SEGUIMIENTO = (
    "produccion.view_entregaagualatex",
    "produccion.view_registroenmasillado",
)


def entregas_con_avance():
    return EntregaAguaLatex.objects.select_related("recepcion__entrega__orden").annotate(
        enmasilladas=Sum("registros_enmasillado__cantidad", default=0),
    ).annotate(
        pendientes=Greatest(F("cantidad") - F("enmasilladas"), 0),
    ).order_by("-fecha", "-pk")


class SelectorEntregaEnmasillado(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            entrega = value.instance
            lote = entrega.recepcion.entrega
            tamano = lote.tamano_bomba.strip()
            circunferencia = lote.medida.strip()
            opcion["attrs"].update(datos_opcion_lote(lote, entrega.recepcion.calidad))
            opcion["attrs"].update({
                "data-tamano": tamano if len(tamano) <= 30 else "",
                "data-circunferencia": circunferencia if len(circunferencia) <= 30 else "",
                "data-calidad": entrega.recepcion.calidad,
                "data-pendientes": entrega.pendientes,
            })
            opcion["label"] = (
                f"{lote.etiqueta_origen} · {entrega.fecha:%d/%m/%Y} · "
                f"Entrega #{entrega.pk} · {entrega.pendientes} por enmasillar"
            )
        return opcion


class NuevoEnmasilladoForm(RegistroEnmasilladoForm):
    class Meta(RegistroEnmasilladoForm.Meta):
        fields = (
            "entrega", "fecha", "cantidad", "tamano", "circunferencia", "calidad",
            "latex", "masilla", "capas", "responsable", "observaciones",
        )
        widgets = {
            "entrega": SelectorEntregaEnmasillado,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {
            "entrega": "Escoge la entrega de Agua látex",
            "cantidad": "¿Cuántas bombas enmasillaste?",
            "circunferencia": "Medida",
            "masilla": "Tipo de masilla",
            "capas": "Número de capas",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["entrega"].queryset = entregas_con_avance().filter(pendientes__gt=0)
        self.fields["entrega"].empty_label = "Selecciona una entrega"


class NuevoEnmasilladoIndependienteForm(forms.ModelForm):
    fecha = forms.DateField(initial=localdate, widget=forms.DateInput(
        format="%Y-%m-%d", attrs={"type": "date"},
    ))
    tamano = forms.ChoiceField(label="Tamaño de la bomba", choices=MEDIDAS)
    medida = forms.CharField(max_length=50, required=False)
    tipo_neumatico = forms.ChoiceField(label="Tipo de neumático", choices=MATERIALES)
    cantidad = forms.IntegerField(min_value=1, max_value=2_147_483_647)

    class Meta:
        model = EnmasilladoIndependiente
        fields = (
            "fecha", "referencia", "tamano", "medida", "tipo_neumatico", "calidad",
            "cantidad", "masilla", "capas", "responsable", "observaciones",
        )
        widgets = {"observaciones": forms.Textarea(attrs={"rows": 3})}


@login_required(login_url="ingresar")
@permission_required("produccion.add_registroenmasillado", raise_exception=True)
def registrar_enmasillado_independiente(request):
    formulario = NuevoEnmasilladoIndependienteForm(
        request.POST if request.method == "POST" else None,
        initial={"responsable": request.user.get_full_name() or request.user.get_username()},
    )
    if request.method == "POST" and formulario.is_valid():
        with transaction.atomic():
            datos = formulario.cleaned_data
            registro = formulario.save(commit=False)
            registro.reserva = ReservaRefrescado.objects.create(
                fecha=datos["fecha"],
                tamano_bomba=datos["tamano"],
                medida=datos["medida"],
                tipo_neumatico=datos["tipo_neumatico"],
                cantidad=datos["cantidad"],
            )
            registro.save()
        messages.success(request, f"Guardaste {registro.reserva.etiqueta_origen} para Refrescado.")
        if request.user.has_perms(PERMISOS_SEGUIMIENTO):
            return redirect("seguimiento_enmasillado")
        return redirect("registrar_enmasillado_independiente")
    return render(request, "panel/enmasillado.html", {
        "formulario": formulario,
        "independiente": True,
    })


class FiltroPlanilla(forms.Form):
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde and hasta and desde > hasta:
            self.add_error("hasta", "La fecha final debe ser igual o posterior a la inicial.")
        return datos


@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento_enmasillado(request):
    busqueda = request.GET.get("q", "").strip()
    entregas = entregas_con_avance()
    if busqueda:
        criterio = Q(recepcion__entrega__orden__numero__icontains=busqueda)
        codigo = re.fullmatch(r"(?:LB-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(recepcion__entrega_id=int(codigo[1]))
        entregas = entregas.filter(criterio)

    totales = entregas.aggregate(
        entregadas=Sum("cantidad", default=0),
        total_enmasilladas=Sum("enmasilladas", default=0),
        total_pendientes=Sum("pendientes", default=0),
    )
    filtros_planilla = FiltroPlanilla(request.GET)
    registros = RegistroEnmasillado.objects.filter(
        entrega_id__in=entregas.order_by().values("pk"),
    ).select_related("entrega__recepcion__entrega__orden").annotate(
        refrescadas=Sum("recepciones_refrescado__registros_refrescado__cantidad", default=0),
    ).order_by("-fecha", "-pk")
    if filtros_planilla.is_valid():
        desde = filtros_planilla.cleaned_data["desde"]
        hasta = filtros_planilla.cleaned_data["hasta"]
        if desde:
            registros = registros.filter(fecha__gte=desde)
        if hasta:
            registros = registros.filter(fecha__lte=hasta)
    else:
        registros = registros.none()

    independientes = EnmasilladoIndependiente.objects.select_related("reserva").annotate(
        enviadas=Sum("reserva__recepciones_refrescado__cantidad", default=0),
    ).order_by("-reserva__fecha", "-pk")
    if busqueda:
        criterio = Q(referencia__icontains=busqueda) | Q(responsable__icontains=busqueda)
        codigo = re.fullmatch(r"(?:RV-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(reserva_id=int(codigo[1]))
        independientes = independientes.filter(criterio)

    return render(request, "panel/seguimiento_enmasillado.html", {
        "busqueda": busqueda,
        "totales": totales,
        "entregas": Paginator(entregas, 20).get_page(request.GET.get("pagina")),
        "filtros_planilla": filtros_planilla,
        "planilla": Paginator(registros, 20).get_page(request.GET.get("planilla")),
        "independientes": Paginator(independientes, 20).get_page(request.GET.get("independientes")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_registroenmasillado", raise_exception=True)
def registrar_enmasillado(request):
    formulario = NuevoEnmasilladoForm(
        request.POST if request.method == "POST" else None,
        initial={
            "entrega": request.GET.get("entrega"),
            "responsable": request.user.get_full_name() or request.user.get_username(),
        },
    )
    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                registro = formulario.save()
                messages.success(request, f"Guardaste {registro.cantidad} bombas enmasilladas.")
                return redirect("registrar_enmasillado")

    return render(request, "panel/enmasillado.html", {"formulario": formulario})
