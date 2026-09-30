"""
Resolución de destinatarios de un Mensaje.

Combina 3 formas de elegir alumnos (union entre ellas):
1. Selección manual (destino_deudores: lista de IDs de alumno).
2. Por carrera(s) (destino_carrera), siempre restringido a cursada activa.
3. Por filtros adicionales (filtros): deudor, egresado, ingresante de un año, localidad.
   Estos se combinan entre si con AND, y si vienen junto con destino_carrera se aplican
   sobre ese mismo grupo (ej: "deudores de la carrera X").
"""
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from alumnos.models import Alumno

ID_ESTADO_ACTIVO = 1
ID_ESTADO_FINALIZADO = 4
ESTADOS_CUOTA_DEUDA = [2, 3, 4]  # Pendiente, Vencida, Parcial (ctacte.constantes.ESTADOS_DEUDA)

LIMITE_CORREOS_DIARIO = 500  # cupo de una cuenta Gmail personal (SMTP)


def resolver_alumnos(destino_deudores=None, destino_carrera=None, filtros=None):
    """Devuelve un QuerySet[Alumno] con todos los destinatarios que matchean."""
    destino_deudores = destino_deudores or []
    destino_carrera = destino_carrera or []
    filtros = filtros or {}

    qs = Alumno.objects.none()

    if destino_deudores:
        qs = qs | Alumno.objects.filter(pk__in=destino_deudores)

    if destino_carrera or filtros:
        grupo = Alumno.objects.all()

        if destino_carrera:
            grupo = grupo.filter(
                carreras_cursadas__carrera_id__in=destino_carrera,
                carreras_cursadas__id_estado_id=ID_ESTADO_ACTIVO,
            )

        if filtros.get('solo_deudores'):
            grupo = grupo.filter(cuotas__estado_id__in=ESTADOS_CUOTA_DEUDA)

        if filtros.get('solo_egresados'):
            grupo = grupo.filter(carreras_cursadas__id_estado_id=ID_ESTADO_FINALIZADO)

        if filtros.get('ingresante_anio'):
            grupo = grupo.filter(carreras_cursadas__anio_ingreso=filtros['ingresante_anio'])

        if filtros.get('localidades'):
            grupo = grupo.filter(ciudad_id__in=filtros['localidades'])

        qs = qs | grupo

    return qs.distinct()


def monto_adeudado(alumno):
    """Saldo adeudado del alumno (cuotas Pendientes/Vencidas/Parciales,
    descontando lo ya pagado de las parciales), para usar en plantillas."""
    r = alumno.cuotas.filter(estado_id__in=ESTADOS_CUOTA_DEUDA).aggregate(
        total=Sum('importe'), pagado=Sum('importe_pagado')
    )
    return (r['total'] or 0) - (r['pagado'] or 0)


def correos_enviados_hoy():
    """
    Cuenta los MensajeEnvio en estado 'enviado' con fecha_envio de hoy (todos los mensajes).
    Usa un rango explícito de datetimes aware en vez de `__date` porque esa lookup
    depende de las tablas de zona horaria de MySQL (mysql_tzinfo_to_sql), que no
    están cargadas en este entorno y hacen que `__date` no matchee nada.
    """
    from .models import MensajeEnvio  # import local para evitar ciclo
    ahora_local = timezone.localtime()
    inicio_dia = ahora_local.replace(hour=0, minute=0, second=0, microsecond=0)
    fin_dia = inicio_dia + timedelta(days=1)
    return MensajeEnvio.objects.filter(
        estado='enviado', fecha_envio__gte=inicio_dia, fecha_envio__lt=fin_dia
    ).count()


def cupo_restante_hoy():
    return max(0, LIMITE_CORREOS_DIARIO - correos_enviados_hoy())
