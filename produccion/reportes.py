from collections import defaultdict
from io import BytesIO
from xml.sax.saxutils import escape

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect
from django.urls import path, reverse
from django.utils.timezone import localdate
from django.views.decorators.http import require_safe
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .models import ReporteDiario


PERMISOS_ETAPA = {
    "enrollado": ("produccion.add_entregaenrollado",),
    "rematada": ("produccion.add_registrorematada",),
    "agua-latex": ("produccion.add_recepcionagualatex", "produccion.add_entregaagualatex"),
    "enmasillado": ("produccion.add_registroenmasillado",),
    "refrescado": ("produccion.add_recepcionrefrescado", "produccion.add_registrorefrescado"),
    "impresion": ("produccion.add_registroimpresion",),
    "corte": ("produccion.add_registrocorteimpresion",),
    "repujado": ("produccion.add_registrorepujado",),
    "armado": ("produccion.add_asignacionarmado", "produccion.add_recepcionarmado"),
    "vulcanizado": ("produccion.add_registrovulcanizada",),
    "bodega": ("produccion.add_ingresobodegaproduccion", "inventario.add_salidabalon"),
}


def puede_reportar(usuario, etapa):
    return any(usuario.has_perm(permiso) for permiso in PERMISOS_ETAPA.get(etapa, ()))


def _comprobar_etapa(usuario, etapa):
    if etapa not in ReporteDiario.Etapa.values:
        raise Http404
    if not puede_reportar(usuario, etapa):
        raise PermissionDenied


def _comprobar_admin(usuario):
    if not (usuario.is_staff and usuario.is_superuser):
        raise PermissionDenied


class FechaReporteForm(forms.Form):
    fecha = forms.DateField(widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > localdate():
            raise forms.ValidationError("Elige hoy o un día anterior.")
        return fecha


class ReporteDiarioForm(forms.Form):
    detalle = forms.CharField(
        label="Trabajo realizado",
        max_length=3000,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Incluye las cantidades, los diseños o lotes trabajados y las novedades del día.",
    )


def _fecha_seleccionada(request):
    seleccion = FechaReporteForm(request.GET if "fecha" in request.GET else None, initial={"fecha": localdate()})
    if not seleccion.is_bound:
        return seleccion, localdate()
    if seleccion.is_valid():
        return seleccion, seleccion.cleaned_data["fecha"]
    return seleccion, None


@login_required(login_url="ingresar")
def etapa(request, etapa):
    _comprobar_etapa(request.user, etapa)
    seleccion, fecha = _fecha_seleccionada(request)
    reporte = ReporteDiario.objects.filter(autor=request.user, etapa=etapa, fecha=fecha).first() if fecha else None
    formulario = ReporteDiarioForm(
        request.POST if request.method == "POST" else None,
        initial={"detalle": reporte.detalle if reporte else ""},
    )
    if request.method == "POST" and fecha and formulario.is_valid():
        ReporteDiario.objects.update_or_create(
            autor=request.user, etapa=etapa, fecha=fecha,
            defaults={"detalle": formulario.cleaned_data["detalle"]},
        )
        messages.success(request, "Guardaste el reporte diario. Ya está disponible para Administración.")
        return redirect(f"{reverse('reportes:etapa', args=[etapa])}?fecha={fecha.isoformat()}")

    return render(request, "panel/reporte_etapa.html", {
        "etapa": etapa, "nombre_etapa": ReporteDiario.Etapa(etapa).label,
        "seleccion": seleccion, "fecha": fecha, "formulario": formulario,
        "reporte": reporte,
    })


@login_required(login_url="ingresar")
@require_safe
def diario(request):
    _comprobar_admin(request.user)
    seleccion, fecha = _fecha_seleccionada(request)
    reportes = ReporteDiario.objects.select_related("autor").filter(fecha=fecha) if fecha else []
    return render(request, "panel/reportes_diarios.html", {
        "seleccion": seleccion, "fecha": fecha, "reportes": reportes,
    })


def _exportar(fecha, reportes, etapa=None):
    archivo = BytesIO()
    estilos = getSampleStyleSheet()
    estilos["Title"].textColor = colors.HexColor("#132d40")
    estilos["Heading2"].textColor = colors.HexColor("#086653")
    estilos["BodyText"].spaceAfter = 8
    titulo = f"Reporte diario · {ReporteDiario.Etapa(etapa).label}" if etapa else "Reportes diarios de producción"
    contenido = [
        Paragraph(escape(titulo), estilos["Title"]),
        Paragraph(fecha.strftime("%d/%m/%Y"), estilos["BodyText"]),
        Spacer(1, 10),
    ]
    por_etapa = defaultdict(list)
    for reporte in reportes:
        por_etapa[reporte.etapa].append(reporte)
    for codigo, nombre in ReporteDiario.Etapa.choices:
        if codigo not in por_etapa:
            continue
        contenido.append(Paragraph(escape(nombre), estilos["Heading2"]))
        for reporte in por_etapa[codigo]:
            autor = reporte.autor.get_full_name() or reporte.autor.get_username()
            contenido.append(Paragraph(escape(autor), estilos["Heading3"]))
            contenido.append(Paragraph(escape(reporte.detalle).replace("\n", "<br/>"), estilos["BodyText"]))

    SimpleDocTemplate(archivo, pagesize=A4, title=titulo).build(contenido)
    archivo.seek(0)
    sufijo = f"-{etapa}" if etapa else ""
    return FileResponse(archivo, as_attachment=True, filename=f"reportes-{fecha.isoformat()}{sufijo}.pdf")


@login_required(login_url="ingresar")
@require_safe
def pdf_diario(request):
    _comprobar_admin(request.user)
    _, fecha = _fecha_seleccionada(request)
    if fecha is None:
        raise Http404("Fecha inválida.")
    reportes = list(ReporteDiario.objects.filter(fecha=fecha).select_related("autor"))
    if not reportes:
        raise Http404("Todavía no hay reportes para ese día.")
    return _exportar(fecha, reportes)


@login_required(login_url="ingresar")
@require_safe
def pdf_etapa(request, etapa):
    _comprobar_etapa(request.user, etapa)
    _, fecha = _fecha_seleccionada(request)
    if fecha is None:
        raise Http404("Fecha inválida.")
    reportes = list(ReporteDiario.objects.filter(
        fecha=fecha, autor=request.user, etapa=etapa,
    ).select_related("autor"))
    if not reportes:
        raise Http404("Todavía no has guardado el reporte de ese día.")
    return _exportar(fecha, reportes, etapa)


app_name = "reportes"
urlpatterns = [
    path("", diario, name="diario"),
    path("pdf/", pdf_diario, name="pdf_diario"),
    path("<slug:etapa>/", etapa, name="etapa"),
    path("<slug:etapa>/pdf/", pdf_etapa, name="pdf_etapa"),
]
