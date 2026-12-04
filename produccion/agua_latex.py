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

from .forms import EntregaAguaLatexForm, RecepcionAguaLatexForm
from .lotes_formulario import datos_opcion_lote
from .models import EntregaAguaLatex, RecepcionAguaLatex, RegistroRematada
from .rematada import lotes_rematada


PERMISOS_SEGUIMIENTO = (
    "produccion.view_recepcionagualatex",
    "produccion.view_entregaagualatex",
)


class OpcionConSaldo(forms.ModelChoiceField):
    def label_from_instance(self, registro):
        lote = registro.entrega
        return (
            f"{lote.etiqueta_origen} · {registro.fecha:%d/%m/%Y} · "
            f"Registro #{registro.pk} · {registro.saldo} disponibles"
        )


class SelectorLoteAguaLatex(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            registro = value.instance
            lote = registro.entrega
            opcion["attrs"].update(datos_opcion_lote(lote))
            opcion["attrs"]["data-calidad"] = lote.get_calidad_display()
            opcion["attrs"]["data-saldo"] = registro.saldo
        return opcion


class RecibirAguaLatexForm(RecepcionAguaLatexForm):
    class Meta(RecepcionAguaLatexForm.Meta):
        field_classes = {"rematada": OpcionConSaldo}
        widgets = {
            "rematada": SelectorLoteAguaLatex,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["calidad"].required = False
        self.fields["rematada"].queryset = RegistroRematada.objects.select_related(
            "entrega__orden",
        ).annotate(
            saldo=F("cantidad_total") - Sum("recepciones_agua_latex__cantidad", default=0),
        ).filter(saldo__gt=0).order_by("-fecha", "-pk")
        
    def clean(self):
        datos = super().clean()
        if datos.get("rematada") and datos.get("calidad") == "":
            calidad = datos["rematada"].entrega.get_calidad_display()
            if calidad:
                datos["calidad"] = calidad
            else:
                self.add_error(
                    "calidad", "Este lote no tiene calidad registrada. Escríbela aquí.",
                )
        return datos


class EnviarEnmasilladoForm(EntregaAguaLatexForm):
    class Meta(EntregaAguaLatexForm.Meta):
        field_classes = {"recepcion": OpcionConSaldo}
        widgets = {
            "recepcion": SelectorLoteAguaLatex,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recepcion"].queryset = RecepcionAguaLatex.objects.select_related(
            "entrega__orden",
        ).annotate(
            saldo=F("cantidad") - Sum("entregas_enmasillado__cantidad", default=0),
        ).filter(saldo__gt=0).order_by("-fecha", "-pk")


def _total_por_lote(modelo, campo_lote):
    totales = (
        modelo.objects.filter(**{campo_lote: OuterRef("pk")})
        .order_by()
        .values(campo_lote)
        .annotate(total=Sum("cantidad"))
        .values("total")
    )
    return Coalesce(Subquery(totales), 0)


@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    lotes = lotes_rematada().annotate(
        a_agua=F("enviadas") + F("recibidas_directo"),
        en_agua=_total_por_lote(RecepcionAguaLatex, "entrega_id"),
        a_enmasillado=_total_por_lote(EntregaAguaLatex, "recepcion__entrega_id"),
    ).annotate(
        por_confirmar=Greatest(F("a_agua") - F("en_agua"), 0),
        por_entregar=Greatest(F("en_agua") - F("a_enmasillado"), 0),
    ).filter(Q(a_agua__gt=0) | Q(en_agua__gt=0))

    if busqueda:
        criterio = Q(enrollado_por__icontains=busqueda) | Q(orden__numero__icontains=busqueda)
        codigo = re.fullmatch(r"(?:LB-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(pk=int(codigo[1]))
        lotes = lotes.filter(criterio)

    totales = lotes.aggregate(
        recibidas=Sum("en_agua", default=0),
        para_enmasillado=Sum("a_enmasillado", default=0),
        pendientes_confirmar=Sum("por_confirmar", default=0),
        pendientes_entregar=Sum("por_entregar", default=0),
    )
    return render(request, "panel/agua_latex.html", {
        "titulo": "Seguimiento de Agua látex",
        "pantalla": "seguimiento",
        "busqueda": busqueda,
        "totales": totales,
        "lotes": Paginator(lotes, 20).get_page(request.GET.get("pagina")),
    })


def _registrar(request, clase_formulario, titulo, pantalla):
    formulario = clase_formulario(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                formulario.save()
                messages.success(request, "Movimiento guardado.")
                if request.user.has_perms(PERMISOS_SEGUIMIENTO):
                    return redirect("agua_latex:seguimiento")
                return redirect(f"agua_latex:{pantalla}")

    return render(request, "panel/agua_latex.html", {
        "titulo": titulo,
        "pantalla": pantalla,
        "formulario": formulario,
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_recepcionagualatex", raise_exception=True)
def recibir(request):
    return _registrar(request, RecibirAguaLatexForm, "Recibir de Rematada", "recibir")


@login_required(login_url="ingresar")
@permission_required("produccion.add_entregaagualatex", raise_exception=True)
def entregar(request):
    return _registrar(request, EnviarEnmasilladoForm, "Entregar a Enmasillado", "entregar")


app_name = "agua_latex"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("recibir/", recibir, name="recibir"),
    path("entregar/", entregar, name="entregar"),
]
    