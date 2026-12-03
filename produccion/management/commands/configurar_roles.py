from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


# Cada grupo tiene sus modelos de trabajo y los permisos de consulta de sus entradas.
ROLES = {
    "Operario de Enrollado": (("entregaenrollado", "registrorematada"), ()),
    "Operario de Agua látex": (
        ("recepcionagualatex", "entregaagualatex"),
        ("produccion.view_registrorematada",),
    ),
    "Operario de Masilla": (
        ("registroenmasillado",),
        ("produccion.view_entregaagualatex",),
    ),
    "Operario de Refrescado": (
        ("recepcionrefrescado", "registrorefrescado"),
        ("produccion.view_registroenmasillado",),
    ),
    "Operario de Impresión": (("registroimpresion",), ()),
    "Operario de Cortes": (
        ("registrocorteimpresion",),
        ("produccion.view_registroimpresion",),
    ),
    "Operario de Repujado": (
        ("registrorepujado",),
        ("produccion.view_registrocorteimpresion",),
    ),
    "Operario de Aplicación de pegante": ((), ()),
    "Operario de Troquelada": ((), ()),
    "Operario de Distribución de material y armadora": (
        ("asignacionarmado", "recepcionarmado"),
        ("produccion.view_registrorefrescado", "inventario.view_balon"),
    ),
    "Operario de Vulcanizado": (
        ("registrovulcanizada",),
        ("produccion.view_recepcionarmado",),
    ),
}


class Command(BaseCommand):
    help = "Crea o actualiza los grupos de las etapas de producción."

    @transaction.atomic
    def handle(self, *args, **options):
        permisos = {
            f"{permiso.content_type.app_label}.{permiso.codename}": permiso
            for permiso in Permission.objects.filter(
                content_type__app_label__in=("produccion", "inventario"),
            ).select_related("content_type")
        }
        for nombre, (modelos, consulta) in ROLES.items():
            claves = [
                f"produccion.{accion}_{modelo}"
                for modelo in modelos
                for accion in ("view", "add")
            ]
            claves.extend(consulta)
            faltantes = sorted(set(claves) - permisos.keys())
            if faltantes:
                raise CommandError("Aplica las migraciones. Faltan permisos: " + ", ".join(faltantes))

            grupo, _ = Group.objects.get_or_create(name=nombre)
            grupo.permissions.set(permisos[clave] for clave in claves)

        self.stdout.write(self.style.SUCCESS(f"Roles configurados: {len(ROLES)}."))
