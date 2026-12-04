from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import (
    DestinoDespachoForm, EntradaMateriaPrimaForm, MovimientoBalonForm,
    SalidaBalonForm, SalidaMateriaPrimaForm,
)
from .models import Balon, MateriaPrima, ReservaBalon, SalidaBalon, SalidaMateriaPrima
from .services import (
    cancelar_reserva_balon,
    despachar_reserva_balon,
    registrar_reserva_balon,
    registrar_salida,
    registrar_salida_balon,
)


@login_required(login_url="admin:login")
@permission_required("inventario.view_materiaprima", raise_exception=True)
def resumen_inventario(request):
    salidas = (
        SalidaMateriaPrima.objects.filter(materia_prima_id=OuterRef("pk"))
        .order_by().values("materia_prima_id").annotate(total=Sum("cantidad")).values("total")
    )
    materiales = (
        MateriaPrima.objects.annotate(
            total_entradas=Sum("entradamateriaprima__cantidad", default=0),
            total_salidas=Coalesce(Subquery(salidas), Value(Decimal("0"))),
        )
        .annotate(disponible=F("total_entradas") - F("total_salidas"))
        .order_by("nombre")
    )
    return render(request, "inventario/resumen.html", {"materiales": materiales})


@login_required(login_url="admin:login")
@permission_required(
    ("inventario.view_materiaprima", "inventario.add_entradamateriaprima"),
    raise_exception=True,
)
def nueva_entrada(request):
    form = EntradaMateriaPrimaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("resumen_inventario")
    return render(request, "inventario/nueva_entrada.html", {"form": form})


@login_required(login_url="admin:login")
@permission_required(
    ("inventario.view_materiaprima", "inventario.add_salidamateriaprima"),
    raise_exception=True,
)
def nueva_salida(request):
    form = SalidaMateriaPrimaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            registrar_salida(form.cleaned_data["materia_prima"].pk, form.cleaned_data["cantidad"])
        except ValidationError as error:
            form.add_error(None, error)
        except MateriaPrima.DoesNotExist:
            form.add_error("materia_prima", "Ese material ya no está disponible.")
        else:
            return redirect("resumen_inventario")
    return render(request, "inventario/nueva_salida.html", {"form": form})


@login_required(login_url="ingresar")
@permission_required("inventario.view_balon", raise_exception=True)
def resumen_balones(request):
    salidas = (
        SalidaBalon.objects.filter(balon_id=OuterRef("pk"))
        .order_by().values("balon_id").annotate(total=Sum("cantidad")).values("total")
    )
    reservas = (
        ReservaBalon.objects.filter(balon_id=OuterRef("pk"), estado=ReservaBalon.Estado.ACTIVA)
        .order_by().values("balon_id").annotate(total=Sum("cantidad")).values("total")
    )
    balones = (
        Balon.objects.annotate(
            total_entradas=Sum("entradabalon__cantidad", default=0),
            total_salidas=Coalesce(Subquery(salidas), 0),
            reservados=Coalesce(Subquery(reservas), 0),
        )
        .annotate(en_bodega=F("total_entradas") - F("total_salidas"))
        .annotate(disponibles=F("en_bodega") - F("reservados"))
        .order_by("referencia", "talla", "color")
    )
    return render(request, "inventario/balones.html", {"balones": balones})


def _formulario_balon(request, clase_form, registrar, plantilla):
    form = clase_form(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            datos = form.cleaned_data.copy()
            balon = datos.pop("balon")
            registrar(balon.pk, **datos)
        except ValidationError as error:
            form.add_error(None, error)
        except Balon.DoesNotExist:
            form.add_error("balon", "Ese balón ya no está en el catálogo.")
        else:
            return redirect("resumen_balones")
    return render(request, plantilla, {"form": form})


@login_required(login_url="ingresar")
@permission_required(("inventario.view_balon", "inventario.add_salidabalon"), raise_exception=True)
def nueva_salida_balon(request):
    return _formulario_balon(request, SalidaBalonForm, registrar_salida_balon, "inventario/nueva_salida_balon.html")


@login_required(login_url="ingresar")
@permission_required(("inventario.view_balon", "inventario.add_reservabalon"), raise_exception=True)
def nueva_reserva_balon(request):
    return _formulario_balon(request, MovimientoBalonForm, registrar_reserva_balon, "inventario/nueva_reserva_balon.html")


@login_required(login_url="ingresar")
@permission_required(("inventario.view_balon", "inventario.view_reservabalon"), raise_exception=True)
def reservas_activas(request):
    reservas = (
        ReservaBalon.objects.filter(estado=ReservaBalon.Estado.ACTIVA)
        .select_related("balon").order_by("-fecha", "-pk")
    )
    return render(request, "inventario/reservas_activas.html", {"reservas": reservas})


def _cerrar_reserva(request, reserva_id, operacion, confirmacion):
    try:
        operacion(reserva_id)
    except ReservaBalon.DoesNotExist as error:
        raise Http404("La reserva no existe.") from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, confirmacion)
    return redirect("reservas_activas")


@login_required(login_url="ingresar")
@permission_required(
    ("inventario.view_balon", "inventario.view_reservabalon", "inventario.change_reservabalon"),
    raise_exception=True,
)
@require_POST
def cancelar_reserva(request, reserva_id):
    return _cerrar_reserva(
        request, reserva_id, cancelar_reserva_balon,
        "Reserva cancelada. Las unidades quedaron disponibles.",
    )


@login_required(login_url="ingresar")
@permission_required(
    (
        "inventario.view_balon", "inventario.view_reservabalon",
        "inventario.change_reservabalon", "inventario.add_salidabalon",
    ),
    raise_exception=True,
)
def despachar_reserva(request, reserva_id):
    reserva = get_object_or_404(
        ReservaBalon.objects.select_related("balon"), pk=reserva_id, estado=ReservaBalon.Estado.ACTIVA,
    )
    form = DestinoDespachoForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        return _cerrar_reserva(
            request, reserva_id,
            lambda pk: despachar_reserva_balon(pk, **form.cleaned_data),
            "Reserva despachada. La salida quedó registrada.",
        )
    return render(request, "inventario/nueva_salida_balon.html", {"form": form, "reserva": reserva})


@login_required(login_url="ingresar")
@permission_required(("inventario.view_balon", "inventario.view_salidabalon"), raise_exception=True)
def historial_despachos(request):
    salidas = SalidaBalon.objects.select_related("balon").order_by("-fecha", "-pk")
    return render(request, "inventario/despachos.html", {
        "salidas": Paginator(salidas, 20).get_page(request.GET.get("pagina")),
    })
