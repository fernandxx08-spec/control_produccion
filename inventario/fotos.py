from pathlib import PurePosixPath
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, Http404
from django.urls import reverse
from django.utils.deconstruct import deconstructible
from django.utils.functional import cached_property


EXTENSIONES_FOTO = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
TIPOS_FOTO = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class CampoFotoBalon(forms.ImageField):
    def widget_attrs(self, widget):
        attrs = super().widget_attrs(widget)
        attrs["accept"] = "image/jpeg,image/png,image/webp"
        return attrs

    def to_python(self, data):
        if getattr(data, "size", 0) > 5 * 1024 * 1024:
            raise forms.ValidationError("La imagen debe pesar máximo 5 MB.")

        foto = super().to_python(data)
        if foto is None:
            return None

        extension = PurePosixPath(foto.name).suffix.lower()
        if EXTENSIONES_FOTO.get(extension) != foto.image.format:
            raise forms.ValidationError("Sube una imagen JPG, PNG o WebP con su extensión correcta.")
        if foto.image.width * foto.image.height > 24_000_000:
            raise forms.ValidationError("La imagen puede tener hasta 24 megapíxeles.")
        return foto


@deconstructible
class AlmacenFotosBalon(FileSystemStorage):
    @cached_property
    def base_location(self):
        return settings.MEDIA_ROOT or settings.BASE_DIR / "media"

    def url(self, name):
        return reverse("foto_balon", kwargs={"archivo": PurePosixPath(name).name})


def nombre_foto_balon(instancia, nombre):
    extension = PurePosixPath(nombre).suffix.lower()
    return f"referencias_balones/{uuid4().hex}{extension}"


@login_required(login_url="ingresar")
def foto_balon(request, archivo):
    from produccion.models import OrdenProduccion

    from .models import Balon

    usuario = request.user
    puede_ver_ordenes = (
        usuario.has_perm("produccion.add_ordenproduccion")
        or usuario.has_perm("produccion.view_ordenproduccion")
    )
    if not (
        puede_ver_ordenes
        or usuario.has_perm("inventario.view_balon")
        or usuario.has_perm("inventario.change_balon")
    ):
        raise PermissionDenied

    formato = EXTENSIONES_FOTO.get(PurePosixPath(archivo).suffix.lower())
    if formato is None:
        raise Http404

    nombre = f"referencias_balones/{archivo}"
    balon = Balon.objects.only("foto").filter(foto=nombre).first()
    if balon:
        foto = balon.foto
    elif puede_ver_ordenes:
        orden = OrdenProduccion.objects.only("foto_orden").filter(foto_orden=nombre).first()
        if orden is None:
            raise Http404
        foto = orden.foto_orden
    else:
        raise Http404

    try:
        archivo_foto = foto.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error

    respuesta = FileResponse(archivo_foto, content_type=TIPOS_FOTO[formato])
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, no-cache"
    return respuesta
