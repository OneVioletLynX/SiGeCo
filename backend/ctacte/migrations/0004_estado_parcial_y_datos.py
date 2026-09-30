"""
Datos para pagos parciales + corrección de inscripciones guardadas como "Enero".

1. Crea el estado de cuota "Parcial" (id 4) si no existe.
2. importe_pagado = importe en todas las cuotas ya "Pagada" (hasta ahora el
   pago parcial igual marcaba la cuota como pagada, así que el saldo de las
   cuotas pagadas se toma como 0).
3. La señal carreras.signals.generar_cuota_inscripcion creaba la cuota de
   inscripción con mes_id=1 (Enero) en vez de 13 (Inscripcion). Se corrigen
   las que cumplen TODO: mes 1, año >= 2026 (desde que existe la señal nueva),
   sin pagos, y cuyo año coincide con el año de ingreso de la cursada.
   Las cuotas de Enero históricas (2018-2025, cuotas reales de ese mes) no se tocan.
"""
from django.db import migrations
from django.db.models import F


def adelante(apps, schema_editor):
    EstadoCuota = apps.get_model("ctacte", "EstadoCuota")
    Cuota = apps.get_model("ctacte", "Cuota")
    PagoDetalle = apps.get_model("ctacte", "PagoDetalle")
    CarreraCursada = apps.get_model("carreras", "CarreraCursada")

    if not EstadoCuota.objects.filter(id_estado=4).exists():
        EstadoCuota.objects.create(id_estado=4, descripcion="Parcial")

    Cuota.objects.filter(estado_id=1).update(importe_pagado=F("importe"))

    for c in Cuota.objects.filter(mes_id=1, anio__gte=2026):
        tiene_pagos = PagoDetalle.objects.filter(
            pago__id_alumno_id=c.alumno_id, carrera_id=c.carrera_id,
            mes_id=1, anio_pago=c.anio,
        ).exists()
        es_ingreso = CarreraCursada.objects.filter(
            alumno_id=c.alumno_id, carrera_id=c.carrera_id, anio_ingreso=c.anio,
        ).exists()
        ya_hay_inscripcion = Cuota.objects.filter(
            alumno_id=c.alumno_id, carrera_id=c.carrera_id, mes_id=13, anio=c.anio,
        ).exists()
        if not tiene_pagos and es_ingreso and not ya_hay_inscripcion:
            c.mes_id = 13
            c.save(update_fields=["mes"])


def atras(apps, schema_editor):
    # No se revierte la corrección de meses ni se borra el estado (puede estar en uso).
    Cuota = apps.get_model("ctacte", "Cuota")
    Cuota.objects.update(importe_pagado=0)


class Migration(migrations.Migration):

    dependencies = [
        ("ctacte", "0003_cobros_parciales_anulacion"),
        ("carreras", "0003_alter_carrera_id_estado_and_more"),
    ]

    operations = [
        migrations.RunPython(adelante, atras),
    ]
