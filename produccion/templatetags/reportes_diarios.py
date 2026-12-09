from django import template
from django.urls import reverse

from produccion.reportes import puede_reportar

register = template.Library()


@register.simple_tag
def url_reporte_diario(usuario, etapa):
    if puede_reportar(usuario, etapa):
        return reverse("reportes:etapa", args=[etapa])
    return ""
