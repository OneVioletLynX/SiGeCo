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
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from alumnos.models import Alumno
from carreras import estados

ID_ESTADO_ACTIVO = estados.ACTIVO
ID_ESTADO_FINALIZADO = estados.FINALIZADO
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


def formatear_monto(valor):
    """Importe como se escribe acá: 1.000 / 12.500,50 (sin decimales si son ,00)."""
    valor = Decimal(valor or 0).quantize(Decimal('0.01'))
    entero, _, decimales = f"{valor:,.2f}".partition('.')
    entero = entero.replace(',', '.')
    return entero if decimales == '00' else f"{entero},{decimales}"


def formatear_importe(valor):
    """Importe con el formato del sistema (design.md §12): $ 80.000,00."""
    valor = Decimal(valor or 0).quantize(Decimal('0.01'))
    entero, _, decimales = f"{valor:,.2f}".partition('.')
    return f"$ {entero.replace(',', '.')},{decimales}"


def cuotas_en_deuda(alumno):
    """Cuotas que debe el alumno, de la más vieja a la más nueva (el orden en
    que se cobran), con el mes ya resuelto."""
    from ctacte.constantes import clave_orden
    cuotas = list(alumno.cuotas.filter(estado_id__in=ESTADOS_CUOTA_DEUDA).select_related('mes'))
    cuotas.sort(key=lambda c: clave_orden(c.anio, c.mes_id))
    return cuotas


def texto_cuotas_adeudadas(cuotas):
    """'Inscripción 2026, Marzo 2026 y Abril 2026' (vacío si no debe nada)."""
    from ctacte.constantes import nombre_mes
    nombres = [f"{nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}" for c in cuotas]
    if len(nombres) <= 1:
        return ''.join(nombres)
    return f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def texto_vencimiento(cuotas):
    """Vencimiento de la cuota más vieja que debe (la primera que se cobra),
    como 10/03/2026. Vacío si no debe nada o si solo debe la inscripción."""
    from ctacte.constantes import vencimiento_de
    for c in cuotas:
        venc = vencimiento_de(c)
        if venc:
            return venc.strftime('%d/%m/%Y')
    return ''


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
