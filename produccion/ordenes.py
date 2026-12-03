from collections import Counter
from contextlib import suppress

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Greatest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from inventario.fotos import CampoFotoBalon
from inventario.models import Balon

from .consultas import ordenes_con_avance
from .models import OrdenProduccion


class NuevaOrdenForm(forms.ModelForm):
    referencia_escrita = forms.CharField(
        label="Referencia del balón a fabricar", max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Ej. Voleibol verde"}),
    )
    foto_referencia = CampoFotoBalon(
        label="Seleccionar imagen (opcional)",
        required=False,
        widget=forms.FileInput(),
        help_text="JPG, PNG o WebP, hasta 5 MB.",
    )

    class Meta:
        model = OrdenProduccion
        fields = ("numero", "pedido", "referencia_escrita", "foto_referencia", "cantidad_programada", "fecha")
        labels = {
            "numero": "Número de orden",
            "pedido": "Pedido (opcional)",
        }
        widgets = {
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, puede_cargar_foto=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not puede_cargar_foto:
            self.fields.pop("foto_referencia")

    def clean(self):
        datos = super().clean()
        referencia = datos.get("referencia_escrita")
        if referencia:
            coincidencias = list(Balon.objects.filter(referencia__iexact=referencia)[:2])
            if len(coincidencias) == 1:
                self.instance.balon = coincidencias[0]
        return datos


def fotos_catalogo():
    balones = list(Balon.objects.only("referencia", "foto"))
    cantidades = Counter(balon.referencia.lower() for balon in balones)
    return {
        balon.referencia.lower(): balon.foto.url
        for balon in balones
        if balon.foto and cantidades[balon.referencia.lower()] == 1
    }


@login_required(login_url="ingresar")
@permission_required("produccion.view_ordenproduccion", raise_exception=True)
def seguimiento(request):
    busqueda = request.GET.get("q", "").strip()
    ordenes = OrdenProduccion.objects.order_by("-fecha", "-pk")
    if busqueda:
        ordenes = ordenes.filter(
            Q(numero__icontains=busqueda)
            | Q(pedido__icontains=busqueda)
            | Q(referencia_escrita__icontains=busqueda)
            | Q(balon__referencia__icontains=busqueda)
        )

    filas = ordenes_con_avance(ordenes).annotate(
        pendientes=Greatest(F("cantidad_programada") - F("total_ingresado_bodega"), 0),
    ).values(
        "pk", "numero", "pedido", "fecha", "cantidad_programada",
        "referencia_escrita", "balon__referencia", "balon__talla", "balon__color",
        "total_ingresado_bodega", "pendientes",
    )
    return render(request, "panel/ordenes.html", {
        "titulo": "Órdenes de producción",
        "busqueda": busqueda,
        "ordenes": Paginator(filas, 20).get_page(request.GET.get("pagina")),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.view_ordenproduccion", raise_exception=True)
def detalle(request, pk):
    orden = get_object_or_404(ordenes_con_avance(OrdenProduccion.objects.all()), pk=pk)
    etapas = (
        ("Enrollado", "Enrolladas", orden.total_enrollado),
        ("Rematada", "Enviadas a Agua látex", orden.total_rematado),
        ("Agua látex", "Enviadas a Enmasillado", orden.total_enviado_enmasillado),
        ("Enmasillado", "Enmasilladas", orden.total_enmasillado),
        ("Refrescado", "Terminadas", orden.total_refrescado),
        ("Impresión", "Balones previstos", orden.total_previsto_corte),
        ("Corte", "Balones obtenidos", orden.total_obtenido_corte),
        ("Repujado", "Repujados", orden.total_repujado),
        ("Armado", "Entregados para armar", orden.total_encargado),
        ("Armado", "Balones aprobados", orden.total_recibido_armado),
        ("Vulcanizado", "Vulcanizados", orden.total_vulcanizado),
        ("Bodega", "Ingresados", orden.total_ingresado_bodega),
    )
    return render(request, "panel/ordenes.html", {
        "titulo": orden.numero,
        "orden": orden,
        "etapas": etapas,
        "pendientes": max(0, orden.cantidad_programada - orden.total_ingresado_bodega),
    })


@login_required(login_url="ingresar")
@permission_required("produccion.add_ordenproduccion", raise_exception=True)
def nueva(request):
    es_post = request.method == "POST"
    puede_cargar_foto = request.user.is_staff and request.user.has_perm("inventario.change_balon")
    hay_foto = es_post and "foto_referencia" in request.FILES
    if hay_foto and not puede_cargar_foto:
        raise PermissionDenied
    formulario = NuevaOrdenForm(
        request.POST if es_post else None,
        request.FILES if es_post else None,
        puede_cargar_foto=puede_cargar_foto,
    )
    if es_post and formulario.is_valid():
        foto = formulario.cleaned_data.get("foto_referencia")
        foto_guardada = None
        try:
            with transaction.atomic():
                orden = formulario.save()
                if foto:
                    destino, campo = (orden.balon, "foto") if orden.balon_id else (orden, "foto_orden")
                    getattr(destino, campo).save(foto.name, foto, save=False)
                    foto_guardada = getattr(destino, campo)
                    destino.save(update_fields=[campo])
        except (IntegrityError, OSError) as error:
            if foto_guardada:
                with suppress(OSError):
                    foto_guardada.delete(save=False)
            if isinstance(error, OSError):
                if not foto:
                    raise
                formulario.add_error("foto_referencia", "No se pudo guardar la imagen. Selecciónala de nuevo.")
            elif OrdenProduccion.objects.filter(numero=formulario.cleaned_data["numero"]).exists():
                formulario.add_error("numero", "Ese número de orden ya está registrado.")
            else:
                raise
        else:
            messages.success(request, f"Guardaste la orden {orden.numero}.")
            if request.user.has_perm("produccion.view_ordenproduccion"):
                return redirect("ordenes:detalle", pk=orden.pk)
            return redirect("ordenes:nueva")

    return render(request, "panel/ordenes.html", {
        "titulo": "Nueva orden de producción",
        "formulario": formulario,
        "hay_foto": hay_foto,
        "fotos_catalogo": fotos_catalogo(),
    })


app_name = "ordenes"
urlpatterns = [
    path("", seguimiento, name="seguimiento"),
    path("nueva/", nueva, name="nueva"),
    path("<int:pk>/", detalle, name="detalle"),
]
