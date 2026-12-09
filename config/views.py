from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.utils.timezone import localdate

from produccion.models import ReporteDiario
from .resumen_panel import resumen_produccion


# Cada enlace usa los mismos permisos que la pantalla a la que lleva.
SECCIONES = (
    ("Administración", (
        ("Órdenes de producción", "Consulta los pedidos y su avance.",
         "ordenes:seguimiento", ("produccion.view_ordenproduccion",)),
        ("Nueva orden de producción", "Programa cuántos balones vas a fabricar.",
         "ordenes:nueva", ("produccion.add_ordenproduccion",)),
        ("Usuarios", "Consulta las cuentas, su estado y sus grupos.",
         "administracion:usuarios", ("auth.view_user",)),
        ("Grupos y permisos", "Consulta los permisos asignados a cada grupo.",
         "administracion:grupos", ("auth.view_group",)),
    )),
    ("Enrollado y Rematada", (
        ("Seguimiento de Enrollado", "Consulta los lotes y cuántas bombas faltan por recibir en Rematada.",
         "enrollado:seguimiento", ("produccion.view_entregaenrollado",)),
        ("Registrar Enrollado", "Crea un lote de bombas por medida y material.",
         "enrollado:nuevo", ("produccion.add_entregaenrollado",)),
        ("Seguimiento de Rematada", "Consulta qué falta recibir y qué falta enviar a Agua látex.",
         "rematada:seguimiento", ("produccion.view_registrorematada",)),
        ("Registrar Rematada", "Registra lo recibido de Enrollado y lo enviado a Agua látex.",
         "rematada:nuevo", ("produccion.add_registrorematada",)),
    )),
    ("Agua látex", (
        ("Seguimiento de Agua látex", "Consulta qué falta confirmar y qué falta enviar a Enmasillado.",
         "agua_latex:seguimiento", ("produccion.view_recepcionagualatex", "produccion.view_entregaagualatex")),
        ("Recibir de Rematada", "Confirma cuántas bombas llegaron.",
         "agua_latex:recibir", ("produccion.add_recepcionagualatex",)),
        ("Entregar a Enmasillado", "Registra cuántas bombas pasan a la siguiente etapa.",
         "agua_latex:entregar", ("produccion.add_entregaagualatex",)),
    )),
    ("Enmasillado", (
        ("Seguimiento de Enmasillado", "Consulta cuántas se enmasillaron y cuántas faltan en cada entrega.",
         "seguimiento_enmasillado", ("produccion.view_entregaagualatex", "produccion.view_registroenmasillado")),
        ("Registrar Enmasillado", "Escoge una entrega y registra cuántas bombas trabajaste.",
         "registrar_enmasillado", ("produccion.add_registroenmasillado",)),
        ("Registrar lote independiente", "Guarda bombas enmasilladas listas para Refrescado.",
         "registrar_enmasillado_independiente", ("produccion.add_registroenmasillado",)),
    )),
    ("Refrescado", (
        ("Seguimiento de Refrescado", "Consulta las bombas por recibir, por terminar y terminadas hoy.",
         "refrescado:seguimiento", ("produccion.view_recepcionrefrescado", "produccion.view_registrorefrescado")),
        ("Recibir de Enmasillado", "Registra el lote y la cantidad que entran a Refrescado.",
         "refrescado:recibir", ("produccion.add_recepcionrefrescado",)),
        ("Registrar bombas terminadas", "Deja disponibles para armado las bombas terminadas.",
         "refrescado:terminar", ("produccion.add_registrorefrescado",)),
    )),
    ("Impresión", (
        ("Seguimiento de Impresión", "Consulta los rollos, los balones previstos y el resultado de Corte.",
         "impresion:seguimiento", ("produccion.view_registroimpresion",)),
        ("Registrar impresión", "Identifica el rollo y el diseño impreso.",
         "impresion:nuevo", ("produccion.add_registroimpresion",)),
    )),
    ("Corte", (
        ("Seguimiento de Corte", "Consulta las tiradas pendientes y cuántos balones salieron.",
         "corte:seguimiento", ("produccion.view_registroimpresion", "produccion.view_registrocorteimpresion")),
        ("Registrar corte", "Registra el resultado del corte de una impresión.",
         "corte:nuevo", ("produccion.add_registrocorteimpresion",)),
    )),
    ("Repujado", (
        ("Seguimiento de Repujado", "Consulta los balones trabajados y lo que falta por corte.",
         "repujado:seguimiento", ("produccion.view_registrocorteimpresion", "produccion.view_registrorepujado")),
        ("Registrar repujado", "Registra las piezas trabajadas a partir del corte.",
         "repujado:nuevo", ("produccion.add_registrorepujado",)),
    )),
    ("Alistamiento y armado", (
        ("Ver bombas disponibles", "Consulta el saldo por medida y material.",
         "alistamiento:bombas",
         ("produccion.add_asignacionarmado", "produccion.view_registrorefrescado")),
        ("Entregar material", "Asigna bombas y piezas a una armadora.",
         "alistamiento:entregar", ("produccion.add_asignacionarmado",)),
        ("Recibir Pedidos", "Registra los aprobados y los que se devuelven para corregir.",
         "alistamiento:recibir", ("produccion.add_recepcionarmado",)),
        (
            "Seguimiento de armado",
            "Consulta las asignaciones, devoluciones y pendientes por armadora.",
            "alistamiento:armados",
            ("produccion.view_asignacionarmado", "produccion.view_recepcionarmado"),
        ),
    )),
    ("Vulcanizada", (
        ("Seguimiento de Vulcanizado", "Consulta los balones aprobados, vulcanizados y pendientes por recepción.",
         "vulcanizado:seguimiento", ("produccion.view_recepcionarmado", "produccion.view_registrovulcanizada")),
        ("Registrar Vulcanizado", "Registra cuántos balones de una recepción se vulcanizaron.",
         "vulcanizado:nuevo", ("produccion.add_registrovulcanizada",)),
    )),
    ("Bodega", (
        ("Seguimiento de Bodega", "Consulta qué tandas ingresaron y cuántos balones faltan.",
         "bodega:seguimiento", ("produccion.view_registrovulcanizada", "produccion.view_ingresobodegaproduccion")),
        ("Ingresar balones de producción", "Registra la entrada a bodega desde Vulcanizada.",
         "bodega:nuevo", ("produccion.add_ingresobodegaproduccion", "inventario.add_entradabalon")),
        ("Balones terminados", "Consulta existencias, reservas y despachos.",
         "resumen_balones", ("inventario.view_balon", "inventario.view_entradabalon")),
        ("Despachar balones", "Registra unidades que salen de bodega.",
         "nueva_salida_balon", ("inventario.view_balon", "inventario.add_salidabalon")),
        ("Historial de despachos", "Consulta el destino de los despachos de balones.",
         "historial_despachos", ("inventario.view_balon", "inventario.view_salidabalon")),
    )),
)


@never_cache
@login_required(login_url="ingresar")
def inicio(request):
    usuario = request.user
    secciones = []
    for titulo, enlaces in SECCIONES:
        acciones = []
        for nombre, detalle, ruta, permisos in enlaces:
            if ruta.startswith(("admin:", "administracion:")) and not usuario.is_staff:
                continue
            if usuario.has_perms(permisos):
                acciones.append({"nombre": nombre, "detalle": detalle, "url": reverse(ruta)})
        if acciones:
            secciones.append({"titulo": titulo, "acciones": acciones})
    contexto = {"secciones": secciones}
    if usuario.is_staff and usuario.is_superuser:
        contexto["resumen"] = resumen_produccion()
        contexto["reportes_hoy"] = ReporteDiario.objects.filter(fecha=localdate()).count()

    return render(request, "panel/inicio.html", contexto)
