"""
Datos ficticios para mostrar el sistema (comando `cargar_demo`).

Arma un instituto inventado: carreras con historial de precios, alumnos en todas
las situaciones (al día, deudores, becados, egresados, bajas, ingresantes) y sus
cobros. Las fechas se calculan desde el día en que se carga, así que sirve en
cualquier momento del año.

Nada apunta a personas reales: los correos son de example.com (dominio
reservado, no recibe), los teléfonos empiezan con 1 (no se asignan) y los DNI
están fuera del rango que se usa. Los únicos contactos reales son los que se
pasan a mano como integrantes, para mostrar un envío.

Los pagos históricos se guardan directo (el servicio de cobros trabaja siempre
con la fecha de hoy) cuidando las mismas reglas; los de hoy pasan por
`services.registrar_pago`, como los de la pantalla.
"""
import random
import unicodedata
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from alumnos.models import Alumno
from carreras import estados
from carreras.models import Carrera, CarreraCursada, HistorialEstado, MotivoBaja
from geografia.models import Localidad
from valores.models import Valor

from . import services
from .constantes import (
    CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO, ESTADO_PAGADA, ESTADO_PARCIAL,
    ESTADO_PENDIENTE, ESTADO_VENCIDA, MES_INSCRIPCION, NUMERADOR_RECIBO,
    concepto_de_mes, cuota_vencida, fecha_vencimiento, meses_cuota, vencimiento_de,
    vencimiento_primera_cuota,
)
from .models import Cuota, EstadoTarea, MetodoPago, Numerador, Pago, PagoDetalle, SaldoFavor

# Marca que deja la carga. Sin ella no se borra nada (ver borrar()).
MARCA = "datos_demo"
SEMILLA = 2027
ALUMNOS = 60

# nombre, años, título, modalidad, color, tipo de recargo, recargo, cuota de hoy
CARRERAS = [
    ("Tecnicatura en Enfermería", 3, "Técnico Superior en Enfermería", "PRESENCIAL", "#0a6982",
     Carrera.RECARGO_FIJO, 5000, 80000),
    ("Tecnicatura en Administración de Empresas", 3, "Técnico Superior en Administración de Empresas",
     "SEMIPRESENCIAL", "#b45309", Carrera.RECARGO_PORCENTAJE, 10, 72000),
    ("Profesorado de Inglés", 4, "Profesor de Inglés", "PRESENCIAL", "#7c3aed",
     Carrera.RECARGO_FIJO, 4000, 68000),
    ("Tecnicatura en Desarrollo de Software", 3, "Técnico Superior en Desarrollo de Software", "VIRTUAL",
     "#15803d", Carrera.RECARGO_PORCENTAJE, 8, 90000),
]
AUMENTO = Decimal("1.18")       # por semestre

MUJERES = ["Lucía", "Martina", "Camila", "Sofía", "Valentina", "Julieta", "Agustina", "Milagros", "Florencia",
           "Rocío", "Carolina", "Daniela", "Brenda", "Micaela", "Paula"]
VARONES = ["Mateo", "Joaquín", "Franco", "Nicolás", "Lautaro", "Bruno", "Gonzalo", "Ezequiel", "Facundo",
           "Ramiro", "Leandro", "Maximiliano", "Ignacio", "Emiliano", "Tomás"]
APELLIDOS = ["Acosta", "Benítez", "Cabrera", "Domínguez", "Escobar", "Ferreyra", "Giménez", "Herrera", "Ibarra",
             "Juárez", "Ledesma", "Maldonado", "Navarro", "Ojeda", "Peralta", "Quiroga", "Ríos", "Sosa",
             "Tolosa", "Vega"]
CALLES = ["San Martín", "Belgrano", "Rivadavia", "Sarmiento", "Mitre", "9 de Julio"]
LOCALIDADES = ["Marcos Juárez", "Marcos Juárez", "Marcos Juárez", "Leones", "General Roca", "Inriville",
               "Corral de Bustos", "Bell Ville"]


def _plano(texto):
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower().replace(" ", "")


def _momento(fecha, hora=12, minuto=0):
    return timezone.make_aware(datetime.combine(fecha, time(hora, minuto)))


def tiene_datos():
    """True si la base ya tiene carreras, alumnos, cuotas o cobros."""
    return (Alumno.objects.exists() or Carrera.objects.exists() or Cuota.objects.exists()
            or Pago.todos.exists())


def es_demo():
    return EstadoTarea.objects.filter(clave=MARCA).exists()


@transaction.atomic
def borrar():
    """Vacía una base de demostración para volver a cargarla. Se niega si la
    base no tiene la marca que deja la carga. La auditoría y los usuarios quedan."""
    from mensajes.models import Mensaje
    if not es_demo():
        raise ValueError("La base no tiene datos de demostración.")
    SaldoFavor.objects.all().delete()
    PagoDetalle.todos.all().delete()
    Pago.todos.all().delete()
    Cuota.objects.all().delete()
    Mensaje.objects.all().delete()
    CarreraCursada.objects.all().delete()       # y su historial
    Alumno.objects.all().delete()               # y sus documentos
    Carrera.objects.all().delete()              # y sus precios
    Numerador.objects.filter(clave=NUMERADOR_RECIBO).delete()
    EstadoTarea.objects.filter(clave=MARCA).delete()


class Cargador:

    def __init__(self, hoy, integrantes=(), usuario=None):
        self.hoy = hoy
        self.ayer = hoy - timedelta(days=1)
        self.integrantes = list(integrantes)
        self.usuario = usuario
        self.azar = random.Random(SEMILLA)
        self.ciclo = meses_cuota()
        # Último ciclo lectivo que empezó (en enero y febrero, el del año pasado)
        self.anio = hoy.year if hoy.month >= self.ciclo[0] else hoy.year - 1
        self.precios = {}
        self.pagos = []

    @transaction.atomic
    def cargar(self):
        if tiene_datos():
            raise ValueError("La base ya tiene carreras, alumnos o cobros.")
        self._carreras()
        self._alumnos()
        self._cursadas()
        self._cuotas()
        self._guardar_pagos()
        self._cobros_de_hoy()
        self._plantillas()
        EstadoTarea.objects.create(clave=MARCA, ultima_ejecucion=timezone.now(), detalle="Datos ficticios")
        return self.resumen()

    def _quien(self):
        return services.nombre_usuario(self.usuario) or "Secretaría"

    # ---- Carreras y precios ----

    def _carreras(self):
        inicios = [date(a, m, 1) for a in range(self.anio - 4, self.anio + 1) for m in (2, 8)]
        inicios = [f for f in inicios if f < self.hoy]
        self.carreras = []
        for nombre, anios, titulo, modalidad, color, tipo, recargo, cuota in CARRERAS:
            c = Carrera.objects.create(
                descripcion=nombre, duracion=f"{anios} años", titulo=titulo, modalidad=modalidad, color=color,
                recargo_tipo=tipo, id_estado_id=estados.ACTIVO)
            c.anios, c.recargo = anios, Decimal(recargo)
            self.carreras.append(c)
            for concepto, importe in ((CONCEPTO_CUOTA, cuota), (CONCEPTO_INSCRIPCION, cuota * 3 // 4)):
                filas = []
                for i, inicio in enumerate(inicios):
                    valor = Decimal(importe) / AUMENTO ** (len(inicios) - 1 - i)
                    fin = inicios[i + 1] - timedelta(days=1) if i + 1 < len(inicios) else None
                    filas.append(Valor(id_carrera=c, id_concepto_id=concepto, fecha_inicio=inicio, fecha_fin=fin,
                                       importe=Decimal(round(valor / 500) * 500), registrado_por="Administración"))
                Valor.objects.bulk_create(filas)
                self.precios[c.pk, concepto] = [(v.fecha_inicio, v.importe) for v in filas]
            Valor.objects.create(id_carrera=c, id_concepto_id=CONCEPTO_RECARGO, fecha_inicio=inicios[0],
                                 importe=recargo, registrado_por="Administración")

    def _precio(self, cursada, mes_id, fecha):
        filas = self.precios[cursada.carrera_id, concepto_de_mes(mes_id)]
        importe = next((i for desde, i in reversed(filas) if desde <= fecha), filas[0][1])
        return services.aplicar_beca(importe, cursada.beca_porcentaje, mes_id)

    # ---- Alumnos ----

    def _alumnos(self):
        localidades = {}
        for loc in Localidad.objects.filter(nombre__in=set(LOCALIDADES), departamento__provincia__nombre="Córdoba"):
            localidades.setdefault(loc.nombre, loc)
        filas = []
        for i in range(ALUMNOS):
            mujer = i % 5 in (0, 2, 4)
            nombres = MUJERES if mujer else VARONES
            # El paso por nombres y apellidos no repite ninguna combinación
            nombre, apellido = nombres[(i + i // 15) % 15], APELLIDOS[(i * 7) % 20]
            filas.append((nombre, apellido, "F" if mujer else "M",
                          None if i % 19 == 7 else f"{_plano(nombre)}.{_plano(apellido)}@example.com",
                          None if i % 17 == 5 else 100001 + i * 37))
        filas += [(nombre, apellido, None, correo, None) for nombre, apellido, correo in self.integrantes]

        self.alumnos = []
        for i, (nombre, apellido, genero, email, telefono) in enumerate(filas):
            dni = 99100000 + i * 731
            edad = self.azar.choice([18, 19, 20, 21, 22, 23, 25, 28, 32, 39])
            self.alumnos.append(Alumno.objects.create(
                nombre=nombre, apellido=apellido, genero=genero, email=email, dni=dni,
                legajo=f"{_plano(apellido)[0].upper()}-{dni}",
                fecha_nacimiento=date(self.anio - edad, self.azar.randint(1, 12), self.azar.randint(1, 28)),
                ciudad=localidades.get(self.azar.choice(LOCALIDADES)),
                direccion=self.azar.choice(CALLES), numero=self.azar.randint(100, 1900),
                prefijo=3472 if telefono else None, telefono=telefono, nacionalidad="Argentina",
            ))

    # ---- Cursadas ----

    def _cursadas(self):
        motivos = {m.descripcion: m for m in MotivoBaja.objects.all()}
        self.fichas = []
        cambian = []
        for i, a in enumerate(self.alumnos):
            carrera = self.carreras[i % 4]
            if i < 10:          # egresados
                egreso = date(self.anio - 1, 12, 10 + i)
                self._cursada(a, carrera, egreso.year - carrera.anios + 1, egreso=egreso)
            elif i < 17:        # bajas; los dos primeros siguen en otra carrera
                baja = date(self.anio - 1 - i % 2, 5 + i % 6, 18)
                cambia = i < 12
                motivo = "Cambio de carrera" if cambia else ("Abandono", "Motivos económicos")[i % 2]
                self._cursada(a, carrera, baja.year, baja=baja, motivo=motivos.get(motivo), deuda=0 if cambia else 2)
                if cambia:
                    cambian.append((a, self.carreras[(i + 1) % 4], baja.year + 1))
            elif i < 21:        # ingresantes del ciclo que viene
                self._cursada(a, carrera, self.anio + 1, ingresante=True, impaga=i % 2 == 0)
            elif i >= ALUMNOS:  # integrantes: deben, para mostrar el aviso de deuda
                self._cursada(a, carrera, self.anio - 1, deuda=2)
            else:               # la mayoría al día; el resto debe de 1 a 9 cuotas
                self._cursada(a, carrera, self.anio - i % 3,
                              deuda={0: 1, 2: 3, 4: 2, 7: 5, 9: 9}.get(i % 13, 0), parcial=i % 13 in (2, 7),
                              beca=50 if i % 20 == 6 else 25 if i % 20 == 13 else 0, tarde=i % 10 == 5)
        for a, carrera, anio in cambian:
            self._cursada(a, carrera, anio)

    def _cursada(self, alumno, carrera, anio, *, egreso=None, baja=None, motivo=None, ingresante=False,
                 deuda=0, parcial=False, beca=0, tarde=False, impaga=False):
        if ingresante:
            inscripcion = self.hoy - timedelta(days=self.azar.randint(3, 40))
        elif tarde:             # se inscribió pasado el primer vencimiento
            inscripcion = date(anio, self.ciclo[0], 22)
        else:
            inscripcion = date(anio, 2, self.azar.randint(2, 26))
        inscripcion = self._habil(min(inscripcion, self.ayer))
        estado = (estados.FINALIZADO if egreso else estados.INACTIVO if baja
                  else estados.INGRESANTE if ingresante else estados.ACTIVO)
        # bulk_create: sin la señal que crea la inscripción ni el historial con fecha de hoy
        CarreraCursada.objects.bulk_create([CarreraCursada(
            alumno=alumno, carrera=carrera, anio_ingreso=anio, id_estado_id=estado,
            beca_porcentaje=Decimal(beca), fecha_egreso=egreso, fecha_baja=baja, motivo_baja=motivo)])
        CarreraCursada.objects.filter(alumno=alumno, carrera=carrera).update(inscripcion=inscripcion)
        cc = CarreraCursada.objects.get(alumno=alumno, carrera=carrera)

        inicial = estados.INGRESANTE if ingresante else estados.ACTIVO
        autor = {"usuario_id": getattr(self.usuario, "id", None), "usuario_nombre": self._quien()}
        HistorialEstado.objects.create(cursada=cc, estado_nuevo_id=inicial, fecha=_momento(inscripcion, 10), **autor)
        if egreso or baja:
            HistorialEstado.objects.create(cursada=cc, estado_anterior_id=inicial, estado_nuevo_id=estado,
                                           motivo=motivo, fecha=_momento(egreso or baja, 11), **autor)
        self.fichas.append({"cursada": cc, "carrera": carrera, "alumno": alumno, "fin": egreso or baja,
                            "deuda": deuda, "parcial": parcial, "impaga": impaga, "ingresante": ingresante,
                            "puntual": deuda == 0 and self.azar.random() < 0.75})

    # ---- Cuotas y pagos históricos ----

    def _habil(self, fecha):
        return fecha - timedelta(days=1) if fecha.weekday() == 6 else fecha     # los domingos no se cobra

    def _meses(self, ficha):
        """Meses que le corresponde pagar: desde que se inscribió hasta hoy o,
        si egresó o se dio de baja, lo que ya había vencido ese día."""
        cc, salida = ficha["cursada"], []
        if ficha["ingresante"]:
            return salida
        for anio in range(cc.anio_ingreso, self.anio + 1):
            for mes in self.ciclo:
                if (anio, mes) > (self.hoy.year, self.hoy.month):
                    return salida
                if cc.inscripcion > date(anio, mes, monthrange(anio, mes)[1]):
                    continue
                propio = vencimiento_primera_cuota(anio, mes, cc.inscripcion)
                if ficha["fin"] and (propio or fecha_vencimiento(anio, mes)) >= ficha["fin"]:
                    return salida
                salida.append((anio, mes, propio))
        return salida

    def _cuotas(self):
        todas = []
        for f in self.fichas:
            cc = f["cursada"]
            base = {"alumno_id": cc.alumno_id, "carrera_id": cc.carrera_id}
            inscripcion = Cuota(mes_id=MES_INSCRIPCION, anio=cc.anio_ingreso, estado_id=ESTADO_PENDIENTE,
                                importe=self._precio(cc, MES_INSCRIPCION, self.hoy), **base)
            todas.append(inscripcion)
            if not f["impaga"]:
                self._pagar(f, [inscripcion], cc.inscripcion)

            cuotas = []
            for anio, mes, propio in self._meses(f):
                c = Cuota(mes_id=mes, anio=anio, vencimiento=propio, importe=self._precio(cc, mes, self.hoy), **base)
                c.estado_id = ESTADO_VENCIDA if cuota_vencida(c, self.hoy) else ESTADO_PENDIENTE
                cuotas.append(c)
            todas += cuotas

            hasta = max(len(cuotas) - f["deuda"], 0)
            # La del mes en curso, si no venció, la mitad todavía no la pagó
            if cuotas and hasta == len(cuotas) and cuotas[-1].estado_id == ESTADO_PENDIENTE \
                    and self.azar.random() < 0.5:
                hasta -= 1
            self._pagar_en_orden(f, cuotas[:hasta])
            if f["parcial"] and hasta < len(cuotas):
                # Con el último precio ya vigente: el total de una parcial vale lo de hoy
                desde = self.precios[cc.carrera_id, CONCEPTO_CUOTA][-1][0]
                fecha = max(desde, f["ultimo_pago"], self.hoy - timedelta(days=20))
                if fecha.weekday() == 6:
                    fecha += timedelta(days=1)
                self._pagar(f, [cuotas[hasta]], min(fecha, self.ayer), mitad=True)
        for c in todas:
            c.save()        # de a una: los pagos necesitan su id

    def _pagar_en_orden(self, f, cuotas):
        i = 0
        while i < len(cuotas):
            grupo = cuotas[i:i + 1]
            if f["puntual"]:
                fecha = vencimiento_de(grupo[-1]) - timedelta(days=self.azar.randint(0, 8))
            else:
                if self.azar.random() < 0.15:
                    grupo = cuotas[i:i + 2]         # algunos pagan dos meses juntos
                fecha = vencimiento_de(grupo[-1]) + timedelta(days=self.azar.randint(-4, 24))
            tope = min(self.ayer, f["fin"]) if f["fin"] else self.ayer
            fecha = self._habil(min(fecha, tope))
            self._pagar(f, grupo, max(fecha, f["ultimo_pago"]))
            i += len(grupo)

    def _pagar(self, f, cuotas, fecha, mitad=False):
        """Anota un pago (se guarda después, en orden de fecha, para que los
        recibos queden correlativos)."""
        cc, carrera = f["cursada"], f["carrera"]
        detalles, no_cobrado = [], Decimal("0")
        for c in cuotas:
            c.importe = self._precio(cc, c.mes_id, fecha)
            c.importe_pagado = services._dec(c.importe / 2) if mitad else c.importe
            c.estado_id = ESTADO_PARCIAL if mitad else ESTADO_PAGADA
            detalles.append((c, concepto_de_mes(c.mes_id), c.importe_pagado))
            if cuota_vencida(c, fecha):
                recargo = carrera.recargo
                if carrera.recargo_tipo == Carrera.RECARGO_PORCENTAJE:
                    recargo = services._dec(c.importe * recargo / 100)
                if self.azar.random() < 0.7:
                    detalles.append((c, CONCEPTO_RECARGO, recargo))
                else:
                    no_cobrado += recargo
        f["ultimo_pago"] = fecha
        self.pagos.append({
            "alumno": cc.alumno_id, "fecha": fecha, "detalles": detalles, "no_cobrado": no_cobrado,
            "observacion": "Pago parcial acordado con el alumno" if mitad else None,
        })

    def _guardar_pagos(self):
        activos = set(MetodoPago.objects.filter(activo=True).values_list("pk", flat=True))
        # Efectivo, transferencia y tarjeta, con distinto peso
        opciones = [pk for pk, peso in ((1, 5), (2, 4), (5, 1)) if pk in activos for _ in range(peso)]
        self.pagos.sort(key=lambda p: p["fecha"])       # orden estable: respeta el de las cuotas
        # Tres cobros cargados dos veces por error: el primero quedó anulado
        repetidos = {len(self.pagos) * n // 100 for n in (35, 70, 96)}
        autor_id = getattr(self.usuario, "id", None)
        nro, minutos, anterior, detalles = 0, 0, None, []
        for i, p in enumerate(self.pagos):
            minutos = (min(minutos + self.azar.randint(4, 35), 590) if p["fecha"] == anterior
                       else self.azar.randint(0, 60))
            anterior = p["fecha"]
            cuando = _momento(p["fecha"], 9 + minutos // 60, minutos % 60)
            metodo = self.azar.choice(opciones)
            comprobante = str(self.azar.randint(10 ** 7, 10 ** 8 - 1)) if metodo == 2 else None
            for anulado in ((True, False) if i in repetidos else (False,)):
                nro += 1
                anulacion = {
                    "anulado": True, "motivo_anulacion": "Cobro cargado dos veces",
                    "fecha_anulacion": cuando + timedelta(minutes=3),
                    "anulado_por": self._quien(), "anulado_por_usuario": autor_id,
                } if anulado else {}
                pago = Pago.todos.create(
                    id_alumno_id=p["alumno"], id_metodo_pago_id=metodo, nro_recibo=nro,
                    fecha_pago=cuando, fecha_registro=cuando, importe_total=sum(d[2] for d in p["detalles"]),
                    nro_comprobante=comprobante, observacion=p["observacion"], recargo_no_cobrado=p["no_cobrado"],
                    registrado_por=self._quien(), registrado_por_usuario=autor_id, **anulacion)
                detalles += [PagoDetalle(pago=pago, carrera_id=c.carrera_id, mes_id=c.mes_id, anio_pago=c.anio,
                                         id_concepto_id=concepto, importe=importe, cuota=c)
                             for c, concepto, importe in p["detalles"]]
        PagoDetalle.todos.bulk_create(detalles, batch_size=500)
        Numerador.objects.update_or_create(clave=NUMERADOR_RECIBO, defaults={"ultimo": nro})

    # ---- Cobros de hoy (Caja del día) ----

    def _cobros_de_hoy(self):
        """Pasan por el servicio de cobros: dos con recargo, uno parcial, uno
        que deja saldo a favor y uno anulado."""
        ficticios = {a.pk for a in self.alumnos[:ALUMNOS]}
        candidatos = [f for f in self.fichas if f["deuda"] and not f["parcial"] and not f["fin"]
                      and f["alumno"].pk in ficticios]
        for i, f in enumerate(candidatos[:6]):
            cc = f["cursada"]
            deben = services.cuotas_adeudadas(cc.alumno_id, cc.carrera_id)
            if not deben:
                continue
            seleccion = [{"mes": deben[0].mes_id, "anio": deben[0].anio}]
            con_recargo = i in (0, 3)
            total = services.cotizar(cc.alumno_id, cc.carrera_id, seleccion, con_recargo)["total"]
            pago, _ = services.registrar_pago(
                alumno=f["alumno"], carrera_id=cc.carrera_id, seleccion=seleccion, con_recargo=con_recargo,
                metodo=MetodoPago.objects.get(pk=2 if i % 2 else 1),
                importe={1: services._dec(total / 2), 2: total + 10000}.get(i, total), dejar_a_favor=i == 2,
                nro_comprobante=str(40512300 + i) if i % 2 else None,
                usuario=self.usuario, usuario_nombre=self._quien(),
            )
            if i == 5:
                services.anular_pago(pago, "Se cobró al alumno equivocado", self._quien(), self.usuario)

    def _plantillas(self):
        from mensajes.models import PlantillaEmail
        for nombre, asunto, cuerpo in (
            ("Aviso de deuda", "Tenés cuotas pendientes",
             "<p>Hola {{ nombre }}:</p><p>Te recordamos que tenés {{ cuotas_adeudadas }} cuotas pendientes de "
             "{{ carrera }} por un total de {{ monto_adeudado }}.</p><p>{{ mensaje }}</p>"),
            ("Aviso general", "Novedades del instituto", "<p>Hola {{ nombre }}:</p><p>{{ mensaje }}</p>"),
        ):
            PlantillaEmail.objects.get_or_create(nombre=nombre, defaults={"asunto": asunto, "cuerpo_html": cuerpo})

    def resumen(self):
        return {
            "carreras": Carrera.objects.count(), "alumnos": Alumno.objects.count(),
            "cuotas": Cuota.objects.count(), "cobros": Pago.objects.count(),
            "anulados": Pago.todos.filter(anulado=True).count(),
            "vencidas": Cuota.objects.exclude(estado_id=ESTADO_PAGADA).filter(services.q_vencidas(self.hoy)).count(),
        }
