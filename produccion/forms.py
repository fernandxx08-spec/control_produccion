from itertools import groupby
from uuid import uuid4

from django import forms
from django.db.models import Min, Q, Sum

from .bombas import CALIDADES, MATERIALES, MEDIDAS, es_baloncesto, material_neumatico, medida_bomba
from .consultas import ORDEN_DESDE_ASIGNACION
from .models import (
    AsignacionArmado,
    EntregaAguaLatex,
    EntregaEnrollado,
    IngresoBodegaProduccion,
    RecepcionAguaLatex,
    RecepcionArmado,
    RecepcionRefrescado,
    RegistroCorteImpresion,
    RegistroEnmasillado,
    RegistroRefrescado,
    RegistroRematada,
    RegistroRepujado,
    RegistroVulcanizada,
)


def rematada_con_saldo(registros):
    saldo = 0
    for _, registros_dia in groupby(sorted(registros), key=lambda registro: registro[0]):
        saldo += sum(recibida - enviada for _, recibida, enviada in registros_dia)
        if saldo < 0:
            return False
    return True


class RegistroRematadaForm(forms.ModelForm):
    class Meta:
        model = RegistroRematada
        fields = ("entrega", "fecha", "cantidad_recibida", "cantidad_total")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["entrega"].disabled = True

    def clean(self):
        datos = super().clean()
        entrega = datos.get("entrega")
        fecha = datos.get("fecha")
        recibida = datos.get("cantidad_recibida")
        enviada = datos.get("cantidad_total")
        if None in (entrega, fecha, recibida, enviada):
            return datos

        try:
            entrega = EntregaEnrollado.objects.select_for_update().get(pk=entrega.pk)
        except EntregaEnrollado.DoesNotExist:
            self.add_error("entrega", "La entrega de Enrollado ya no existe.")
            return datos
        anteriores = list(
            entrega.registros_rematada.exclude(pk=self.instance.pk)
            .values_list("fecha", "cantidad_recibida", "cantidad_total")
        )
        recibido_antes = entrega.recepciones_agua_latex.filter(rematada__isnull=True).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        disponible = entrega.cantidad - recibido_antes - sum(cantidad for _, cantidad, _ in anteriores)
        if recibida > disponible:
            self.add_error("cantidad_recibida", f"Quedan {disponible} unidades de Enrollado por recibir.")

        if fecha < entrega.fecha:
            self.add_error("fecha", "La fecha debe ser igual o posterior a la entrega de Enrollado.")
        if not rematada_con_saldo([*anteriores, (fecha, recibida, enviada)]):
            self.add_error("cantidad_total", "La cantidad enviada supera las bombas recibidas hasta esa fecha.")

        if self.instance.pk:
            rematada = RegistroRematada.objects.select_for_update().get(pk=self.instance.pk)
            agua_latex = rematada.recepciones_agua_latex.aggregate(
                total=Sum("cantidad", default=0), primera_fecha=Min("fecha"),
            )
            if enviada < agua_latex["total"]:
                self.add_error("cantidad_total", f"Agua látex ya recibió {agua_latex['total']} unidades.")
            if agua_latex["primera_fecha"] and fecha > agua_latex["primera_fecha"]:
                self.add_error("fecha", "La fecha debe ser igual o anterior a la primera recepción de Agua látex.")
        return datos


class RecepcionAguaLatexForm(forms.ModelForm):
    class Meta:
        model = RecepcionAguaLatex
        fields = ("rematada", "fecha", "calidad", "cantidad")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "calidad" in self.fields:
            self.fields["calidad"].required = False
        if "rematada" in self.fields:
            self.fields["rematada"].required = True
            if self.instance.pk:
                self.fields["rematada"].disabled = True

    def clean(self):
        datos = super().clean()
        rematada = datos.get("rematada")
        fecha = datos.get("fecha")
        cantidad = datos.get("cantidad")
        entrega_id = rematada.entrega_id if rematada else self.instance.entrega_id
        if None in (entrega_id, fecha, cantidad):
            return datos

        try:
            entrega = EntregaEnrollado.objects.select_for_update().get(pk=entrega_id)
        except EntregaEnrollado.DoesNotExist:
            self.add_error(None, "La entrega de Enrollado ya no existe.")
            return datos

        if rematada:
            try:
                rematada = RegistroRematada.objects.select_for_update().get(pk=rematada.pk)
            except RegistroRematada.DoesNotExist:
                self.add_error("rematada", "El registro de Rematada ya no existe.")
                return datos
            disponible = rematada.cantidad_total
            recepciones = rematada.recepciones_agua_latex
            self.instance.entrega = entrega
            if fecha < rematada.fecha:
                self.add_error("fecha", "La fecha debe ser igual o posterior al registro de Rematada.")
        else:
            asignadas = entrega.registros_rematada.aggregate(
                total=Sum("cantidad_recibida", default=0),
            )["total"]
            disponible = entrega.cantidad - asignadas
            recepciones = entrega.recepciones_agua_latex.filter(rematada__isnull=True)

        if "calidad" in datos:
            calidad = entrega.get_calidad_display()
            if calidad:
                datos["calidad"] = calidad
            elif not datos["calidad"]:
                self.add_error("calidad", "Este lote no tiene calidad registrada. Escríbela aquí.")

        recibido = recepciones.exclude(pk=self.instance.pk).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        pendiente = disponible - recibido

        if cantidad > pendiente:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendiente} unidades por recibir de esta entrega.",
            )
        if self.instance.pk is not None:
            recepcion = RecepcionAguaLatex.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            enviado = recepcion.entregas_enmasillado.aggregate(
                total=Sum("cantidad", default=0),
            )["total"]

            if cantidad < enviado:
                self.add_error(
                    "cantidad",
                    f"Ya se enviaron {enviado} unidades de esta recepción a Enmasillado.",
                )

        return datos


class EntregaEnrolladoForm(forms.ModelForm):
    class Meta:
        model = EntregaEnrollado
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.orden_id:
            self.fields["tamano_bomba"] = forms.ChoiceField(label="Medida de la bomba", choices=MEDIDAS)
            self.fields["tipo_neumatico"] = forms.ChoiceField(label="Material del neumático", choices=MATERIALES)

    def clean(self):
        datos = super().clean()
        cantidad = datos.get("cantidad")

        if self.instance.pk is None or cantidad is None:
            return datos

        entrega = EntregaEnrollado.objects.select_for_update().get(
            pk=self.instance.pk,
        )
        recibido = entrega.recepciones_agua_latex.filter(rematada__isnull=True).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        rematada = entrega.registros_rematada.aggregate(
            total=Sum("cantidad_recibida", default=0), primera_fecha=Min("fecha"),
        )
        comprometido = recibido + rematada["total"]

        if rematada["primera_fecha"] and not entrega.orden_id:
            for campo in ("tamano_bomba", "tipo_neumatico"):
                if datos.get(campo) and datos[campo] != getattr(entrega, campo):
                    self.add_error(campo, "El lote ya tiene movimientos de Rematada.")

        if cantidad < comprometido:
            self.add_error(
                "cantidad",
                f"Ya se recibieron {comprometido} unidades de esta entrega.",
            )

        if comprometido and datos.get("orden") and datos["orden"].pk != entrega.orden_id:
            self.add_error("orden", "Conserva la orden de producción de las unidades recibidas.")
        if rematada["primera_fecha"] and datos.get("fecha") and datos["fecha"] > rematada["primera_fecha"]:
            self.add_error("fecha", "La entrega debe ser del mismo día o anterior al primer registro de Rematada.")

        return datos

class EntregaAguaLatexForm(forms.ModelForm):
    class Meta:
        model = EntregaAguaLatex
        fields = ("recepcion", "fecha", "cantidad")

    def clean(self):
        datos = super().clean()
        recepcion = datos.get("recepcion")
        cantidad = datos.get("cantidad")

        if recepcion is None or cantidad is None:
            return datos

        try:
            recepcion = RecepcionAguaLatex.objects.select_for_update().get(
                pk=recepcion.pk,
            )
        except RecepcionAguaLatex.DoesNotExist:
            self.add_error("recepcion", "La recepción seleccionada ya no existe.")
            return datos

        enviado = (
            recepcion.entregas_enmasillado.exclude(pk=self.instance.pk)
            .aggregate(total=Sum("cantidad", default=0))["total"]
        )
        pendiente = recepcion.cantidad - enviado

        if cantidad > pendiente:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendiente} unidades para enviar de esta recepción.",
            )
        if self.instance.pk is not None:
            entrega = EntregaAguaLatex.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            enmasillado = entrega.registros_enmasillado.aggregate(
                total=Sum("cantidad", default=0),
            )["total"]

            if cantidad < enmasillado:
                self.add_error(
                    "cantidad",
                    f"Ya se enmasillaron {enmasillado} unidades de esta entrega.",
                )

        return datos

    
class RegistroEnmasilladoForm(forms.ModelForm):
    class Meta:
        model = RegistroEnmasillado
        fields = (
            "entrega", "fecha", "tamano", "circunferencia",
            "calidad", "latex", "masilla", "capas", "cantidad", "responsable", "observaciones",
        )

    def clean(self):
        datos = super().clean()
        entrega = datos.get("entrega")
        cantidad = datos.get("cantidad")

        if entrega is None or cantidad is None:
            return datos

        try:
            entrega = EntregaAguaLatex.objects.select_for_update().get(
                pk=entrega.pk,
            )
        except EntregaAguaLatex.DoesNotExist:
            self.add_error("entrega", "La entrega seleccionada ya no existe.")
            return datos

        if entrega.recepcion.calidad and "calidad" in datos:
            datos["calidad"] = entrega.recepcion.calidad

        enmasillado = (
            entrega.registros_enmasillado.exclude(pk=self.instance.pk)
            .aggregate(total=Sum("cantidad", default=0))["total"]
        )
        pendiente = entrega.cantidad - enmasillado

        if cantidad > pendiente:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendiente} unidades por enmasillar de esta entrega.",
            )

        if self.instance.pk:
            anterior = RegistroEnmasillado.objects.select_for_update().get(pk=self.instance.pk)
            recibido = anterior.recepciones_refrescado.aggregate(
                total=Sum("cantidad", default=0),
            )["total"]
            if cantidad < recibido:
                self.add_error("cantidad", f"Refrescado ya recibió {recibido} unidades de este registro.")
            if recibido and entrega.pk != anterior.entrega_id:
                self.add_error("entrega", "Conserva la entrega original de las unidades recibidas en Refrescado.")
        return datos


class RecepcionRefrescadoForm(forms.ModelForm):
    class Meta:
        model = RecepcionRefrescado
        fields = ("enmasillado", "fecha", "tamano_bomba", "tipo_neumatico", "cantidad")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "enmasillado" in self.fields:
            self.fields["enmasillado"].required = True

    def clean(self):
        datos = super().clean()
        enmasillado = datos.get("enmasillado")
        fecha = datos.get("fecha")
        cantidad = datos.get("cantidad")
        if enmasillado is None or fecha is None or cantidad is None:
            return datos

        try:
            enmasillado = RegistroEnmasillado.objects.select_for_update().get(pk=enmasillado.pk)
        except RegistroEnmasillado.DoesNotExist:
            self.add_error("enmasillado", "El registro de Enmasillado ya no existe.")
            return datos

        lote = enmasillado.entrega.recepcion.entrega
        if not lote.orden_id:
            tamano = datos.get("tamano_bomba")
            material = datos.get("tipo_neumatico")
            medida_lote = medida_bomba(lote.tamano_bomba)
            material_lote = material_neumatico(lote.tipo_neumatico)
            if tamano and (medida_lote is None or medida_bomba(tamano) != medida_lote):
                self.add_error("tamano_bomba", f"La medida del lote es N.º {lote.tamano_bomba}.")
            if material and (material_lote is None or material_neumatico(material) != material_lote):
                self.add_error("tipo_neumatico", f"El material del lote es {lote.tipo_neumatico}.")

        recibido = enmasillado.recepciones_refrescado.exclude(pk=self.instance.pk).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        pendiente = enmasillado.cantidad - recibido
        if cantidad > pendiente:
            self.add_error("cantidad", f"Solo quedan {pendiente} unidades por recibir de Enmasillado.")

        if self.instance.pk:
            anterior = RecepcionRefrescado.objects.select_for_update().get(pk=self.instance.pk)
            avance = anterior.registros_refrescado.aggregate(
                terminado=Sum("cantidad", default=0),
                primera_fecha=Min("fecha"),
            )
            if avance["terminado"] > cantidad:
                self.add_error("cantidad", f"Ya se terminaron {avance['terminado']} unidades de esta recepción.")
            if avance["primera_fecha"] and fecha > avance["primera_fecha"]:
                self.add_error("fecha", "La recepción debe ser del mismo día o anterior al primer trabajo registrado.")
            if avance["terminado"] and enmasillado.pk != anterior.enmasillado_id:
                self.add_error("enmasillado", "Conserva el Enmasillado de las unidades ya terminadas.")

        return datos


class RegistroRefrescadoForm(forms.ModelForm):
    class Meta:
        model = RegistroRefrescado
        fields = ("recepcion", "fecha", "encargado_por", "cantidad")

    def clean(self):
        datos = super().clean()
        recepcion = datos.get("recepcion")
        fecha = datos.get("fecha")
        cantidad = datos.get("cantidad")
        if recepcion is None or fecha is None or cantidad is None:
            return datos

        try:
            recepcion = RecepcionRefrescado.objects.select_for_update().get(pk=recepcion.pk)
        except RecepcionRefrescado.DoesNotExist:
            self.add_error("recepcion", "La recepción de Refrescado ya no existe.")
            return datos

        if fecha < recepcion.fecha:
            self.add_error("fecha", "El trabajo debe ser del mismo día de la recepción o posterior.")

        terminado = recepcion.registros_refrescado.exclude(pk=self.instance.pk).aggregate(
            total=Sum("cantidad", default=0),
        )["total"]
        pendiente = recepcion.cantidad - terminado
        if cantidad > pendiente:
            self.add_error("cantidad", f"Solo quedan {pendiente} unidades por terminar de esta recepción.")

        if self.instance.pk:
            refrescado = RegistroRefrescado.objects.select_for_update().get(pk=self.instance.pk)
            avance = refrescado.asignaciones_armado.aggregate(
                total=Sum("cantidad_asignada", default=0),
                primera_fecha=Min("fecha"),
            )
            if cantidad < avance["total"]:
                self.add_error("cantidad", f"Ya se entregaron {avance['total']} bombas para armado.")
            if avance["total"] and recepcion.pk != refrescado.recepcion_id:
                self.add_error("recepcion", "Conserva el origen de las bombas ya entregadas para armado.")
            if avance["primera_fecha"] and fecha > avance["primera_fecha"]:
                self.add_error("fecha", "La fecha debe ser igual o anterior a la primera entrega para armado.")

        return datos


class RegistroRepujadoForm(forms.ModelForm):
    class Meta:
        model = RegistroRepujado
        fields = (
            "referencia_balon", "fecha", "modelo", "tamano_balon", "tipo_material", "responsable",
            "cantidad_rebajada_clicset", "cantidad_rebajada_reborde", "cantidad",
        )
        labels = {"cantidad": "Cantidad repujada (balones)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["referencia_balon"].required = not self.instance.corte_id

    def clean(self):
        datos = super().clean()
        campos = ("cantidad_rebajada_clicset", "cantidad_rebajada_reborde", "cantidad")
        for campo in campos:
            if campo in datos and datos[campo] is None:
                datos[campo] = 0

        if all(campo in datos for campo in campos) and not any(datos[campo] for campo in campos):
            self.add_error("cantidad", "Registra una cantidad en Clicset, reborde o repujado.")
            return datos

        corte_id = self.instance.corte_id
        cantidad = datos.get("cantidad")

        if corte_id is None or cantidad is None:
            return datos

        try:
            corte = RegistroCorteImpresion.objects.select_for_update().get(pk=corte_id)
        except RegistroCorteImpresion.DoesNotExist:
            self.add_error(None, "El resultado del corte ya no existe.")
            return datos

        repujados = (
            corte.registros_repujado.exclude(pk=self.instance.pk)
            .aggregate(total=Sum("cantidad", default=0))["total"]
        )
        pendientes = corte.balones_obtenidos - repujados

        if cantidad > pendientes:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendientes} balones por repujar de este corte.",
            )

        if self.instance.pk is not None:
            repujado = RegistroRepujado.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            asignados = repujado.asignaciones_armado.aggregate(
                total=Sum("cantidad_asignada", default=0),
            )["total"]

            if cantidad < asignados:
                self.add_error(
                    "cantidad",
                    f"Ya se encargaron {asignados} balones de este lote.",
                )

        return datos


class RegistroCorteImpresionForm(forms.ModelForm):
    class Meta:
        model = RegistroCorteImpresion
        fields = ("fecha", "balones_obtenidos")

    def clean(self):
        datos = super().clean()
        obtenidos = datos.get("balones_obtenidos")

        if self.instance.pk is None or obtenidos is None:
            return datos

        corte = RegistroCorteImpresion.objects.select_for_update().get(
            pk=self.instance.pk,
        )
        repujados = corte.registros_repujado.aggregate(
            total=Sum("cantidad", default=0),
        )["total"]

        if obtenidos < repujados:
            self.add_error(
                "balones_obtenidos",
                f"Ya se repujaron {repujados} balones de este corte.",
            )

        return datos
    
    
    
    
class SelectorRecepcionArmado(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            asignacion = value.instance
            opcion["attrs"].update({
                "data-nombre": asignacion.trabajador.nombre,
                "data-referencia": str(asignacion.balon),
                "data-aprobados": asignacion.total_recibido,
                "data-pendientes": asignacion.cantidad_asignada - asignacion.total_recibido,
            })
        return opcion


class AsignacionParaRecepcionField(forms.ModelChoiceField):
    def label_from_instance(self, asignacion):
        return (
            f"{asignacion.trabajador.nombre} · {asignacion.balon} · "
            f"{asignacion.fecha:%d/%m/%Y} · Entrega #{asignacion.pk}"
        )


class RecepcionArmadoForm(forms.ModelForm):
    class Meta:
        model = RecepcionArmado
        fields = ("asignacion", "fecha", "cantidad", "cantidad_devuelta")
        labels = {
            "asignacion": "Armadora y entrega",
            "cantidad": "Cantidad que trajo la armadora",
        }
        field_classes = {"asignacion": AsignacionParaRecepcionField}
        widgets = {"asignacion": SelectorRecepcionArmado}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "asignacion" not in self.fields:
            return
        if self.instance.pk and "cantidad" in self.fields:
            self.initial["cantidad"] = self.instance.cantidad + self.instance.cantidad_devuelta
        self.fields["asignacion"].queryset = AsignacionArmado.objects.select_related(
            "trabajador", "balon_destino",
            *(f"{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
        ).annotate(
            total_recibido=Sum("recepciones_armado__cantidad", default=0),
        ).order_by("trabajador__nombre", "-fecha", "-pk")

    def clean(self):
        datos = super().clean()
        asignacion = datos.get("asignacion")
        fecha = datos.get("fecha")
        traidos = datos.get("cantidad")
        if asignacion is None or fecha is None or traidos is None or "cantidad_devuelta" not in datos:
            return datos

        devueltos = datos["cantidad_devuelta"] or 0
        datos["cantidad_devuelta"] = devueltos
        if traidos == 0:
            self.add_error("cantidad", "Ingresa al menos un balón para registrar la revisión.")
            return datos
        if devueltos > traidos:
            self.add_error("cantidad_devuelta", "La cantidad devuelta supera lo que trajo la armadora.")
            return datos

        aprobados = traidos - devueltos
        datos["cantidad"] = aprobados

        try:
            asignacion = AsignacionArmado.objects.select_for_update().get(
                pk=asignacion.pk,
            )
        except AsignacionArmado.DoesNotExist:
            self.add_error("asignacion", "La asignación seleccionada ya no existe.")
            return datos

        otras_recepciones = asignacion.recepciones_armado.exclude(pk=self.instance.pk)
        recibidos = otras_recepciones.aggregate(total=Sum("cantidad", default=0))["total"]
        pendientes = asignacion.cantidad_asignada - recibidos
        limite_traidos = pendientes
        if self.instance.pk and devueltos and traidos > pendientes:
            anteriores = otras_recepciones.filter(
                Q(fecha__lt=fecha) | Q(fecha=fecha, pk__lt=self.instance.pk),
            ).aggregate(total=Sum("cantidad", default=0))["total"]
            limite_traidos = asignacion.cantidad_asignada - anteriores

        if aprobados > pendientes:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendientes} balones por aprobar de esta asignación.",
            )
        elif traidos > limite_traidos:
            self.add_error(
                "cantidad",
                f"En esa recepción solo había {limite_traidos} balones pendientes de revisar.",
            )

        if asignacion.refrescado_id and fecha < asignacion.fecha:
            self.add_error("fecha", "La fecha debe ser igual o posterior a la entrega para armado.")

        if self.instance.pk is not None:
            recepcion = RecepcionArmado.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            vulcanizados = recepcion.registros_vulcanizada.aggregate(
                total=Sum("cantidad", default=0),
            )["total"]

            if aprobados < vulcanizados:
                self.add_error(
                    "cantidad",
                    f"Ya se vulcanizaron {vulcanizados} balones de esta recepción.",
                )
            if vulcanizados and asignacion.pk != recepcion.asignacion_id:
                self.add_error("asignacion", "Conserva la asignación de los balones ya vulcanizados.")

        return datos


class AsignacionArmadoForm(forms.ModelForm):
    class Meta:
        model = AsignacionArmado
        fields = (
            "refrescado", "repujado", "balon_destino", "orden_pedido",
            "trabajador", "fecha", "calidad", "tipo_material",
            "material_entregado", "cantidad_asignada",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "repujado" in self.fields:
            campo = self.fields["repujado"]
            campo.queryset = campo.queryset.filter(corte__isnull=False)
        campo_origen = "repujado" if self.instance.repujado_id else "refrescado"
        if campo_origen in self.fields:
            self.fields[campo_origen].required = True
        if self.instance.refrescado_id and "refrescado" in self.fields:
            self.fields["refrescado"].disabled = True
        if "balon_destino" in self.fields:
            self.fields["balon_destino"].required = True
            self.fields["material_entregado"].required = False
            self.fields["calidad"] = forms.ChoiceField(label="Calidad", choices=CALIDADES)

    def clean(self):
        datos = super().clean()
        campo_origen = "repujado" if self.instance.repujado_id else "refrescado"
        origen = datos.get(campo_origen)
        cantidad = datos.get("cantidad_asignada")
        fecha = datos.get("fecha")

        if origen is None or cantidad is None:
            return datos

        modelo_origen = type(origen)
        try:
            origen = modelo_origen.objects.select_for_update().get(pk=origen.pk)
        except modelo_origen.DoesNotExist:
            self.add_error(campo_origen, "El registro seleccionado ya no existe.")
            return datos

        asignados = (
            origen.asignaciones_armado.exclude(pk=self.instance.pk)
            .aggregate(total=Sum("cantidad_asignada", default=0))["total"]
        )
        disponibles = origen.cantidad - asignados

        if cantidad > disponibles:
            self.add_error(
                "cantidad_asignada",
                f"Solo quedan {disponibles} bombas por asignar de este lote.",
            )

        if campo_origen == "refrescado" and fecha and fecha < origen.fecha:
            self.add_error("fecha", "La fecha debe ser igual o posterior al registro de Refrescado.")

        balon = datos.get("balon_destino")
        pedido = datos.get("orden_pedido")
        calidad = datos.get("calidad")
        if balon and calidad and campo_origen == "refrescado":
            recepcion = origen.recepcion
            lote = recepcion.lote_bombas
            medida = medida_bomba(lote.tamano_bomba) or medida_bomba(recepcion.tamano_bomba)
            material = material_neumatico(lote.tipo_neumatico) or material_neumatico(recepcion.tipo_neumatico)
            esperado = material_neumatico(calidad)
            if not medida or not material:
                self.add_error("refrescado", "Confirma la medida y el material del neumático del lote.")
            elif medida_bomba(balon.talla) != medida:
                self.add_error("balon_destino", f"Escoge una referencia de talla N.º {medida} para este lote.")
            elif esperado is None:
                self.add_error("calidad", "Esta calidad no tiene un tipo de neumático configurado.")
            elif material != esperado:
                materiales = dict(MATERIALES)
                self.add_error(
                    "calidad",
                    f"Esta calidad requiere {materiales.get(esperado, esperado)}, "
                    f"pero elegiste un lote de {materiales.get(material, material)}.",
                )
            elif medida == "7" and not es_baloncesto(balon.tipo):
                self.add_error("balon_destino", "Selecciona una referencia de tipo Baloncesto para la medida N.º 7.")
            if pedido and not pedido.balon_id:
                self.add_error("orden_pedido", "Vincula esta orden con un balón del catálogo antes de asignarla.")
            elif pedido and pedido.balon_id != balon.pk:
                self.add_error("orden_pedido", "La orden seleccionada tiene otra referencia de balón.")

        if self.instance.pk is not None:
            asignacion = AsignacionArmado.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            avance = asignacion.recepciones_armado.aggregate(
                total=Sum("cantidad", default=0),
                primera_fecha=Min("fecha"),
            )

            if cantidad < avance["total"]:
                self.add_error(
                    "cantidad_asignada",
                    f"Ya se recibieron {avance['total']} balones de esta asignación.",
                )
            if asignacion.refrescado_id and avance["total"]:
                trabajador = datos.get("trabajador")
                if trabajador and trabajador.pk != asignacion.trabajador_id:
                    self.add_error("trabajador", "Conserva la persona que ya devolvió balones de esta asignación.")
                if fecha and fecha > avance["primera_fecha"]:
                    self.add_error("fecha", "La fecha debe ser igual o anterior a la primera devolución.")
                if asignacion.balon_destino_id:
                    if balon and balon.pk != asignacion.balon_destino_id:
                        self.add_error("balon_destino", "Ya se recibieron balones de la referencia original.")
                    if calidad and calidad != asignacion.calidad:
                        self.add_error("calidad", "Conserva la calidad de los balones recibidos.")
                    if (pedido.pk if pedido else None) != asignacion.orden_pedido_id:
                        self.add_error("orden_pedido", "Conserva el pedido asociado a la entrega original.")

        return datos


class SelectorRecepcionVulcanizada(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value:
            recepcion = value.instance
            asignacion = recepcion.asignacion
            balon = asignacion.balon
            opcion["attrs"].update({
                "data-referencia": balon.referencia,
                "data-talla": balon.talla,
                "data-calidad": asignacion.calidad,
                "data-disponibles": recepcion.cantidad - recepcion.total_vulcanizado,
            })
        return opcion


class RegistroVulcanizadaForm(forms.ModelForm):
    class Meta:
        model = RegistroVulcanizada
        fields = ("recepcion", "fecha", "calidad", "cantidad", "responsable")
        widgets = {
            "recepcion": SelectorRecepcionVulcanizada,
            "calidad": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "calidad" in self.fields:
            self.fields["calidad"].required = False
        if "recepcion" in self.fields:
            campo = self.fields["recepcion"]
            filtro = ~Q(registros_vulcanizada__pk=self.instance.pk) if self.instance.pk else None
            campo.queryset = campo.queryset.filter(cantidad__gt=0).select_related(
                "asignacion__trabajador", "asignacion__balon_destino",
                *(f"asignacion__{ruta}__balon" for ruta in ORDEN_DESDE_ASIGNACION),
            ).annotate(
                total_vulcanizado=Sum("registros_vulcanizada__cantidad", filter=filtro, default=0),
            ).order_by("-fecha", "-pk")

    def clean(self):
        datos = super().clean()
        recepcion = datos.get("recepcion")
        cantidad = datos.get("cantidad")
        if recepcion is None or cantidad is None:
            return datos

        try:
            recepcion = RecepcionArmado.objects.select_for_update().get(pk=recepcion.pk)
        except RecepcionArmado.DoesNotExist:
            self.add_error("recepcion", "La recepción seleccionada ya no existe.")
            return datos

        if not datos.get("calidad"):
            calidad = recepcion.asignacion.calidad.strip()
            if calidad:
                datos["calidad"] = calidad
            else:
                self.add_error("calidad", "Ingresa la calidad de los balones de esta recepción.")

        vulcanizados = (
            recepcion.registros_vulcanizada.exclude(pk=self.instance.pk)
            .aggregate(total=Sum("cantidad", default=0))["total"]
        )
        pendientes = recepcion.cantidad - vulcanizados
        if cantidad > pendientes:
            self.add_error(
                "cantidad",
                f"Solo quedan {pendientes} balones por vulcanizar de esta recepción.",
            )

        if self.instance.pk is not None:
            anterior = RegistroVulcanizada.objects.select_for_update().get(
                pk=self.instance.pk,
            )
            ingresados = anterior.ingresos_bodega.aggregate(
                total=Sum("entrada__cantidad", default=0),
            )["total"]

            if cantidad < ingresados:
                self.add_error("cantidad", f"Ya ingresaron {ingresados} balones a bodega.")
            if ingresados and recepcion.pk != anterior.recepcion_id:
                self.add_error(
                    "recepcion",
                    "Conserva la recepción original de los balones ingresados a bodega.",
                )
        return datos


class IngresoBodegaProduccionForm(forms.ModelForm):
    cantidad = forms.IntegerField(label="Balones aprobados", min_value=1)
    token_operacion = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)

    class Meta:
        model = IngresoBodegaProduccion
        fields = ("vulcanizada", "cantidad", "token_operacion")

    def clean(self):
        datos = super().clean()
        vulcanizada = datos.get("vulcanizada")
        cantidad = datos.get("cantidad")
        token = datos.get("token_operacion")
        if vulcanizada is None or cantidad is None or token is None:
            return datos

        try:
            vulcanizada = RegistroVulcanizada.objects.select_for_update().get(
                pk=vulcanizada.pk,
            )
        except RegistroVulcanizada.DoesNotExist:
            self.add_error("vulcanizada", "El registro de Vulcanizada ya no existe.")
            return datos

        if IngresoBodegaProduccion.objects.filter(solicitud=token).exists():
            self.add_error(None, "Este ingreso ya quedó registrado.")
            return datos

        ingresados = vulcanizada.ingresos_bodega.aggregate(
            total=Sum("entrada__cantidad", default=0),
        )["total"]
        pendientes = vulcanizada.cantidad - ingresados
        if cantidad > pendientes:
            self.add_error("cantidad", f"Solo quedan {pendientes} balones por ingresar.")

        datos["vulcanizada"] = vulcanizada
        return datos
