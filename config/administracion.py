from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import render
from django.urls import path
from django.views.decorators.cache import never_cache


def _render_lista(request, titulo, pantalla, busqueda, registros):
    return render(request, "panel/administracion.html", {
        "titulo": titulo,
        "pantalla": pantalla,
        "busqueda": busqueda,
        "filas": Paginator(registros, 20).get_page(request.GET.get("pagina")),
    })


@never_cache
@login_required(login_url="ingresar")
@permission_required("auth.view_user", raise_exception=True)
def usuarios(request):
    if not request.user.is_staff:
        raise PermissionDenied

    busqueda = request.GET.get("q", "").strip()
    cuentas = get_user_model().objects.prefetch_related("groups", "user_permissions")

    if busqueda:
        cuentas = cuentas.filter(
            Q(username__icontains=busqueda)
            | Q(first_name__icontains=busqueda)
            | Q(last_name__icontains=busqueda)
            | Q(groups__name__icontains=busqueda)
        ).distinct()

    return _render_lista(
        request, "Usuarios", "usuarios", busqueda, cuentas.order_by("username", "pk"),
    )


@never_cache
@login_required(login_url="ingresar")
@permission_required("auth.view_group", raise_exception=True)
def grupos(request):
    if not request.user.is_staff:
        raise PermissionDenied

    busqueda = request.GET.get("q", "").strip()
    permisos = Permission.objects.order_by("content_type__app_label", "codename")
    registros = Group.objects.prefetch_related(Prefetch("permissions", queryset=permisos))

    if busqueda:
        registros = registros.filter(name__icontains=busqueda)

    return _render_lista(
        request, "Grupos y permisos", "grupos", busqueda, registros.order_by("name", "pk"),
    )


app_name = "administracion"

urlpatterns = [
    path("usuarios/", usuarios, name="usuarios"),
    path("grupos/", grupos, name="grupos"),
]