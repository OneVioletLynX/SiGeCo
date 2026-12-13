from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import CarreraCursada


@receiver(post_save, sender=CarreraCursada)
def generar_cuota_inscripcion(sender, instance, created, **kwargs):
    """
    Cuando se crea una nueva CarreraCursada, genera automáticamente
    la cuota de Inscripcion (mes_id=13) como Pendiente.
    Usa get_or_create para evitar duplicados si se llama más de una vez.
    """
    if created:
        crear_cuota_inscripcion(instance)


def crear_cuota_inscripcion(instance):
    """Cuota de inscripción de una cursada (también al reinscribir, CAR-04).
    Devuelve la cuota, o None si no se pudo (queda en backend.log)."""
    try:
        from ctacte.models import Cuota, MesPago
        from ctacte.constantes import MES_INSCRIPCION, ESTADO_PENDIENTE, CONCEPTO_INSCRIPCION
        from ctacte.services import valor_vigente
        from datetime import date

        # La inscripción es el mes 13 del catálogo real (antes se usaba el 1,
        # que es Enero — ver ctacte/constantes.py).
        mes_inscripcion = MesPago.objects.filter(id_mes=MES_INSCRIPCION).first()
        if not mes_inscripcion:
            return

        anio = instance.anio_ingreso or date.today().year
        # CAR-08: precio del ciclo al que ingresa (quien se inscribe en
        # diciembre para el año siguiente toma un aumento ya cargado para
        # enero); si el ciclo ya empezó, el de hoy.
        importe = valor_vigente(instance.carrera_id, CONCEPTO_INSCRIPCION,
                                max(date.today(), date(anio, 1, 1)))

        cuota, _ = Cuota.objects.get_or_create(
            alumno=instance.alumno,
            carrera=instance.carrera,
            mes=mes_inscripcion,
            anio=anio,
            defaults={
                "estado_id": ESTADO_PENDIENTE,
                "importe": importe,
            }
        )
        return cuota

    except Exception:
        # No romper el alta si falla la cuota de inscripción, pero que quede
        # rastro completo en backend.log (CAR-07: antes era una línea suelta)
        import logging
        logging.getLogger(__name__).exception(
            "No se pudo generar la cuota de inscripción: alumno %s, carrera %s",
            instance.alumno_id, instance.carrera_id)
        return None
