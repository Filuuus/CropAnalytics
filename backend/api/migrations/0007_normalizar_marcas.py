from django.db import migrations


def normalizar_marcas(apps, schema_editor):
    """Marcas en mayúsculas y sin espacios ('Asgrow' y 'ASGROW' salían como dos marcas), PIONNER ->
    PIONEER, y une los híbridos que quedan repetidos (misma marca y nombre) pasando sus ciclos al de
    menor id."""
    Hibrido = apps.get_model('api', 'Hibrido')
    Ciclo = apps.get_model('api', 'Ciclo')
    vistos = {}
    for h in Hibrido.objects.exclude(marca__isnull=True).exclude(marca='').order_by('id'):
        marca = h.marca.strip().upper().replace('PIONNER', 'PIONEER')
        clave = (marca, h.nombre.strip().upper())
        if clave in vistos:
            Ciclo.objects.filter(hibrido_id=h.id).update(hibrido_id=vistos[clave])
            h.delete()
            continue
        vistos[clave] = h.id
        if h.marca != marca:
            h.marca = marca
            h.save(update_fields=['marca'])


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0006_laboratorio_almidon_digestibilidad'),
    ]

    operations = [
        migrations.RunPython(normalizar_marcas, migrations.RunPython.noop),
    ]
