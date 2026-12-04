from decimal import Decimal

from django import forms

from .models import Balon, EntradaMateriaPrima, MateriaPrima, SalidaBalon


class SalidaMateriaPrimaForm(forms.Form):
    materia_prima = forms.ModelChoiceField(
        label="Materia prima",
        queryset=MateriaPrima.objects.order_by("nombre"),
    )
    cantidad = forms.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001"),
        help_text="Usa la unidad del material. Por ejemplo, kg para el caucho.",
    )


class EntradaMateriaPrimaForm(forms.ModelForm):
    cantidad = forms.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001"),
        help_text="Usa la unidad del material seleccionado.",
    )

    class Meta:
        model = EntradaMateriaPrima
        fields = ("materia_prima", "cantidad")


class MovimientoBalonForm(forms.Form):
    balon = forms.ModelChoiceField(
        label="Balón",
        queryset=Balon.objects.order_by("referencia", "talla", "color"),
    )
    cantidad = forms.IntegerField(min_value=1, max_value=2_147_483_647)


class DestinoDespachoForm(forms.Form):
    destino = forms.ChoiceField(choices=(("", "Selecciona un destino"), *SalidaBalon.Destino.choices))
    detalle_destino = forms.CharField(
        label="Referencia del destino (opcional)", max_length=150, required=False,
        help_text="Por ejemplo, nombre del almacén o número de pedido.",
    )


class SalidaBalonForm(MovimientoBalonForm, DestinoDespachoForm):
    field_order = ("balon", "cantidad", "destino", "detalle_destino")
