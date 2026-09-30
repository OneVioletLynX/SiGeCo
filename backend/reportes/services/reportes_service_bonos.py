import datetime
from django.db.models import Sum, Count, F, Q
from django.utils import timezone

# Importaciones necesarias
from carreras.models import Carrera
from ctacte.models import PagoDetalle
from valores.models import Concepto, Valor


def _rango_de_fechas(fecha_desde, fecha_hasta):
    """
    Rango de datetimes aware para filtrar `fecha_pago__gte`/`__lt` en vez de
    `fecha_pago__date__range=...`. El lookup `__date` con USE_TZ=True depende de
    las tablas de zona horaria de MySQL (mysql_tzinfo_to_sql), que no están
    cargadas en este entorno y hacen que `__date` no matchee nada (mismo bug ya
    encontrado y corregido en mensajes/, contabilidad_repo.py y administrativo_service.py).
    """
    inicio = timezone.make_aware(datetime.datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day))
    fin = timezone.make_aware(datetime.datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day)) + datetime.timedelta(days=1)
    return inicio, fin


def bonos_por_carrera_data(fecha_desde, fecha_hasta):
    # 1. IDENTIFICAR CONCEPTOS CLAVE
    CONCEPTO_CUOTA_ID = 1
    CONCEPTO_INSCRIPCION_ID = 4  # valores_concepto: 2 es "Recargo", no Inscripcion (bug real corregido acá)
    
    # 2. OBTENER VALORES BASE DE LA CUOTA POR CARRERA
    valor_cuota_por_carrera = {}
    for carrera in Carrera.objects.all():
        # Consulta para Valor sigue usando la relación normal de Django: id_concepto__id_concepto
        valor_obj = Valor.objects.filter(
            id_carrera=carrera,
            id_concepto__id_concepto=CONCEPTO_CUOTA_ID,
            fecha_inicio__lte=fecha_hasta 
        ).order_by('-fecha_inicio', '-id_valor').first()
        
        valor_cuota_por_carrera[carrera.id_carrera] = float(valor_obj.importe) if valor_obj else 0.00
    
    
    # 3. CONSOLIDAR RESULTADOS POR CARRERA
    
    # Pre-cargar solo las relaciones de carrera y alumno necesarias
    carreras_existentes = Carrera.objects.all().order_by('descripcion').prefetch_related(
        'alumnos_cursando__alumno'
    )
    final_report = []

    for carrera in carreras_existentes:
        carrera_desc = carrera.descripcion
        carrera_id = carrera.id_carrera

        # Obtenemos los IDs de los alumnos activos de esta carrera
        alumnos_de_la_carrera = carrera.alumnos_cursando.filter(id_estado__pk=1).values_list('alumno_id', flat=True)
        
        # 🟢 CORRECCIÓN: Evitamos select_related y uniones complejas
        # El queryset base solo filtra por pago y alumno
        inicio_rango, fin_rango = _rango_de_fechas(fecha_desde, fecha_hasta)
        detalles_carrera_en_rango = PagoDetalle.objects.filter(
            pago__fecha_pago__gte=inicio_rango,
            pago__fecha_pago__lt=fin_rango,
            pago__id_alumno_id__in=alumnos_de_la_carrera
        )
        
        valor_base_cuota = valor_cuota_por_carrera.get(carrera_id, 0.00)

        # --- A. CÁLCULO de CUOTAS/BONOS y VENCIDOS ---
        
        # ✅ USAMOS id_concepto DIRECTAMENTE (Asumimos que la columna en la BD es 'id_concepto')
        cuotas_qs = detalles_carrera_en_rango.filter(id_concepto=CONCEPTO_CUOTA_ID)
        
        bonos_cobrados_count = cuotas_qs.count()
        # Nota: Coalesce(Sum('importe'), 0.00) tira FieldError ("mixed types:
        # DecimalField, FloatField") porque 'importe' es Decimal y el literal
        # 0.00 es float — Django no puede inferir un output_field común. `or 0`
        # es el patrón que ya usa el resto del módulo (contabilidad_repo.py).
        monto_cuotas_pagadas = float(cuotas_qs.aggregate(sum_importe=Sum('importe'))['sum_importe'] or 0)
        
        # Monto de Vencidos/Recargos = Monto pagado - (Valor Base * Cantidad)
        monto_base_teorico = valor_base_cuota * bonos_cobrados_count
        monto_vencidos = max(0.00, monto_cuotas_pagadas - monto_base_teorico)


        # --- B. CÁLCULO de INSCRIPCIONES ---
        
        # ✅ USAMOS id_concepto DIRECTAMENTE
        inscripciones_qs = detalles_carrera_en_rango.filter(id_concepto=CONCEPTO_INSCRIPCION_ID)
        monto_inscripciones = float(inscripciones_qs.aggregate(sum_importe=Sum('importe'))['sum_importe'] or 0)
        

        # --- C. TOTALIZACIÓN ---
        
        total_cobrado_carrera = monto_cuotas_pagadas + monto_inscripciones
        
        final_report.append({
            'carrera': carrera_desc,
            'bonos_cobrados': bonos_cobrados_count,
            'monto_bonos_total': monto_cuotas_pagadas,
            'vencidos': monto_vencidos,             
            'inscripciones': monto_inscripciones,    
            'total_cobrado': total_cobrado_carrera,
        })
        
    return final_report