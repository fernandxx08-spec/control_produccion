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
from django.utils.timezone import localdate

from .forms import RecepcionRefrescadoForm, RegistroRefrescadoForm
from .lotes_formulario import datos_opcion_lote
from .models import RecepcionRefrescado, RegistroEnmasillado, RegistroRefrescado, ReservaRefrescado


PERMISOS_SEGUIMIENTO = (
    "produccion.view_recepcionrefrescado",
    "produccion.view_registrorefrescado",
)
RUTA_LOTE = "entrega__recepcion__entrega"


def enmasillados_con_saldo():
    return RegistroEnmasillado.objects.select_related(f"{RUTA_LOTE}__orden").annotate(
        recibidas=Sum("recepciones_refrescado__cantidad", default=0),
    ).annotate(
        por_recibir=Greatest(F("cantidad") - F("recibidas"), 0),
    ).order_by("-fecha", "-pk")


class SelectorEnmasillado(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            registro = value.instance
            lote = registro.entrega.recepcion.entrega
            tamano = registro.tamano if lote.orden_id else lote.tamano_bomba
            opcion["attrs"].update(datos_opcion_lote(lote, registro.calidad or registro.entrega.recepcion.calidad))
            opcion["attrs"].update({
                "data-tamano": tamano,
                "data-material": lote.tipo_neumatico,
            })
            opcion["label"] = (
                f"{lote.etiqueta_origen} · {registro.fecha:%d/%m/%Y} · "
                f"Enmasillado #{registro.pk} · {registro.por_recibir} por recibir"
            )
        return opcion


class RecibirRefrescadoForm(RecepcionRefrescadoForm):
    class Meta(RecepcionRefrescadoForm.Meta):
        widgets = {
            "enmasillado": SelectorEnmasillado,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["enmasillado"].queryset = enmasillados_con_saldo().filter(por_recibir__gt=0)


class OpcionRecepcionRefrescado(forms.ModelChoiceField):
    def label_from_instance(self, recepcion):
        return f"{recepcion} · Recepción #{recepcion.pk} · {recepcion.por_terminar} por terminar"


class SelectorRecepcionRefrescado(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            opcion["attrs"].update(datos_opcion_lote(value.instance.lote_bombas, value.instance.calidad_lote))
        return opcion


class TerminarRefrescadoForm(RegistroRefrescadoForm):
    class Meta(RegistroRefrescadoForm.Meta):
        field_classes = {"recepcion": OpcionRecepcionRefrescado}
        widgets = {
            "recepcion": SelectorRecepcionRefrescado,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recepcion"].queryset = RecepcionRefrescado.objects.select_related(
            f"enmasillado__{RUTA_LOTE}__orden", "reserva__enmasillado_independiente",
        ).annotate(
            por_terminar=F("cantidad") - Sum("registros_refrescado__cantidad", default=0),
        ).filter(por_terminar__gt=0).order_by("-fecha", "-pk")


def reservas_con_saldo():
    return ReservaRefrescado.objects.select_related("enmasillado_independiente").annotate(
        utilizadas=Sum("recepciones_refrescado__cantidad", default=0),
    ).annotate(
        disponibles=F("cantidad") - F("utilizadas"),
    ).order_by("-fecha", "-pk")


class NuevaReservaForm(forms.ModelForm):
    class Meta:
        model = ReservaRefrescado
        fields = ("fecha", "tamano_bomba", "medida", "tipo_neumatico", "cantidad")
        widgets = {"fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}


class SelectorReserva(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            reserva = value.instance
            independiente = getattr(reserva, "enmasillado_independiente", None)
            calidad = independiente.get_calidad_display() if independiente else ""
            opcion["attrs"].update(datos_opcion_lote(reserva, calidad))
            referencia = f" · {independiente.referencia}" if independiente and independiente.referencia else ""
            opcion["label"] = f"{reserva}{referencia} · {reserva.disponibles} disponibles"
        return opcion


class UsarReservaForm(forms.ModelForm):
    class Meta:
        model = RecepcionRefrescado
        fields = ("reserva", "fecha", "cantidad")
        labels = {"cantidad": "Cantidad que entra a Refrescado"}
        widgets = {
            "reserva": SelectorReserva,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reserva"].required = True
        self.fields["reserva"].queryset = reservas_con_saldo().filter(disponibles__gt=0)

    def clean(self):
        datos = super().clean()
        reserva = datos.get("reserva")
        cantidad = datos.get("cantidad")
        fecha = datos.get("fecha")
        if reserva is None or cantidad is None or fecha is None:
            return datos

        try:
            reserva = ReservaRefrescado.objects.select_for_update().get(pk=reserva.pk)
        except ReservaRefrescado.DoesNotExist:
            self.add_error("reserva", "La reserva seleccionada ya no existe.")
            return datos

        utilizadas = reserva.recepciones_refrescado.aggregate(total=Sum("cantidad", default=0))["total"]
        disponibles = reserva.cantidad - utilizadas
        if cantidad > disponibles:
            self.add_error("cantidad", f"Solo quedan {disponibles} bombas en esta reserva.")
        if fecha < reserva.fecha:
            self.add_error("fecha", "La fecha debe ser igual o posterior al registro de la reserva.")

        self.instance.tamano_bomba = reserva.tamano_bomba
        self.instance.tipo_neumatico = reserva.tipo_neumatico
        return datos


@login_required(login_url="ingresar")
@permission_required(PERMISOS_SEGUIMIENTO, raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    filas = enmasillados_con_saldo()
    reservas = reservas_con_saldo()
    if busqueda:
        criterio = Q(**{f"{RUTA_LOTE}__orden__numero__icontains": busqueda})
        codigo = re.fullmatch(r"(?:LB-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo:
            criterio |= Q(**{f"{RUTA_LOTE}_id": int(codigo[1])})
        filas = filas.filter(criterio)
        criterio_reserva = (
            Q(tamano_bomba__iexact=busqueda)
            | Q(tipo_neumatico__icontains=busqueda)
            | Q(medida__icontains=busqueda)
            | Q(enmasillado_independiente__referencia__icontains=busqueda)
        )
        codigo_reserva = re.fullmatch(r"(?:RV-)?([0-9]{1,18})", busqueda, re.IGNORECASE)
        if codigo_reserva:
            criterio_reserva |= Q(pk=int(codigo_reserva[1]))
        reservas = reservas.filter(criterio_reserva)

    terminadas_por_enmasillado = (
        RegistroRefrescado.objects.filter(recepcion__enmasillado_id=OuterRef("pk"))
        .order_by()
        .values("recepcion__enmasillado_id")
        .annotate(total=Sum("cantidad"))
        .values("total")
    )
    filas = filas.annotate(
        terminadas=Coalesce(Subquery(terminadas_por_enmasillado), 0),
    ).annotate(
        por_terminar=Greatest(F("recibidas") - F("terminadas"), 0),
    )

    recepciones_reserva = RecepcionRefrescado.objects.filter(
        reserva_id__in=reservas.order_by().values("pk"),
    )
    terminadas_reserva = RegistroRefrescado.objects.filter(
        recepcion__in=recepciones_reserva,
    )
    hoy = localdate()
    terminadas_hoy = RegistroRefrescado.objects.filter(fecha=hoy).filter(
        Q(recepcion__enmasillado_id__in=filas.order_by().values("pk"))
        | Q(recepcion__in=recepciones_reserva),
    ).aggregate(total=Sum("cantidad", default=0))["total"]
    totales = filas.aggregate(
        pendientes_recepcion=Sum("por_recibir", default=0),
        pendientes_trabajo=Sum("por_terminar", default=0),
    )
    totales["pendientes_trabajo"] += (
        recepciones_reserva.aggregate(total=Sum("cantidad", default=0))["total"]
        - terminadas_reserva.aggregate(total=Sum("cantidad", default=0))["total"]
    )
    totales["en_reserva"] = reservas.aggregate(
        total=Sum("disponibles", default=0),
    )["total"]

    return render(request, "panel/refrescado.html", {
        "titulo": "Seguimiento de Refrescado",
        "pantalla": "seguimiento",
        "busqueda": busqueda,
        "totales": totales,
        "hoy": hoy,
        "terminadas_hoy": terminadas_hoy,
        "filas": Paginator(filas, 20).get_page(request.GET.get("pagina")),
        "reservas": Paginator(reservas, 20).get_page(request.GET.get("reservas")),
    })


def _registrar(request, clase_formulario, titulo, pantalla, initial=None):
    formulario = clase_formulario(
        request.POST if request.method == "POST" else None,
        initial=initial,
    )
    if request.method == "POST":
        with transaction.atomic():
            if formulario.is_valid():
                registro = formulario.save()
                messages.success(request, f"Guardaste {registro.cantidad} bombas en este registro.")
                if request.user.has_perms(PERMISOS_SEGUIMIENTO):
                    return redirect("refrescado:seguimiento")
                return redirect(f"refrescado:{pantalla}")

    return render(request, "panel/refrescado.html", {
        "titulo": titulo,
        "pantalla": pantalla,
        "formulario": formulario,
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_recepcionrefrescado", raise_exception=True)
def recibir(request):
    return _registrar(request, RecibirRefrescadoForm, "Recibir de Enmasillado", "recibir")


@login_required(login_url="ingresar")
@permission_required("produccion.add_registrorefrescado", raise_exception=True)
def terminar(request):
    return _registrar(request, TerminarRefrescadoForm, "Registrar bombas terminadas", "terminar")


@login_required(login_url="ingresar")
@permission_required("produccion.add_recepcionrefrescado", raise_exception=True)
def registrar_reserva(request):
    return _registrar(request, NuevaReservaForm, "Registrar saldo de reserva", "registrar_reserva")


@login_required(login_url="ingresar")
@permission_required("produccion.add_recepcionrefrescado", raise_exception=True)
def usar_reserva(request):
    return _registrar(
        request, UsarReservaForm, "Usar reserva de Enmasillado", "usar_reserva",
        initial={"reserva": request.GET.get("reserva")},
    )


app_name = "refrescado"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("recibir/", recibir, name="recibir"),
    path("terminar/", terminar, name="terminar"),
    path("reservas/registro/", registrar_reserva, name="registrar_reserva"),
    path("reservas/usar/", usar_reserva, name="usar_reserva"),
]
