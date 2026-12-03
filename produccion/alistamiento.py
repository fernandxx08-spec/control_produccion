from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q, Sum
from django.shortcuts import redirect, render
from django.urls import path
from django.utils.timezone import localdate

from .bombas import CALIDADES, MATERIALES, MEDIDAS, material_neumatico, medida_bomba, texto_simple
from .consultas import LOTE_DESDE_REFRESCADO, ORDEN_DESDE_ASIGNACION
from .forms import AsignacionArmadoForm, RecepcionArmadoForm, SelectorRecepcionArmado
from .models import AsignacionArmado, RecepcionArmado, RegistroRefrescado


MATERIALES_FILTRO = tuple(
    (texto_simple(codigo), etiqueta) for codigo, etiqueta in MATERIALES
)


def lotes_disponibles():
    return RegistroRefrescado.objects.select_related(
        f"{LOTE_DESDE_REFRESCADO}__orden", "recepcion__reserva",
    ).annotate(
        asignadas=Sum("asignaciones_armado__cantidad_asignada", default=0),
    ).annotate(
        disponibles=F("cantidad") - F("asignadas"),
    ).filter(disponibles__gt=0).order_by("-fecha", "-pk")


class FiltrosBombas(forms.Form):
    medida = forms.ChoiceField(required=False, choices=(("", "Todas"), *MEDIDAS))
    material = forms.ChoiceField(required=False, choices=(("", "Todos"), *MATERIALES_FILTRO))


class OpcionLote(forms.ModelChoiceField):
    def label_from_instance(self, lote):
        return f"{lote} · {lote.disponibles} disponibles"


class FormularioEntrega(AsignacionArmadoForm):
    class Meta(AsignacionArmadoForm.Meta):
        fields = (
            "refrescado", "balon_destino", "orden_pedido", "trabajador",
            "fecha", "calidad", "tipo_material", "material_entregado", "cantidad_asignada",
        )
        field_classes = {"refrescado": OpcionLote}
        widgets = {
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "material_entregado": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["refrescado"].queryset = lotes_disponibles()
        referencias = self.fields["balon_destino"]
        referencias.queryset = referencias.queryset.order_by("referencia", "talla", "color")


class SelectorDevolucion(SelectorRecepcionArmado):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if not value:
            return opcion

        asignacion = value.instance
        pendientes = max(0, asignacion.cantidad_asignada - asignacion.total_recibido)

        if pendientes == 0:
            estado = "🟢 Completa"
            opcion["attrs"]["disabled"] = True
        elif asignacion.total_recibido == 0:
            estado = "🔴 Pendiente"
        else:
            estado = "🟡 Parcial"

        opcion["label"] = f"{estado} · {pendientes} pendientes · {label}"
        return opcion


class FormularioDevolucion(RecepcionArmadoForm):
    class Meta(RecepcionArmadoForm.Meta):
        widgets = {
            **RecepcionArmadoForm.Meta.widgets,
            "asignacion": SelectorDevolucion,
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }


def _guardar(formulario):
    if formulario.is_bound:
        with transaction.atomic():
            if formulario.is_valid():
                return formulario.save()
    return None


@login_required(login_url="ingresar")
@permission_required("produccion.view_registrorefrescado", raise_exception=True)
def bombas(request):
    filtros = FiltrosBombas(request.GET)
    filas = []
    medidas = dict(MEDIDAS)
    materiales = dict(MATERIALES_FILTRO)
    if filtros.is_valid():
        datos = filtros.cleaned_data
        for registro in lotes_disponibles():
            recepcion = registro.recepcion
            lote = recepcion.lote_bombas
            medida_guardada = recepcion.tamano_bomba or lote.tamano_bomba
            tipo_guardado = recepcion.tipo_neumatico or lote.tipo_neumatico
            medida = medida_bomba(lote.tamano_bomba) or medida_bomba(recepcion.tamano_bomba)
            material = (
                material_neumatico(lote.tipo_neumatico)
                or material_neumatico(recepcion.tipo_neumatico)
                or texto_simple(tipo_guardado)
            )
            if datos["medida"] and datos["medida"] != medida:
                continue
            if datos["material"] and datos["material"] != material:
                continue
            filas.append({
                "id": registro.pk, "lote": lote.etiqueta_origen,
                "medida": medidas.get(medida, medida_guardada or "—"),
                "material": materiales.get(material, tipo_guardado or "—"),
                "disponibles": registro.disponibles,
            })

    return render(request, "panel/alistamiento.html", {
        "titulo": "Bombas disponibles",
        "pantalla": "bombas",
        "filtros": filtros,
        "filas": filas,
        "total": sum(fila["disponibles"] for fila in filas),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_asignacionarmado", raise_exception=True)
def entregar(request):
    formulario = FormularioEntrega(
        request.POST if request.method == "POST" else None,
        initial={"refrescado": request.GET.get("lote")},
    )
    entrega = _guardar(formulario)
    if entrega is not None:
        messages.success(request, f"Entregaste {entrega.cantidad_asignada} bombas a {entrega.trabajador.nombre}.")
        return redirect("alistamiento:entregar")
    return render(request, "panel/alistamiento.html", {
        "titulo": "Entregar material", "pantalla": "entregar", "formulario": formulario,
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_recepcionarmado", raise_exception=True)
def recibir(request):
    formulario = FormularioDevolucion(request.POST if request.method == "POST" else None)
    recepcion = _guardar(formulario)
    if recepcion is not None:
        messages.success(
            request,
            f"Guardaste {recepcion.cantidad} balones aprobados y {recepcion.cantidad_devuelta} por corregir.",
        )
        return redirect("alistamiento:recibir")
    return render(request, "panel/alistamiento.html", {
        "titulo": "Recibir devolución", "pantalla": "recibir", "formulario": formulario,
    })


def resumen_entregas_mes(asignaciones, mes):
    try:
        fecha = date.fromisoformat(f"{mes}-01")
    except ValueError:
        fecha = localdate().replace(day=1)

    acumulado = {
        texto_simple(codigo): {"nombre": nombre, "cantidad": 0}
        for codigo, nombre in CALIDADES
    }
    alias = {texto_simple(nombre): texto_simple(codigo) for codigo, nombre in CALIDADES}
    alias.update({"termosellada": "premium", "semi profesional": "semiprofesional"})
    entregas_mes = (
        asignaciones.filter(fecha__year=fecha.year, fecha__month=fecha.month)
        .order_by()
        .values("calidad")
        .annotate(total=Sum("cantidad_asignada"))
    )
    for fila in entregas_mes:
        nombre = fila["calidad"].strip()
        clave = texto_simple(nombre)
        categoria = acumulado.setdefault(
            alias.get(clave, clave), {"nombre": nombre or "Sin calidad", "cantidad": 0},
        )
        categoria["cantidad"] += fila["total"]

    return fecha, list(acumulado.values())


@login_required(login_url="ingresar")
@permission_required(
    ("produccion.view_asignacionarmado", "produccion.view_recepcionarmado"), raise_exception=True,
)
def armados(request):
    busqueda = request.GET.get("q", "").strip()
    asignaciones = AsignacionArmado.objects.all()
    if busqueda:
        referencias_anteriores = Q()
        for ruta in ORDEN_DESDE_ASIGNACION[1:]:
            referencias_anteriores |= Q(**{f"{ruta}__balon__referencia__icontains": busqueda})
        consulta = Q(trabajador__nombre__icontains=busqueda) | Q(
            balon_destino__referencia__icontains=busqueda,
        ) | (
            Q(balon_destino__isnull=True) & referencias_anteriores
        )
        asignaciones = asignaciones.filter(consulta)

    mes, por_calidad = resumen_entregas_mes(asignaciones, request.GET.get("mes", ""))
    recepciones = RecepcionArmado.objects.filter(
        asignacion_id__in=asignaciones.values("pk"),
    ).select_related(
        "asignacion__trabajador", "asignacion__balon_destino",
        *(f"asignacion__{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
    ).annotate(traidos=F("cantidad") + F("cantidad_devuelta")).order_by("-fecha", "-pk")

    entregas = asignaciones.select_related(
        "trabajador", "balon_destino",
        *(f"{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
    ).annotate(
        aprobados=Sum("recepciones_armado__cantidad", default=0),
    ).annotate(
        pendientes=F("cantidad_asignada") - F("aprobados"),
    ).order_by("-fecha", "-pk")

    totales = entregas.aggregate(
        entregados=Sum("cantidad_asignada", default=0),
        total_aprobados=Sum("aprobados", default=0),
        total_pendientes=Sum("pendientes", default=0),
    )

    return render(request, "panel/alistamiento.html", {
        "titulo": "Seguimiento de armado",
        "pantalla": "armados",
        "busqueda": busqueda,
        "mes": mes,
        "por_calidad": por_calidad,
        "totales": totales,
        "entregas": Paginator(entregas, 20).get_page(request.GET.get("entregas")),
        "recepciones": Paginator(recepciones, 20).get_page(request.GET.get("recepciones")),
    })


app_name = "alistamiento"
urlpatterns = [
    path("armados/", armados, name="armados"),
    path("bombas/", bombas, name="bombas"),
    path("entregas/nueva/", entregar, name="entregar"),
    path("devoluciones/nueva/", recibir, name="recibir"),
]
