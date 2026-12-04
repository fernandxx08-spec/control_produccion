from django.db import models

from .fotos import AlmacenFotosBalon, nombre_foto_balon


class MateriaPrima(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    unidad_medida = models.CharField(max_length=20)
    stock_minimo = models.DecimalField(
        "stock mínimo", max_digits=12, decimal_places=3, default=0,
    )

    class Meta:
        verbose_name = "materia prima"
        verbose_name_plural = "materias primas"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock_minimo__gte=0),
                name="inventario_materia_prima_minimo_no_negativo",
            ),
        ]

    def __str__(self):
        return self.nombre


class EntradaMateriaPrima(models.Model):
    materia_prima = models.ForeignKey(
        MateriaPrima, on_delete=models.PROTECT, verbose_name="materia prima",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=3)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "entrada de materia prima"
        verbose_name_plural = "entradas de materias primas"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="inventario_entrada_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.materia_prima}: {self.cantidad} {self.materia_prima.unidad_medida}"


class SalidaMateriaPrima(models.Model):
    materia_prima = models.ForeignKey(
        MateriaPrima, on_delete=models.PROTECT, verbose_name="materia prima",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=3)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "salida de materia prima"
        verbose_name_plural = "salidas de materias primas"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="inventario_salida_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.materia_prima}: {self.cantidad} {self.materia_prima.unidad_medida}"


class Balon(models.Model):
    referencia = models.CharField(max_length=50)
    tipo = models.CharField(max_length=50)
    talla = models.CharField(max_length=20)
    color = models.CharField(max_length=50)
    foto = models.ImageField(
        "foto de referencia",
        upload_to=nombre_foto_balon,
        storage=AlmacenFotosBalon(),
        blank=True,
        help_text="JPG, PNG o WebP de máximo 5 MB.",
    )

    class Meta:
        verbose_name = "balón"
        verbose_name_plural = "balones"
        constraints = [
            models.UniqueConstraint(
                fields=["referencia", "talla", "color"],
                name="inventario_balon_referencia_talla_color_unicos",
            ),
        ]

    def __str__(self):
        return f"{self.referencia} · talla {self.talla} · {self.color}"


class EntradaBalon(models.Model):
    balon = models.ForeignKey(Balon, on_delete=models.PROTECT, verbose_name="balón")
    cantidad = models.PositiveIntegerField()
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "entrada de balones"
        verbose_name_plural = "entradas de balones"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="inventario_entrada_balon_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.balon} · {self.cantidad} unidades"


class SalidaBalon(models.Model):
    class Destino(models.TextChoices):
        ALMACEN = "almacen", "Almacén"
        PEDIDO = "pedido", "Pedido"
        OTRO = "otro", "Otro destino"

    destino = models.CharField(max_length=12, choices=Destino.choices, blank=True)
    detalle_destino = models.CharField("referencia del destino", max_length=150, blank=True)
    balon = models.ForeignKey(Balon, on_delete=models.PROTECT, verbose_name="balón")
    cantidad = models.PositiveIntegerField()
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "salida de balones"
        verbose_name_plural = "salidas de balones"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="inventario_salida_balon_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.balon} · {self.cantidad} unidades"


class ReservaBalon(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = "activa", "Activa"
        CANCELADA = "cancelada", "Cancelada"
        DESPACHADA = "despachada", "Despachada"

    balon = models.ForeignKey(Balon, on_delete=models.PROTECT, verbose_name="balón")
    cantidad = models.PositiveIntegerField()
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVA)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "reserva de balones"
        verbose_name_plural = "reservas de balones"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="inventario_reserva_balon_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.balon} · {self.cantidad} unidades · {self.get_estado_display()}"
