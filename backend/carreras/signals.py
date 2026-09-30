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
    if not created:
        return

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
        importe = valor_vigente(instance.carrera_id, CONCEPTO_INSCRIPCION, date.today())

        Cuota.objects.get_or_create(
            alumno=instance.alumno,
            carrera=instance.carrera,
            mes=mes_inscripcion,
            anio=anio,
            defaults={
                "estado_id": ESTADO_PENDIENTE,
                "importe": importe,
            }
        )

    except Exception as e:
        # No romper el flujo de alta si falla la generación de cuota
        import logging
        logging.getLogger(__name__).warning(f"No se pudo generar cuota de inscripcion: {e}")
