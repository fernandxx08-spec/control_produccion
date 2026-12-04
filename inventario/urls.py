from django.urls import path

from . import views
from .fotos import foto_balon


urlpatterns = [
    path("", views.resumen_inventario, name="resumen_inventario"),
    path("entradas/nueva/", views.nueva_entrada, name="nueva_entrada"),
    path("salidas/nueva/", views.nueva_salida, name="nueva_salida"),
    path("balones/", views.resumen_balones, name="resumen_balones"),
    path("balones/fotos/<str:archivo>/", foto_balon, name="foto_balon"),
    path("balones/salidas/", views.historial_despachos, name="historial_despachos"),
    path("balones/salidas/nueva/", views.nueva_salida_balon, name="nueva_salida_balon"),
    path("balones/reservas/nueva/", views.nueva_reserva_balon, name="nueva_reserva_balon"),
    path("balones/reservas/", views.reservas_activas, name="reservas_activas"),
    path("balones/reservas/<int:reserva_id>/cancelar/", views.cancelar_reserva, name="cancelar_reserva"),
    path("balones/reservas/<int:reserva_id>/despachar/", views.despachar_reserva, name="despachar_reserva"),
]
