"""
Lógica de negocio de la cuenta corriente.

Toda regla de cobro vive acá (antes estaba repartida entre cobros.js y la
vista, y los importes los decidía el navegador):
  - qué cuotas se pueden pagar (orden consecutivo, más vieja primero; y
    por adelantado, los meses que faltan del ciclo en curso: COB-21)
  - cuánto vale cada una: toda cuota no pagada se cobra al precio vigente
    de su carrera, con la beca de la cursada (COB-20, CAR-21, COB-22)
  - recargo por mes atrasado, fijo o % según la carrera (manual, lo activa
    quien cobra; CAR-24)
  - reparto de un pago menor al total (de la más vieja a la más nueva)
  - anulación de pagos
  - generación mensual de cuotas y marcado de vencidas
Constantes en ctacte/constantes.py.
"""
import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from carreras.models import Carrera, CarreraCursada
from valores.models import Valor
from ctacte.models import Cuota, EstadoTarea, MesPago, Numerador, Pago, PagoDetalle, SaldoFavor
from ctacte.constantes import (
    MES_INSCRIPCION, MESES_VALIDOS, meses_cuota,
    ESTADO_PAGADA, ESTADO_PENDIENTE, ESTADO_VENCIDA, ESTADO_PARCIAL, ESTADOS_DEUDA,
    CONCEPTO_RECARGO, DIAS_FECHA_ATRAS, DIAS_ANULACION,
    NUMERADOR_RECIBO, TAREA_CUOTAS,
    clave_orden, fecha_referencia, fecha_vencimiento, esta_vencida, concepto_de_mes, nombre_mes,
    cuota_vencida, vencimiento_de, vencimiento_primera_cuota,
)

from carreras import estados as estados_cursada

CENTAVO = Decimal("0.01")
ID_ESTADO_CURSADA_ACTIVA = estados_cursada.ACTIVO


class ErrorCobro(Exception):
    """Error de validación de un cobro: el mensaje se muestra tal cual al usuario."""


def _dec(valor):
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def importe_texto(valor):
    """$ 80.000,00 — formato único de importes del sistema."""
    return "$ " + f"{_dec(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def es_admin(usuario):
    return getattr(usuario, "rol", None) == "ADMIN"


def nombre_usuario(usuario):
    if not usuario or not getattr(usuario, "id", None):
        return None
    nombre = f"{getattr(usuario, 'nombre', '')} {getattr(usuario, 'apellido', '')}".strip()
    return nombre or getattr(usuario, "username", None)


def q_vencidas(hoy=None, prefijo=""):
    """Filtro de cuotas cuyo vencimiento ya pasó (día configurado de su mes,
    corrido al lunes si cae en fin de semana). La inscripción no vence.
    `prefijo` permite usarlo desde otra tabla."""
    hoy = hoy or date.today()
    anio, mes = f"{prefijo}anio", f"{prefijo}mes_id"
    anterior = (hoy.replace(day=1) - timedelta(days=1))
    # Todo lo anterior al mes pasado ya venció; el mes pasado y el actual,
    # según su fecha (el corrimiento al lunes puede pasar al mes siguiente).
    q = Q(**{f"{anio}__lt": anterior.year}) | Q(**{anio: anterior.year, f"{mes}__lt": anterior.month})
    for ref in (anterior, hoy):
        if hoy > fecha_vencimiento(ref.year, ref.month):
            q |= Q(**{anio: ref.year, mes: ref.month})
    # Una cuota con vencimiento propio (primera cuota de quien se inscribió
    # pasado el vencimiento) se rige solo por esa fecha.
    propio = f"{prefijo}vencimiento"
    q = (q & Q(**{f"{propio}__isnull": True})) | Q(**{f"{propio}__lt": hoy})
    return q & ~Q(**{mes: MES_INSCRIPCION})


def q_sin_historica(prefijo=""):
    """COB-20 / REP-19: deja afuera la "deuda histórica" (cuotas del año
    configurado o anteriores, por defecto 2012): se puede cobrar, pero no
    entra en los indicadores ni en Deudores salvo que se pida."""
    from ctacte.constantes import anio_deuda_historica
    corte = anio_deuda_historica()
    return Q(**{f"{prefijo}anio__gt": corte}) if corte else Q()


# ---------------------------------------------------------------------------
# Valores vigentes
# ---------------------------------------------------------------------------

def valor_vigente(carrera_id, concepto_id, fecha=None):
    """Importe vigente de un concepto para una carrera a una fecha.
    Si no hay ninguno con fecha_inicio <= fecha, usa el más antiguo cargado
    (mismo criterio de fallback que /api/valores/vigente/)."""
    fecha = fecha or date.today()
    qs = Valor.objects.filter(id_carrera_id=carrera_id, id_concepto_id=concepto_id)
    valor = qs.filter(fecha_inicio__lte=fecha).order_by("-fecha_inicio", "-id_valor").first() \
        or qs.order_by("fecha_inicio", "id_valor").first()
    return _dec(valor.importe) if valor else Decimal("0")


def aplicar_beca(importe, beca, mes_id):
    """COB-22: la beca (%) descuenta la cuota mensual; no la inscripción."""
    beca = _dec(beca or 0)
    if not beca or mes_id == MES_INSCRIPCION:
        return _dec(importe)
    return _dec(_dec(importe) * (Decimal("100") - beca) / Decimal("100"))


def fecha_de_precio(anio, mes_id, hoy=None):
    """Fecha con la que se busca el precio de una cuota: hoy (COB-20: toda
    cuota no pagada vale lo vigente), salvo que la cuota sea de un mes o un
    año que todavía no empezó (inscripción para el ciclo siguiente, mes
    pagado por adelantado): ahí, el precio que rija en ese momento (CAR-08)."""
    hoy = hoy or date.today()
    return max(hoy, fecha_referencia(anio, mes_id))


def precio_cuota(carrera_id, mes_id, beca=0, hoy=None, anio=None):
    """Precio de una cuota de ese mes, con la beca de la cursada."""
    hoy = hoy or date.today()
    fecha = fecha_de_precio(anio, mes_id, hoy) if anio else hoy
    return aplicar_beca(valor_vigente(carrera_id, concepto_de_mes(mes_id), fecha), beca, mes_id)


def recargo_de(carrera, importe_cuota, hoy=None):
    """Recargo de una cuota atrasada (CAR-24): el valor vigente del concepto
    Recargo es un monto fijo o un porcentaje de la cuota, según la carrera."""
    valor = valor_vigente(carrera.pk, CONCEPTO_RECARGO, hoy or date.today())
    if valor <= 0:
        return Decimal("0")
    if getattr(carrera, "recargo_tipo", Carrera.RECARGO_FIJO) == Carrera.RECARGO_PORCENTAJE:
        return _dec(_dec(importe_cuota) * valor / Decimal("100"))
    return valor


def becas_de(alumno_id=None, carrera_id=None):
    """{(alumno_id, carrera_id): beca} de las cursadas con beca."""
    qs = CarreraCursada.objects.filter(beca_porcentaje__gt=0)
    if alumno_id:
        qs = qs.filter(alumno_id=alumno_id)
    if carrera_id:
        qs = qs.filter(carrera_id=carrera_id)
    return {(a, c): b for a, c, b in qs.values_list("alumno_id", "carrera_id", "beca_porcentaje")}


def actualizar_cuotas_al_precio_vigente(carrera_id=None, alumno_id=None, hoy=None):
    """COB-20 / CAR-21: las cuotas no pagadas (pendientes, vencidas y el
    total de las parciales) pasan al precio vigente de su carrera, con la
    beca de la cursada. Si lo ya pagado de una parcial alcanza el precio
    nuevo, queda Pagada. Las cuotas de una carrera sin precio no se tocan.
    No toca la deuda histórica. Corre al cambiar un precio o una beca, y todos los días (así un aumento
    programado para una fecha se aplica ese día). Devuelve cuántas cambió."""
    hoy = hoy or date.today()
    # La deuda histórica (años hasta anio_deuda_historica) conserva su importe
    # original: llevarla al precio de hoy la multiplicaba por 250.
    qs = Cuota.objects.filter(estado_id__in=ESTADOS_DEUDA).filter(q_sin_historica())
    if carrera_id:
        qs = qs.filter(carrera_id=carrera_id)
    if alumno_id:
        qs = qs.filter(alumno_id=alumno_id)
    becas = becas_de(alumno_id, carrera_id)
    precios = {}
    cambiadas = []
    for c in qs.only("pk", "alumno_id", "carrera_id", "mes_id", "anio", "importe", "importe_pagado", "estado_id"):
        clave = (c.carrera_id, concepto_de_mes(c.mes_id), fecha_de_precio(c.anio, c.mes_id, hoy))
        if clave not in precios:
            precios[clave] = valor_vigente(c.carrera_id, clave[1], clave[2])
        if precios[clave] <= 0:
            continue
        nuevo = aplicar_beca(precios[clave], becas.get((c.alumno_id, c.carrera_id)), c.mes_id)
        saldada = _dec(c.importe_pagado) >= nuevo
        if nuevo != _dec(c.importe) or saldada:
            c.importe = nuevo
            if saldada:
                c.estado_id = ESTADO_PAGADA
            cambiadas.append(c)
    Cuota.objects.bulk_update(cambiadas, ["importe", "estado"], batch_size=500)
    return len(cambiadas)


# ---------------------------------------------------------------------------
# Cuotas adeudadas
# ---------------------------------------------------------------------------

def cuotas_adeudadas(alumno_id, carrera_id):
    """Cuotas con deuda (pendiente/vencida/parcial) de una cursada, de la
    más vieja a la más nueva. Es el orden en que se tienen que pagar."""
    cuotas = list(
        Cuota.objects
        .filter(alumno_id=alumno_id, carrera_id=carrera_id, estado_id__in=ESTADOS_DEUDA)
        .select_related("mes")
    )
    cuotas.sort(key=lambda c: clave_orden(c.anio, c.mes_id))
    return cuotas


def importe_adeudado(cuota):
    """Lo que falta pagar de una cuota. Si la cuota quedó en $0 (carrera sin
    precio al generarla) se toma el precio vigente."""
    importe = _dec(cuota.importe)
    if importe <= 0:
        beca = CarreraCursada.objects.filter(alumno_id=cuota.alumno_id, carrera_id=cuota.carrera_id) \
            .values_list("beca_porcentaje", flat=True).first()
        importe = precio_cuota(cuota.carrera_id, cuota.mes_id, beca, anio=cuota.anio)
    return max(importe - _dec(cuota.importe_pagado), Decimal("0")), importe


def cuotas_adelantables(alumno_id, carrera_id, hoy=None):
    """COB-21: meses del ciclo en curso posteriores al actual que todavía no
    tienen cuota, como cuotas sin guardar (se crean al cobrarlas). Solo
    para una cursada activa que ya empezó a cursar. Sin descuento."""
    hoy = hoy or date.today()
    cursada = CarreraCursada.objects.filter(
        alumno_id=alumno_id, carrera_id=carrera_id, id_estado_id=ID_ESTADO_CURSADA_ACTIVA,
    ).first()
    if not cursada or cursada.anio_ingreso > hoy.year:
        return []
    existentes = set(Cuota.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id, anio=hoy.year)
                     .values_list("mes_id", flat=True))
    meses = {m.id_mes: m for m in MesPago.objects.filter(id_mes__in=meses_cuota())}
    salida = []
    for mes_id in meses_cuota():
        if mes_id <= hoy.month or mes_id in existentes or mes_id not in meses:
            continue
        importe = precio_cuota(carrera_id, mes_id, cursada.beca_porcentaje, hoy, anio=hoy.year)
        if importe <= 0:
            break       # sin precio cargado: no se puede adelantar
        salida.append(Cuota(alumno_id=alumno_id, carrera_id=carrera_id, mes=meses[mes_id], anio=hoy.year,
                            estado_id=ESTADO_PENDIENTE, importe=importe, importe_pagado=Decimal("0")))
    return salida


# ---------------------------------------------------------------------------
# Cotizar (sin guardar nada) — la usa el modal antes de confirmar
# ---------------------------------------------------------------------------

def saldo_a_favor(alumno_id, carrera_id):
    """Saldo a favor vigente del alumno en esa carrera (COB-25)."""
    from django.db.models import Sum
    total = (SaldoFavor.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id, anulado=False)
             .aggregate(t=Sum("importe"))["t"])
    return max(_dec(total or 0), Decimal("0"))


def saldos_a_favor(alumno_id):
    """{id_carrera: saldo} de las carreras del alumno con saldo a favor."""
    from django.db.models import Sum
    filas = (SaldoFavor.objects.filter(alumno_id=alumno_id, anulado=False)
             .values("carrera_id").annotate(t=Sum("importe")))
    return {f["carrera_id"]: _dec(f["t"]) for f in filas if _dec(f["t"]) > 0}


def cotizar(alumno_id, carrera_id, seleccion, con_recargo=False, hoy=None, usar_saldo=False):
    """
    seleccion: lista de {"mes": id_mes, "anio": año} elegidos en pantalla.
    Valida el orden consecutivo (tienen que ser las N cuotas adeudadas más
    viejas) y devuelve el detalle de importes. Lanza ErrorCobro si no es válido.
    """
    hoy = hoy or date.today()

    if not CarreraCursada.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id).exists():
        raise ErrorCobro("El alumno no cursa esa carrera.")
    if not seleccion:
        raise ErrorCobro("Seleccioná al menos una cuota.")

    pedidas = set()
    for item in seleccion:
        try:
            clave = (int(item["anio"]), int(item["mes"]))
        except (KeyError, TypeError, ValueError):
            raise ErrorCobro("Cada cuota debe indicar mes y año.")
        if clave[1] not in MESES_VALIDOS:
            raise ErrorCobro(f"Mes inválido: {clave[1]}.")
        if clave in pedidas:
            raise ErrorCobro("Hay una cuota repetida en la selección.")
        pedidas.add(clave)

    # Las adeudadas, de la más vieja a la más nueva, y después los meses del
    # ciclo en curso que se pueden pagar por adelantado (COB-21)
    adeudadas = cuotas_adeudadas(alumno_id, carrera_id) + cuotas_adelantables(alumno_id, carrera_id, hoy)
    primeras = adeudadas[:len(pedidas)]
    if len(primeras) < len(pedidas) or {(c.anio, c.mes_id) for c in primeras} != pedidas:
        raise ErrorCobro(
            "Las cuotas se pagan en orden: primero la más vieja adeudada "
            "(incluido el saldo de una cuota pagada en parte)."
        )

    carrera = Carrera.objects.get(pk=carrera_id)
    recargo_vigente = valor_vigente(carrera_id, CONCEPTO_RECARGO, hoy)
    # Cuotas cuyo recargo ya se cobró en un pago vigente (ej. un pago parcial
    # con recargo): al pagar el saldo no se vuelve a cobrar.
    recargo_cobrado = set(
        PagoDetalle.objects.filter(
            pago__id_alumno_id=alumno_id, carrera_id=carrera_id, id_concepto_id=CONCEPTO_RECARGO,
        ).values_list("anio_pago", "mes_id")
    ) if recargo_vigente > 0 else set()

    items = []
    for c in primeras:
        if c.mes_id != MES_INSCRIPCION and c.anio > hoy.year:
            raise ErrorCobro(f"No se pueden pagar meses de un ciclo futuro ({nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}).")
        saldo, total_cuota = importe_adeudado(c)
        if saldo <= 0:
            raise ErrorCobro(
                f"{nombre_mes(c.mes_id, c.mes.descripcion)} {c.anio}: la carrera no tiene precio "
                "cargado para ese período. Cargalo desde Carreras → Editar."
            )
        atrasada = cuota_vencida(c, hoy)
        sin_recargo_previo = (c.anio, c.mes_id) not in recargo_cobrado
        # Recargo que le corresponde a la cuota, se cobre o no
        recargo_posible = recargo_de(carrera, total_cuota, hoy) if (atrasada and sin_recargo_previo) else Decimal("0")
        recargo = recargo_posible if con_recargo else Decimal("0")
        items.append({
            "cuota": c,
            "mes": c.mes_id,
            "anio": c.anio,
            "descripcion": nombre_mes(c.mes_id, c.mes.descripcion),
            "vencimiento": vencimiento_de(c),
            "importe_cuota": total_cuota,
            "ya_pagado": _dec(c.importe_pagado),
            "saldo": saldo,
            "atrasada": atrasada,
            "recargo": recargo,
            "recargo_posible": recargo_posible,
            "adelanto": c.pk is None,
        })

    total_cuotas = sum((i["saldo"] for i in items), Decimal("0"))
    total_recargos = sum((i["recargo"] for i in items), Decimal("0"))
    total = total_cuotas + total_recargos
    # Saldo a favor (COB-25): si se usa, se descuenta de lo que hay que cobrar
    a_favor = saldo_a_favor(alumno_id, carrera_id)
    usado = min(a_favor, total) if usar_saldo else Decimal("0")
    return {
        "items": items,
        "total_cuotas": total_cuotas,
        "total_recargos": total_recargos,
        "total": total,
        "saldo_a_favor": a_favor,
        "saldo_usado": usado,
        "a_cobrar": total - usado,
        "recargo_vigente": recargo_vigente,
        "recargo_tipo": carrera.recargo_tipo,
        "recargo_posible": sum((i["recargo_posible"] for i in items), Decimal("0")),
        "hay_atrasadas": any(i["atrasada"] for i in items),
    }


def cotizacion_a_json(cot):
    return {
        "items": [{
            "mes": i["mes"], "anio": i["anio"], "descripcion": i["descripcion"],
            "vencimiento": i["vencimiento"].strftime("%d/%m/%Y") if i["vencimiento"] else None,
            "importe_cuota": float(i["importe_cuota"]), "ya_pagado": float(i["ya_pagado"]),
            "saldo": float(i["saldo"]), "atrasada": i["atrasada"], "recargo": float(i["recargo"]),
            "recargo_posible": float(i["recargo_posible"]), "adelanto": i["adelanto"],
        } for i in cot["items"]],
        "total_cuotas": float(cot["total_cuotas"]),
        "total_recargos": float(cot["total_recargos"]),
        "total": float(cot["total"]),
        "recargo_vigente": float(cot["recargo_vigente"]),
        "recargo_tipo": cot["recargo_tipo"],
        "recargo_posible": float(cot["recargo_posible"]),
        "hay_atrasadas": cot["hay_atrasadas"],
        "saldo_a_favor": float(cot["saldo_a_favor"]),
        "saldo_usado": float(cot["saldo_usado"]),
        "a_cobrar": float(cot["a_cobrar"]),
    }


# ---------------------------------------------------------------------------
# Registrar pago
# ---------------------------------------------------------------------------

def fecha_minima_pago(usuario=None, hoy=None):
    """Fecha más vieja con la que este usuario puede fechar un pago
    (None = sin tope: solo el rol ADMIN)."""
    if es_admin(usuario):
        return None
    return (hoy or timezone.localdate()) - timedelta(days=DIAS_FECHA_ATRAS)


def _fecha_pago(fecha_str, ahora, usuario=None):
    """Fecha del pago: hoy (con la hora actual) o un día anterior elegido.
    Fechar hacia atrás tiene un tope de DIAS_FECHA_ATRAS días, salvo para
    ADMIN: un pago con fecha de un mes ya cerrado cambia su recaudación."""
    if not fecha_str:
        return ahora
    try:
        fecha = date.fromisoformat(str(fecha_str))
    except ValueError:
        raise ErrorCobro("Fecha de pago inválida.")
    hoy = timezone.localdate()
    if fecha > hoy:
        raise ErrorCobro("La fecha de pago no puede ser futura.")
    if fecha == hoy:
        return ahora
    minima = fecha_minima_pago(usuario, hoy)
    if minima and fecha < minima:
        raise ErrorCobro(
            f"La fecha de pago no puede ser anterior al {minima.strftime('%d/%m/%Y')} "
            f"({DIAS_FECHA_ATRAS} días). Un pago más viejo lo tiene que cargar un administrador."
        )
    return timezone.make_aware(datetime.combine(fecha, time(12, 0)))


def siguiente_numero(clave):
    """Próximo número correlativo. Tiene que llamarse dentro de una
    transacción: la fila queda bloqueada hasta que termina."""
    Numerador.objects.get_or_create(clave=clave)
    numerador = Numerador.objects.select_for_update().get(clave=clave)
    numerador.ultimo += 1
    numerador.save(update_fields=["ultimo"])
    return numerador.ultimo


@transaction.atomic
def registrar_pago(*, alumno, carrera_id, metodo, seleccion, con_recargo=False,
                   importe=None, fecha_pago=None, nro_comprobante=None,
                   observacion=None, usuario=None, usuario_nombre=None,
                   usar_saldo=False, dejar_a_favor=False):
    """
    Registra un cobro. Si `importe` es menor al total, se reparte de la cuota
    más vieja a la más nueva: las que se cubren quedan Pagadas, la última que
    alcance queda Parcial (con saldo) y las siguientes NO entran en el pago.
    El recargo de cada cuota que entra se cobra completo, antes que su saldo
    (el de las que no entran no se cobra ni se descuenta del importe).

    Saldo a favor (COB-25, decidido el 2026-12-11):
    - `usar_saldo`: el saldo a favor de la cursada se suma al importe para
      cubrir las cuotas (se puede cobrar $0 si el saldo alcanza);
    - `dejar_a_favor`: lo que se cobra de más queda a favor del alumno en esa
      carrera. Sin el tilde, cobrar de más es un error, como antes.
    `importe_total` del pago es siempre la plata que entró ese día (la caja y
    la recaudación suman eso); los detalles, lo aplicado a cada cuota.
    """
    # Bloquea las cuotas de la cursada hasta el fin de la transacción: dos
    # cobros simultáneos de la misma cuota (dos cajas, dos pestañas) leían el
    # mismo saldo y quedaban los dos pagos con un solo importe_pagado.
    list(Cuota.objects.select_for_update()
         .filter(alumno_id=alumno.id_alumno, carrera_id=carrera_id)
         .values_list("pk", flat=True))
    if not getattr(metodo, "activo", True):
        raise ErrorCobro(f"El método de pago «{metodo.descripcion}» está dado de baja.")
    list(SaldoFavor.objects.select_for_update()
         .filter(alumno_id=alumno.id_alumno, carrera_id=carrera_id).values_list("pk", flat=True))
    cot = cotizar(alumno.id_alumno, carrera_id, seleccion, con_recargo, usar_saldo=usar_saldo)

    total = cot["total"]
    usado = cot["saldo_usado"]
    a_cobrar = cot["a_cobrar"]
    if importe in (None, ""):
        importe = a_cobrar
    try:
        importe = _dec(importe)
    except Exception:
        raise ErrorCobro("Importe inválido.")
    if importe < 0 or (importe == 0 and usado == 0):
        raise ErrorCobro("El importe tiene que ser mayor a $0.")
    if importe == 0 and a_cobrar > 0:
        raise ErrorCobro("El saldo a favor no alcanza: escribí el importe que se cobra.")
    excedente = Decimal("0")
    if importe > a_cobrar:
        if not dejar_a_favor:
            raise ErrorCobro(f"El importe no puede superar el total adeudado seleccionado ({importe_texto(a_cobrar)}).")
        excedente = importe - a_cobrar

    # Reparto de la cuota más vieja a la más nueva: primero el recargo de la
    # cuota y después su saldo. Antes se descontaban los recargos de TODAS las
    # seleccionadas pero solo se cobraban los de las que entraban, y la
    # diferencia no quedaba en el pago (importe_total < importe cobrado).
    disponible = importe + usado - excedente
    aplicaciones = []
    for item in cot["items"]:
        if disponible <= 0:
            break
        if disponible <= item["recargo"]:
            raise ErrorCobro(
                f"El importe no alcanza a cubrir el recargo de {item['descripcion']} {item['anio']} "
                "y parte de su cuota."
            )
        disponible -= item["recargo"]
        aplicado = min(item["saldo"], disponible)
        disponible -= aplicado
        aplicaciones.append((item, aplicado))
    if not aplicaciones:
        raise ErrorCobro("El importe no alcanza para ninguna cuota.")

    # Los recargos solo de las cuotas que efectivamente entran en el pago
    recargos = sum((it["recargo"] for it, _ in aplicaciones), Decimal("0"))
    aplicado_total = sum((a for _, a in aplicaciones), Decimal("0")) + recargos
    # Plata que entró: lo aplicado, menos lo que cubrió el saldo a favor, más lo que quedó a favor
    importe_total = aplicado_total - usado + excedente

    # Recargo que correspondía a las cuotas que entran y no se cobró
    recargo_no_cobrado = sum((it["recargo_posible"] - it["recargo"] for it, _ in aplicaciones), Decimal("0"))

    ahora = timezone.now()
    pago = Pago.objects.create(
        id_alumno=alumno,
        id_metodo_pago=metodo,
        fecha_pago=_fecha_pago(fecha_pago, ahora, usuario),
        fecha_registro=ahora,
        importe_total=importe_total,
        nro_recibo=siguiente_numero(NUMERADOR_RECIBO),
        nro_comprobante=(nro_comprobante or "").strip()[:50] or None,
        observacion=(observacion or "").strip()[:255] or None,
        registrado_por=usuario_nombre or nombre_usuario(usuario),
        registrado_por_usuario=getattr(usuario, "id", None),
        recargo_no_cobrado=recargo_no_cobrado,
    )

    for item, aplicado in aplicaciones:
        c = item["cuota"]
        if c.pk is None:
            c.save()        # mes pagado por adelantado: la cuota se crea ahora (COB-21)
        PagoDetalle.objects.create(
            pago=pago, carrera_id=carrera_id, mes_id=c.mes_id, anio_pago=c.anio,
            id_concepto_id=concepto_de_mes(c.mes_id), importe=aplicado, cuota=c,
        )
        if item["recargo"] > 0:
            PagoDetalle.objects.create(
                pago=pago, carrera_id=carrera_id, mes_id=c.mes_id, anio_pago=c.anio,
                id_concepto_id=CONCEPTO_RECARGO, importe=item["recargo"], cuota=c,
            )
        if _dec(c.importe) <= 0:
            c.importe = item["importe_cuota"]   # la cuota se había generado en $0
        c.importe_pagado = _dec(c.importe_pagado) + aplicado
        c.estado_id = ESTADO_PAGADA if c.importe_pagado >= _dec(c.importe) else ESTADO_PARCIAL
        c.save(update_fields=["importe", "importe_pagado", "estado"])

    for monto in (-usado, excedente):
        if monto:
            SaldoFavor.objects.create(alumno=alumno, carrera_id=carrera_id, pago=pago, importe=monto, fecha=ahora)

    parcial = any(a < it["saldo"] for it, a in aplicaciones)
    excluidas = len(cot["items"]) - len(aplicaciones)
    return pago, {
        "saldo_usado": float(usado),
        "saldo_a_favor_nuevo": float(excedente),
        "saldo_a_favor": float(saldo_a_favor(alumno.id_alumno, carrera_id)),
        "parcial": parcial,
        "cuotas_no_incluidas": excluidas,
        "recargo_no_cobrado": float(recargo_no_cobrado),
    }


# ---------------------------------------------------------------------------
# Anular pago
# ---------------------------------------------------------------------------

def _estado_sin_pago(cuota, hoy):
    if cuota.importe_pagado > 0:
        return ESTADO_PARCIAL
    return ESTADO_VENCIDA if cuota_vencida(cuota, hoy) else ESTADO_PENDIENTE


def puede_anular(pago, usuario=None, hoy=None):
    """(True, None) o (False, motivo). Quien no es ADMIN solo anula pagos
    de los últimos DIAS_ANULACION días: anular uno viejo deja una cuota
    impaga en el medio de otras ya pagadas y cambia un mes cerrado."""
    if pago.anulado:
        return False, "El pago ya está anulado."
    if es_admin(usuario):
        return True, None
    referencia = pago.fecha_registro or pago.fecha_pago
    if referencia:
        dias = ((hoy or timezone.localdate()) - timezone.localtime(referencia).date()).days
        if dias > DIAS_ANULACION:
            return False, (
                f"El pago tiene más de {DIAS_ANULACION} días: solo lo puede anular un administrador."
            )
    return True, None


def _cuota_de_detalle(det, alumno_id):
    """Cuota a la que se aplicó un detalle: por su vínculo o, en los pagos
    anteriores a ese campo, por alumno + carrera + mes + año."""
    base = Cuota.objects.select_for_update()
    if det.cuota_id:
        return base.filter(pk=det.cuota_id).first()
    return base.filter(alumno_id=alumno_id, carrera_id=det.carrera_id,
                       mes_id=det.mes_id, anio=det.anio_pago).first()


@transaction.atomic
def anular_pago(pago, motivo, usuario_nombre=None, usuario=None):
    """Anula un pago (no lo borra): revierte lo aplicado a cada cuota y deja
    constancia de motivo, usuario y fecha. Los recargos no afectan cuotas.
    Devuelve el pago con `avisos_anulacion`: cosas que quien anula tiene que
    saber (detalles sin cuota, cuotas posteriores que quedan pagadas)."""
    # Se relee bloqueado: dos anulaciones simultáneas del mismo pago pasaban
    # las dos este chequeo y revertían las cuotas dos veces.
    ya_anulado = Pago.todos.select_for_update().filter(pk=pago.pk).values_list("anulado", flat=True).first()
    if pago.anulado or ya_anulado:
        raise ErrorCobro("El pago ya está anulado.")
    permitido, motivo_rechazo = puede_anular(pago, usuario)
    if not permitido:
        raise ErrorCobro(motivo_rechazo)
    motivo = (motivo or "").strip()
    if len(motivo) < 3:
        raise ErrorCobro("Indicá el motivo de la anulación.")

    # Saldo a favor (COB-25): si este cobro dejó saldo y ya se usó en otro,
    # primero hay que anular ese otro (si no, el saldo quedaría negativo).
    movimientos = list(SaldoFavor.objects.select_for_update().filter(pago=pago, anulado=False))
    for mov in movimientos:
        if mov.importe > 0 and saldo_a_favor(mov.alumno_id, mov.carrera_id) < mov.importe:
            raise ErrorCobro(
                "El saldo a favor que dejó este cobro ya se usó en un cobro posterior. "
                "Anulá primero ese cobro."
            )

    hoy = timezone.localdate()
    avisos = []
    reabiertas = []
    for det in PagoDetalle.todos.filter(pago=pago).exclude(id_concepto_id=CONCEPTO_RECARGO).select_related("mes"):
        cuota = _cuota_de_detalle(det, pago.id_alumno_id)
        if not cuota:
            # Antes se salteaba sin avisar: el pago quedaba anulado y nadie
            # se enteraba de que no había cuota para dejar adeudada.
            avisos.append(
                f"No se encontró la cuota de {nombre_mes(det.mes_id, det.mes.descripcion)} {det.anio_pago}: "
                "no quedó ninguna cuota adeudada por ese ítem."
            )
            continue
        cuota.importe_pagado = max(_dec(cuota.importe_pagado) - _dec(det.importe), Decimal("0"))
        cuota.estado_id = _estado_sin_pago(cuota, hoy)
        cuota.save(update_fields=["importe_pagado", "estado"])
        reabiertas.append(cuota)

    # Cuotas posteriores de la misma cursada que siguen pagadas: la cuenta
    # queda con un hueco (se permite, pero se avisa).
    for cuota in reabiertas:
        posteriores = [
            c for c in Cuota.objects.filter(alumno_id=cuota.alumno_id, carrera_id=cuota.carrera_id)
            .exclude(estado_id__in=(ESTADO_PENDIENTE, ESTADO_VENCIDA))
            if clave_orden(c.anio, c.mes_id) > clave_orden(cuota.anio, cuota.mes_id) and c.pk != cuota.pk
            and _dec(c.importe_pagado) > 0
        ]
        if posteriores:
            avisos.append(
                "Hay cuotas posteriores que siguen pagadas: la cuenta queda con una cuota "
                "adeudada en el medio."
            )
            break

    for mov in movimientos:
        mov.anulado = True
        mov.save(update_fields=["anulado"])
        avisos.append(
            f"Se quitó el saldo a favor de {importe_texto(mov.importe)} que había dejado este cobro."
            if mov.importe > 0 else
            f"El alumno recupera {importe_texto(-mov.importe)} de saldo a favor que se había usado en este cobro."
        )

    pago.anulado = True
    pago.motivo_anulacion = motivo[:255]
    pago.fecha_anulacion = timezone.now()
    pago.anulado_por = usuario_nombre or nombre_usuario(usuario)
    pago.anulado_por_usuario = getattr(usuario, "id", None)
    pago.save(update_fields=["anulado", "motivo_anulacion", "fecha_anulacion", "anulado_por", "anulado_por_usuario"])
    pago.avisos_anulacion = avisos
    return pago


# ---------------------------------------------------------------------------
# Generación mensual de cuotas y vencimientos
# ---------------------------------------------------------------------------

def cursadas_del_mes(anio, mes):
    """Cursadas activas a las que les corresponde la cuota de ese mes."""
    # Las cursadas que empiezan en un año posterior (alta en octubre para el
    # ciclo siguiente) no generan cuotas del año en curso: solo su inscripción.
    # Al completar un mes anterior tampoco entra quien se inscribió después de
    # ese mes: no cursaba todavía.
    ultimo_dia = date(anio, mes, calendar.monthrange(anio, mes)[1])
    return CarreraCursada.objects.filter(
        id_estado_id=ID_ESTADO_CURSADA_ACTIVA,
    ).exclude(anio_ingreso__gt=anio).exclude(inscripcion__gt=ultimo_dia)


def generar_cuotas_mes(anio=None, mes=None):
    """
    Genera las cuotas del mes para todas las cursadas activas. Idempotente
    (get_or_create). Solo meses del ciclo (configurable; Marzo-Diciembre por defecto).
    """
    hoy = date.today()
    anio = anio or hoy.year
    mes = mes or hoy.month

    if mes not in meses_cuota():
        return {"generadas": 0, "motivo": f"{nombre_mes(mes, MesPago.objects.filter(id_mes=mes).values_list('descripcion', flat=True).first())} no es un mes del ciclo lectivo."}

    mes_obj = MesPago.objects.filter(id_mes=mes).first()
    if not mes_obj:
        return {"generadas": 0, "motivo": f"Mes con id={mes} no está configurado en MesPago."}

    # Solo importa el estado de la CURSADA: una carrera dada de baja no admite
    # alumnos nuevos, pero los que ya la cursan siguen generando cuotas (lo que
    # promete el modal de baja de Carreras) salvo que se los inactive también.
    cursadas = cursadas_del_mes(anio, mes).select_related("alumno", "carrera")

    estado = ESTADO_VENCIDA if esta_vencida(anio, mes, hoy) else ESTADO_PENDIENTE
    precios = {}
    generadas = 0
    for cc in cursadas:
        # Precio de hoy (COB-20: una cuota no pagada vale lo vigente) con la beca
        if cc.carrera_id not in precios:
            precios[cc.carrera_id] = valor_vigente(cc.carrera_id, concepto_de_mes(mes), fecha_de_precio(anio, mes, hoy))
        importe = aplicar_beca(precios[cc.carrera_id], cc.beca_porcentaje, mes)
        becada_total = precios[cc.carrera_id] > 0 and importe <= 0
        # Quien se inscribió pasado el vencimiento del mes: esa cuota vence
        # el mes siguiente (no nace vencida ni lleva recargo).
        propio = vencimiento_primera_cuota(anio, mes, cc.inscripcion)
        estado_cuota = estado
        if propio:
            estado_cuota = ESTADO_VENCIDA if hoy > propio else ESTADO_PENDIENTE
        _, creada = Cuota.objects.get_or_create(
            alumno=cc.alumno, carrera=cc.carrera, mes=mes_obj, anio=anio,
            defaults={"estado_id": ESTADO_PAGADA if becada_total else estado_cuota, "importe": importe,
                      "vencimiento": propio},
        )
        if creada:
            generadas += 1

    return {"generadas": generadas}


def estado_generacion(hoy=None):
    """Meses del ciclo del año en curso (hasta el mes actual) con cuántas
    cuotas tienen generadas, y la última corrida de la tarea diaria.
    La tarea solo genera el mes en curso: si el servidor estuvo apagado un mes
    entero, ese mes no se generó y hay que completarlo a mano desde Cobros."""
    hoy = hoy or date.today()
    conteo = {}
    ciclo = meses_cuota()
    for mes_id in Cuota.objects.filter(anio=hoy.year, mes_id__in=ciclo).values_list("mes_id", flat=True):
        conteo[mes_id] = conteo.get(mes_id, 0) + 1
    nombres = dict(MesPago.objects.filter(id_mes__in=ciclo).values_list("id_mes", "descripcion"))
    meses = [{
        "mes": m, "descripcion": nombres.get(m, str(m)), "cuotas": conteo.get(m, 0),
    } for m in ciclo if m <= hoy.month]
    tarea = EstadoTarea.objects.filter(clave=TAREA_CUOTAS).first()
    return {
        "anio": hoy.year,
        "meses": meses,
        # Sin nadie cursando ese mes (instalación nueva) no falta generar nada
        "faltantes": [m for m in meses if m["cuotas"] == 0 and cursadas_del_mes(hoy.year, m["mes"]).exists()],
        "ultima_ejecucion": tarea.ultima_ejecucion if tarea else None,
        "ultima_ok": tarea.ok if tarea else None,
        "ultimo_detalle": tarea.detalle if tarea else "",
    }


def completar_cuotas_sin_precio(hoy=None):
    """Compatibilidad: hoy lo hace actualizar_cuotas_al_precio_vigente (las
    cuotas en $0 también pasan al precio vigente si la carrera ya lo tiene)."""
    return actualizar_cuotas_al_precio_vigente(hoy=hoy)


def marcar_vencidas(hoy=None):
    """Pasa a 'Vencida' las cuotas Pendientes cuyo vencimiento ya pasó. Las Parciales conservan su estado (ya muestran el saldo).
    Una sola consulta (antes actualizaba las cuotas de a una)."""
    hoy = hoy or date.today()
    return Cuota.objects.filter(q_vencidas(hoy), estado_id=ESTADO_PENDIENTE).update(estado_id=ESTADO_VENCIDA)


def tarea_diaria(hoy=None):
    """Lo que corre una vez por día el hilo de ctacte.apps: genera las cuotas
    del mes (si es del ciclo), marca las vencidas y pasa las cuotas no
    pagadas al precio vigente (incluye las que quedaron en $0 y los aumentos
    programados que empiezan hoy). Deja registrada la corrida (EstadoTarea)."""
    hoy = hoy or date.today()
    resultado = {"generadas": 0, "vencidas": 0, "sin_precio": 0}
    try:
        if hoy.month in meses_cuota():
            resultado["generadas"] = generar_cuotas_mes(hoy.year, hoy.month).get("generadas", 0)
        resultado["vencidas"] = marcar_vencidas(hoy)
        resultado["sin_precio"] = actualizar_cuotas_al_precio_vigente(hoy=hoy)
    except Exception as e:
        registrar_tarea(False, f"Error: {e}")
        raise
    registrar_tarea(True, f"{resultado['generadas']} generadas, {resultado['vencidas']} vencidas, "
                          f"{resultado['sin_precio']} al precio vigente")
    return resultado


def registrar_tarea(ok, detalle):
    try:
        EstadoTarea.objects.update_or_create(
            clave=TAREA_CUOTAS,
            defaults={"ultima_ejecucion": timezone.now(), "ok": ok, "detalle": str(detalle)[:255]},
        )
    except Exception:
        pass    # el registro de la corrida no puede tirar abajo la tarea
