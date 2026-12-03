from django import forms
from django.contrib import admin

from .fotos import CampoFotoBalon
from .models import Balon, EntradaBalon, EntradaMateriaPrima, MateriaPrima


admin.site.register(MateriaPrima)


@admin.register(EntradaMateriaPrima)
class EntradaMateriaPrimaAdmin(admin.ModelAdmin):
    list_display = ("materia_prima", "cantidad", "fecha")
    list_filter = ("materia_prima",)
    ordering = ("-fecha",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class BalonAdminForm(forms.ModelForm):
    foto = CampoFotoBalon(
        label="Foto de referencia",
        required=False,
        help_text="JPG, PNG o WebP de máximo 5 MB.",
    )

    class Meta:
        model = Balon
        fields = "__all__"


@admin.register(Balon)
class BalonAdmin(admin.ModelAdmin):
    form = BalonAdminForm
    list_display = ("referencia", "tipo", "talla", "color")
    search_fields = ("referencia",)
    list_filter = ("tipo", "talla", "color")


@admin.register(EntradaBalon)
class EntradaBalonAdmin(admin.ModelAdmin):
    list_display = ("balon", "cantidad", "fecha")
    ordering = ("-fecha",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
