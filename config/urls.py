from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path, reverse_lazy
from produccion.enmasillado import (
    registrar_enmasillado, registrar_enmasillado_independiente, seguimiento_enmasillado,
)
from .views import *


urlpatterns = [
    path("admin/", admin.site.urls),
    path("inventario/", include("inventario.urls")),
    path(
        "ingresar/",
        LoginView.as_view(
            template_name="panel/ingresar.html",
            next_page=reverse_lazy("inicio"),
        ),
        name="ingresar",
    ),
    path("salir/", LogoutView.as_view(next_page=reverse_lazy("ingresar")), name="salir"),
    path("", inicio, name="inicio"),
    path("alistamiento/", include("produccion.alistamiento")),
    path("enrollado/", include("produccion.enrollado")),
    path("rematada/", include("produccion.rematada")),
    path("agua-latex/", include("produccion.agua_latex")),
    path("enmasillado/", registrar_enmasillado, name="registrar_enmasillado"),
    path("enmasillado/independiente/", registrar_enmasillado_independiente, name="registrar_enmasillado_independiente"),
    path("reportes/", include("produccion.reportes")),
    path("refrescado/", include("produccion.refrescado")),
    path("impresion/", include("produccion.impresion")),
    path("corte/", include("produccion.corte")),
    path("repujado/", include("produccion.repujado")),
    path("vulcanizado/", include("produccion.vulcanizado")),
    path("bodega/", include("produccion.bodega")),
    path("ordenes/", include("produccion.ordenes")),
    path("administracion/", include("config.administracion")),
    path("enmasillado/seguimiento/", seguimiento_enmasillado, name="seguimiento_enmasillado"),
]
