from django.db import migrations, models


def normalizar(apps, schema_editor):
    Entrega = apps.get_model("produccion", "EntregaEnrollado")
    lotes = Entrega.objects.using(schema_editor.connection.alias).filter(orden__isnull=True)
    lotes.filter(tipo_neumatico="Butilo").update(tipo_neumatico="butilo")
    lotes.filter(tipo_neumatico="Latex").update(tipo_neumatico="latex")
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [('produccion', '0031_corregir_validacion_enrollado')]

    operations = [
        migrations.RemoveConstraint("entregaenrollado", "produccion_lote_medida_material_validos"),
        migrations.RunPython(normalizar),
        migrations.AddConstraint(
            "entregaenrollado",
            models.CheckConstraint(
                name="produccion_lote_medida_material_validos",
                condition=models.Q(orden__isnull=False) | models.Q(
                    tamano_bomba__in=("1", "2", "3", "4", "5", "7"),
                    tipo_neumatico__in=("butilo", "latex"),
                ),
            ),
        ),
    ]
