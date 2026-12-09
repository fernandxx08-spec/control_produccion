from django.conf import settings
from django.db import models
from django.utils import timezone
from inventario.fotos import AlmacenFotosBalon, nombre_foto_balon
from inventario.models import Balon
from django.core.validators import MinValueValidator
from .bombas import MATERIALES, MEDIDAS

class OrdenProduccion(models.Model):
    numero=  models.CharField("numero de orden", max_length=50, unique=True )
    pedido = models.CharField(max_length=100, blank=True)
    balon = models.ForeignKey(
        Balon, on_delete=models.PROTECT, verbose_name="balón del catálogo",
        null=True, blank=True,
    )
    referencia_escrita = models.CharField("referencia del balón a fabricar", max_length=150, blank=True)
    foto_orden = models.ImageField(
        "foto de la orden", upload_to=nombre_foto_balon,
        storage=AlmacenFotosBalon(), blank=True,
    )
    cantidad_programada = models.PositiveIntegerField()
    fecha = models.DateField(default=timezone.localdate)
    
    class Meta:
        verbose_name = "orden de produccion"
        verbose_name_plural ="ordenes de prodcuccion"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad_programada__gt=0),
                name="produccion_orden_cantidad_positiva",
            ),
            models.CheckConstraint(
                condition=models.Q(balon__isnull=False) | ~models.Q(referencia_escrita=""),
                name="produccion_orden_con_referencia",
            ),
        ]
    @property
    def referencia_visible(self):
        return self.referencia_escrita or str(self.balon)

    @property
    def foto_visible(self):
        return self.foto_orden or (self.balon.foto if self.balon_id else None)

    def __str__(self):
        return f"{self.numero} . {self.referencia_visible}"
    

class EntregaEnrollado(models.Model):
    class Calidad(models.TextChoices):
        SEMIPROFESIONAL = "semiprofesional", "Semiprofesional"
        PROFESIONAL = "profesional", "Profesional"
        INTERMEDIA = "intermedia", "Intermedia"
        ECONOMICA = "economica", "Económica"

    calidad = models.CharField(
        "calidad", max_length=20, choices=Calidad.choices, blank=True,
    )
    orden = models.ForeignKey(
        OrdenProduccion,
        on_delete=models.PROTECT,
        related_name="entregas_enrollado",
        null=True,
        blank=True,
    )
    fecha = models.DateField(default=timezone.localdate)
    tipo_proceso = models.CharField("tipo de proceso", max_length=120)
    enrollado_por = models.CharField("enrollado por", max_length=120)
    tamano_bomba = models.CharField("tamaño de la bomba", max_length=120)
    medida = models.CharField(max_length=50)
    tipo_neumatico = models.CharField("tipo de neumatico", max_length=120) 
    cantidad = models.PositiveIntegerField("cantidad enrollada")
    tamano_planilla = models.CharField("tamaño de la bomba", max_length=120, blank=True)
    neumatico_planilla = models.CharField("tipo de neumático", max_length=120, blank=True)
    firma_responsable = models.CharField("firma del responsable", max_length=120, blank=True)
    
    class Meta:
        verbose_name = "entrega de Enrollado"
        verbose_name_plural = "entregas de Enrollado"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_enrollado_cantidad_positiva",
            ),
            models.CheckConstraint(
                condition=models.Q(orden__isnull=False) | models.Q(
                    tamano_bomba__in=tuple(valor for valor, _ in MEDIDAS),
                    tipo_neumatico__in=tuple(valor for valor, _ in MATERIALES),
                ),
                name="produccion_lote_medida_material_validos",
            ),
        ]

    @property
    def codigo_lote(self):
        return f"LB-{self.pk:05d}" if self.pk else "Lote de bombas"

    @property
    def etiqueta_origen(self):
        return self.orden.numero if self.orden_id else self.codigo_lote

    def __str__(self):
        return (
            f"{self.etiqueta_origen} · {self.enrollado_por} · "
            f"N.º {self.tamano_bomba} · {self.tipo_neumatico} · {self.cantidad} enrolladas"
        )
    
    
class RegistroRematada(models.Model):
    entrega = models.ForeignKey(
        EntregaEnrollado,
        on_delete=models.PROTECT,
        related_name="registros_rematada",
        verbose_name="entrega de Enrollado",
    )
    fecha = models.DateField(default=timezone.localdate)
    cantidad_recibida = models.PositiveIntegerField(
        "cantidad recibida",
        help_text="Si terminas bombas que ya habías recibido, ingresa 0 en esta casilla.",
    )
    cantidad_total = models.PositiveIntegerField("cantidad total enviada a Agua látex")

    class Meta:
        verbose_name = "registro de Rematada"
        verbose_name_plural = "registros de Rematada"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad_recibida__gt=0) | models.Q(cantidad_total__gt=0),
                name="produccion_rematada_con_movimiento",
            ),
        ]

    def __str__(self):
        return (
            f"{self.entrega.etiqueta_origen} · {self.entrega.enrollado_por} · "
            f"{self.fecha:%d/%m/%Y} · {self.cantidad_total} enviadas"
        )


class RecepcionAguaLatex(models.Model):
    entrega = models.ForeignKey(
        EntregaEnrollado,
        on_delete=models.PROTECT,
        related_name="recepciones_agua_latex",
        verbose_name="entrega de Enrollado",
    )
    rematada = models.ForeignKey(
        RegistroRematada,
        on_delete=models.PROTECT,
        related_name="recepciones_agua_latex",
        verbose_name="registro de Rematada",
        null=True,
        blank=True,
    )
    fecha = models.DateField(default=timezone.localdate)
    calidad = models.CharField(max_length=60)
    cantidad = models.PositiveIntegerField("cantidad recibida")

    class Meta:
        verbose_name = "recepción de Agua látex"
        verbose_name_plural = "recepciones de Agua látex"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_agua_latex_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.entrega.etiqueta_origen} · {self.cantidad} unidades recibidas"
    
class EntregaAguaLatex(models.Model):
    recepcion = models.ForeignKey(
        RecepcionAguaLatex,
        on_delete=models.PROTECT,
        related_name="entregas_enmasillado",
        verbose_name="recepción de Agua látex",
    )
    fecha = models.DateField(default=timezone.localdate)
    cantidad = models.PositiveIntegerField("cantidad enviada a Enmasillado")

    class Meta:
        verbose_name = "entrega de Agua látex"
        verbose_name_plural = "entregas de Agua látex"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_entrega_agua_latex_cantidad_positiva",
            ),
        ]

    def __str__(self):
        return f"{self.recepcion.entrega.etiqueta_origen} · {self.cantidad} a Enmasillado"
    
class RegistroEnmasillado(models.Model):
    entrega = models.ForeignKey(
        EntregaAguaLatex,
        on_delete=models.PROTECT,
        related_name="registros_enmasillado",
        verbose_name="entrega de Agua látex",
    )
    fecha = models.DateField(default=timezone.localdate)
    tamano = models.CharField("tamaño", max_length=30)
    circunferencia = models.CharField(max_length=30)
    masilla = models.CharField(max_length=80)
    capas = models.PositiveSmallIntegerField()
    cantidad = models.PositiveIntegerField("cantidad enmasillada")
    calidad = models.CharField(max_length=60, blank=True)
    latex = models.CharField("látex", max_length=80, blank=True)
    responsable = models.CharField(max_length=100, blank=True)
    observaciones = models.TextField(blank=True)

    class Meta:
        verbose_name = "registro de Enmasillado"
        verbose_name_plural = "registros de Enmasillado"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_enmasillado_cantidad_positiva",
            ),
        ]

    def __str__(self):
        origen = self.entrega.recepcion.entrega.etiqueta_origen
        return f"{origen} · {self.cantidad} unidades enmasilladas"
    
    

class ReservaRefrescado(models.Model):
    fecha = models.DateField("fecha de registro", default=timezone.localdate)
    tamano_bomba = models.CharField("tamaño de la bomba", max_length=120, choices=MEDIDAS)
    medida = models.CharField(max_length=50, blank=True)
    tipo_neumatico = models.CharField("tipo de neumático", max_length=120, choices=MATERIALES)
    cantidad = models.PositiveIntegerField("bombas enmasilladas en reserva")

    class Meta:
        verbose_name = "reserva de bombas enmasilladas"
        verbose_name_plural = "reservas de bombas enmasilladas"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_reserva_refrescado_positiva",
            ),
        ]

    @property
    def etiqueta_origen(self):
        return f"RV-{self.pk:05d}" if self.pk else "Reserva"

    def __str__(self):
        return f"{self.etiqueta_origen} · {self.get_tamano_bomba_display()} · {self.get_tipo_neumatico_display()}"


class EnmasilladoIndependiente(models.Model):
    reserva = models.OneToOneField(
        ReservaRefrescado, on_delete=models.PROTECT, related_name="enmasillado_independiente",
    )
    referencia = models.CharField(max_length=120, blank=True)
    calidad = models.CharField(max_length=20, choices=EntregaEnrollado.Calidad.choices)
    masilla = models.CharField(max_length=80)
    capas = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    responsable = models.CharField(max_length=100)
    observaciones = models.TextField(blank=True)

    def __str__(self):
        return self.referencia or self.reserva.etiqueta_origen


class RecepcionRefrescado(models.Model):
    enmasillado = models.ForeignKey(
        RegistroEnmasillado,
        on_delete=models.PROTECT,
        related_name="recepciones_refrescado",
        verbose_name="registro de Enmasillado",
        null=True,
        blank=True,
    )
    reserva = models.ForeignKey(
        ReservaRefrescado,
        on_delete=models.PROTECT,
        related_name="recepciones_refrescado",
        null=True,
        blank=True,
    )
    fecha = models.DateField("fecha de recepción", default=timezone.localdate)
    tamano_bomba = models.CharField(
        "tamaño de la bomba", max_length=120, help_text="Puedes ingresar un tamaño como PON, POG o 7."
    )
    tipo_neumatico = models.CharField("tipo de neumático", max_length=120)
    cantidad = models.PositiveIntegerField("cantidad recibida de Enmasillado")

    class Meta:
        verbose_name = "recepción de Refrescado"
        verbose_name_plural = "recepciones de Refrescado"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(enmasillado__isnull=False, reserva__isnull=True)
                    | models.Q(enmasillado__isnull=True, reserva__isnull=False)
                ),
                name="produccion_refrescado_un_origen",
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_refrescado_recibido_positivo",
            ),
        ]

    @property
    def calidad_lote(self):
        if self.enmasillado_id:
            registro = self.enmasillado
            return registro.calidad or registro.entrega.recepcion.calidad
        independiente = getattr(self.reserva, "enmasillado_independiente", None)
        return independiente.get_calidad_display() if independiente else ""

    @property
    def lote_bombas(self):
        if self.reserva_id:
            return self.reserva
        return self.enmasillado.entrega.recepcion.entrega

    def __str__(self):
        return (
            f"{self.lote_bombas.etiqueta_origen} · {self.fecha:%d/%m/%Y} · "
            f"{self.tamano_bomba} · {self.cantidad} recibidas"
        )


class RegistroRefrescado(models.Model):
    recepcion = models.ForeignKey(
        RecepcionRefrescado,
        on_delete=models.PROTECT,
        related_name="registros_refrescado",
        verbose_name="recepción de Refrescado",
    )
    fecha = models.DateField(default=timezone.localdate)
    encargado_por = models.CharField("encargado por", max_length=120)
    cantidad = models.PositiveIntegerField("cantidad terminada en el día")

    class Meta:
        verbose_name = "registro de Refrescado"
        verbose_name_plural = "registros de Refrescado"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_refrescado_terminado_positivo",
            ),
        ]

    @property
    def orden(self):
        return None if self.recepcion.reserva_id else self.recepcion.lote_bombas.orden

    def __str__(self):
        return (
            f"{self.recepcion.lote_bombas.etiqueta_origen} · {self.fecha:%d/%m/%Y} · "
            f"medida {self.recepcion.tamano_bomba} · {self.recepcion.tipo_neumatico} · "
            f"{self.cantidad} terminadas"
        )


class RegistroImpresion(models.Model):
    orden = models.ForeignKey(
        OrdenProduccion,
        on_delete=models.PROTECT,
        related_name="registros_impresion",
    )
    fecha = models.DateField(default=timezone.localdate)
    tipo_material = models.CharField("tipo de material", max_length=80)
    diseno = models.CharField("diseño", max_length=100)
    tamano = models.CharField("tamaño", max_length=30)
    rollo = models.CharField("identificación del rollo", max_length=60, blank=True)
    cantidad_impresiones = models.PositiveIntegerField("cantidad de impresiones")
    balones_previstos = models.PositiveIntegerField("balones previstos para el corte")
    responsable = models.CharField(max_length=100)

    class Meta:
        verbose_name = "registro de Impresión"
        verbose_name_plural = "registros de Impresión"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    cantidad_impresiones__gt=0,
                    balones_previstos__gt=0,
                ),
                name="produccion_impresion_cantidades_positivas",
            ),
        ]

    def __str__(self):
        return f"{self.orden.numero} · {self.diseno}"
    
class RegistroCorteImpresion(models.Model):
    impresion= models.OneToOneField(
        RegistroImpresion,
        on_delete=models.PROTECT,
        related_name="corte",
        verbose_name="impresion",
    )
    fecha = models.DateField(default=timezone.localdate)
    balones_obtenidos= models.PositiveIntegerField("balones obtenidos")
    
    class Meta:
        verbose_name = "resultado del corte"
        verbose_name_plural = "resultados del corte"
    
    def __str__(self):
        return f"{self.impresion} · {self.balones_obtenidos} balones obtenidos"
    
class RegistroRepujado(models.Model):
    corte = models.ForeignKey(
        RegistroCorteImpresion,
        on_delete=models.PROTECT,
        related_name="registros_repujado",
        verbose_name="resultado del corte",
        null=True,
        blank=True,
    )
    referencia_balon = models.CharField("referencia del balón", max_length=150, blank=True)
    tamano_balon = models.CharField("tamaño del balón", max_length=30, blank=True)
    tipo_material = models.CharField("tipo de material", max_length=80, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    responsable = models.CharField(max_length=100)
    cantidad_bajada = models.PositiveIntegerField("cantidad de bajada", default=0, editable=False)
    modelo = models.CharField("modelo del balón", max_length=100, blank=True)
    piezas_por_balon = models.PositiveSmallIntegerField(
        "piezas por balón", blank=True, null=True, validators=[MinValueValidator(1)],
    )
    cantidad_rebajada_clicset = models.PositiveIntegerField(
        "cantidad repujada Clicset", default=0, blank=True,
    )
    cantidad_rebajada_reborde = models.PositiveIntegerField(
        "cantidad repujada de reborde", default=0, blank=True,
    )
    cantidad = models.PositiveIntegerField("balones repujados", default=0, blank=True)

    class Meta:
        verbose_name = "registro de Repujado"
        verbose_name_plural = "registros de Repujado"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(cantidad__gt=0)
                    | models.Q(cantidad_rebajada_clicset__gt=0)
                    | models.Q(cantidad_rebajada_reborde__gt=0)
                ),
                name="produccion_repujado_con_trabajo",
            ),
        ]

    def __str__(self):
        referencia = self.referencia_balon
        if not referencia:
            if self.corte_id:
                orden = self.corte.impresion.orden
                referencia = orden.referencia_escrita or orden.balon.referencia
            else:
                referencia = "Repujado"
        return f"{referencia} · {self.cantidad} balones repujados"


class Trabajador(models.Model):
    class Tipo(models.TextChoices):
        INTERNO = "interno", "interno"
        EXTERNO = "externo", "Externo"
        
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=120, choices=Tipo.choices)
    
    class Meta:
        verbose_name = "trabajador"
        verbose_name_plural ="trabajadores"
        
    def __str__(self):
        return f"{self.nombre} · {self.get_tipo_display()}"
    
    

    
class AsignacionArmado(models.Model):
    repujado = models.ForeignKey(
        RegistroRepujado,
        on_delete=models.PROTECT,
        related_name="asignaciones_armado",
        verbose_name="registro de Repujado",
        null=True,
        blank=True,
    )
    refrescado = models.ForeignKey(
        RegistroRefrescado,
        on_delete=models.PROTECT,
        related_name="asignaciones_armado",
        verbose_name="registro de Refrescado",
        null=True,
        blank=True,
    )
    balon_destino = models.ForeignKey(
        Balon, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name="referencia del balón a armar",
    )
    orden_pedido = models.ForeignKey(
        OrdenProduccion, on_delete=models.PROTECT, null=True, blank=True,
        related_name="asignaciones_pedido", verbose_name="orden de producción (opcional)",
        help_text="Déjala vacía cuando el trabajo sea para surtir el almacén.",
    )
    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.PROTECT,
        verbose_name="armador",
    )
    fecha = models.DateField(
        "fecha de entrega del material",
        default=timezone.localdate,
    )
    calidad = models.CharField(max_length=60)
    tipo_material = models.CharField("tipo de material", max_length=80, blank=True)
    material_entregado = models.TextField()
    cantidad_asignada = models.PositiveIntegerField("bombas entregadas para armado")

    class Meta:
        verbose_name = "asignación de armado"
        verbose_name_plural = "asignaciones de armado"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad_asignada__gt=0),
                name="produccion_armado_cantidad_positiva",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(refrescado__isnull=False, repujado__isnull=True)
                    | models.Q(refrescado__isnull=True, repujado__isnull=False)
                ),
                name="produccion_armado_un_origen",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(balon_destino__isnull=True, orden_pedido__isnull=True)
                    | models.Q(balon_destino__isnull=False, refrescado__isnull=False)
                ),
                name="produccion_armado_destino_refrescado",
            ),
        ]

    @property
    def orden(self):
        if self.balon_destino_id:
            return self.orden_pedido
        if self.refrescado_id:
            return self.refrescado.orden
        return self.repujado.corte.impresion.orden

    @property
    def balon(self):
        return self.balon_destino if self.balon_destino_id else self.orden.balon

    @property
    def etiqueta_destino(self):
        orden = self.orden
        return orden.numero if orden else str(self.balon)

    def __str__(self):
        return f"{self.etiqueta_destino} · {self.trabajador.nombre} · {self.cantidad_asignada} encargados"


class RecepcionArmado(models.Model):
    asignacion = models.ForeignKey(
        AsignacionArmado,
        on_delete=models.PROTECT,
        related_name="recepciones_armado",
        verbose_name="asignación de armado",
    )
    fecha = models.DateField("fecha de recepción", default=timezone.localdate)
    cantidad = models.PositiveIntegerField("balones aprobados")
    cantidad_devuelta = models.PositiveIntegerField(
        "devoluciones por mal armado",
        default=0,
        blank=True,
    )

    class Meta:
        verbose_name = "recepción de armado"
        verbose_name_plural = "recepciones de armado"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0) | models.Q(cantidad_devuelta__gt=0),
                name="produccion_recepcion_armado_con_unidades",
            ),
        ]

    def __str__(self):
        return f"{self.asignacion} · {self.cantidad} aprobados"

class RegistroVulcanizada(models.Model):
    recepcion = models.ForeignKey(
        RecepcionArmado,
        on_delete=models.PROTECT,
        related_name="registros_vulcanizada",
        verbose_name="recepción de armado",
    )
    fecha = models.DateField(default=timezone.localdate)
    calidad = models.CharField(max_length=60)
    cantidad = models.PositiveIntegerField("balones vulcanizados")
    responsable = models.ForeignKey(
        Trabajador, on_delete=models.PROTECT, verbose_name="persona encargada",
    )

    class Meta:
        verbose_name = "registro de Vulcanizada"
        verbose_name_plural = "registros de Vulcanizada"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0),
                name="produccion_vulcanizada_cantidad_positiva",
            ),
        ]

    def __str__(self):
        destino = self.recepcion.asignacion.etiqueta_destino
        return f"{destino} · {self.cantidad} balones vulcanizados"


class IngresoBodegaProduccion(models.Model):
    vulcanizada = models.ForeignKey(
        RegistroVulcanizada, on_delete=models.PROTECT,
        related_name="ingresos_bodega", verbose_name="registro de Vulcanizada",
    )
    entrada = models.OneToOneField(
        "inventario.EntradaBalon", on_delete=models.PROTECT,
        related_name="origen_produccion", verbose_name="entrada de balones",
    )
    solicitud = models.UUIDField(null=True, unique=True, editable=False)

    class Meta:
        verbose_name = "ingreso a bodega desde producción"
        verbose_name_plural = "ingresos a bodega desde producción"

    def __str__(self):
        return f"{self.vulcanizada} · {self.entrada.cantidad} ingresados a bodega"



class ReporteDiario(models.Model):
    class Etapa(models.TextChoices):
        ENROLLADO = "enrollado", "Enrollado"
        REMATADA = "rematada", "Rematada"
        AGUA_LATEX = "agua-latex", "Agua látex"
        ENMASILLADO = "enmasillado", "Enmasillado"
        REFRESCADO = "refrescado", "Refrescado"
        IMPRESION = "impresion", "Impresión"
        CORTE = "corte", "Corte"
        REPUJADO = "repujado", "Repujado"
        ARMADO = "armado", "Alistamiento y armado"
        VULCANIZADO = "vulcanizado", "Vulcanizado"
        BODEGA = "bodega", "Bodega"

    etapa = models.CharField(max_length=24, choices=Etapa.choices)
    fecha = models.DateField(default=timezone.localdate)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    detalle = models.TextField("trabajo realizado", max_length=3000)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("etapa", "autor_id")
        constraints = [
            models.UniqueConstraint(
                fields=("fecha", "etapa", "autor"),
                name="produccion_reporte_diario_unico",
            ),
        ]

    def __str__(self):
        return f"{self.get_etapa_display()} · {self.fecha:%d/%m/%Y} · {self.autor}"
