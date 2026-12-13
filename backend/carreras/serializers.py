import re
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from alumnos.models import Alumno
from valores.models import Valor, Concepto
from ctacte.constantes import CONCEPTO_CUOTA, CONCEPTO_INSCRIPCION, CONCEPTO_RECARGO

from . import estados
from .models import Carrera, CarreraCursada, Estado


class CarreraSerializer(serializers.ModelSerializer):
    # Campos que vienen del form (HTML)
    inscripcion = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    cuota = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    recargo = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    # CAR-20: desde qué día rige un precio nuevo (vacío = hoy)
    desde = serializers.DateField(write_only=True, required=False, allow_null=True)
    id_estado = serializers.PrimaryKeyRelatedField(queryset=Estado.objects.all(), required=False)
    programados = serializers.SerializerMethodField()

    # Campos calculados (solo lectura)
    inscripcion_vigente = serializers.SerializerMethodField()
    cuota_vigente = serializers.SerializerMethodField()
    recargo_vigente = serializers.SerializerMethodField()
    sin_precios = serializers.SerializerMethodField()
    estado_actual = serializers.CharField(source="id_estado.descripcion", read_only=True)
    total_alumnos = serializers.SerializerMethodField()
    activos = serializers.SerializerMethodField()
    finalizados = serializers.SerializerMethodField()
    inactivos = serializers.SerializerMethodField()

    class Meta:
        model = Carrera
        fields = [
            "id_carrera",
            "descripcion",
            "id_estado",
            "estado_actual",
            "inscripcion",
            "cuota",
            "recargo",
            "inscripcion_vigente",
            "cuota_vigente",
            "recargo_vigente",
            "sin_precios",
            "programados",
            "desde",
            "recargo_tipo",
            "duracion",
            "titulo",
            "modalidad",
            "total_alumnos",
            "activos",
            "finalizados",
            "inactivos",
            "color",
        ]

    # -------------------------------------------------------
    # Nombre único (antes no se validaba en ningún lado)
    # -------------------------------------------------------
    def validate_descripcion(self, value):
        qs = Carrera.objects.filter(descripcion__iexact=value.strip())
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Ya existe una carrera con ese nombre.")
        return value

    # CAR-13: el color se inserta en estilos de varias pantallas; solo #RRGGBB
    def validate_color(self, value):
        if value and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise serializers.ValidationError("El color tiene que ser del tipo #1A2B3C.")
        return value

    def validate(self, data):
        for campo in ("inscripcion", "cuota", "recargo"):
            if data.get(campo) is not None and data[campo] < 0:
                raise serializers.ValidationError({campo: "No puede ser negativo."})
        tipo = data.get("recargo_tipo") or getattr(self.instance, "recargo_tipo", Carrera.RECARGO_FIJO)
        if tipo == Carrera.RECARGO_PORCENTAJE and data.get("recargo") is not None and data["recargo"] > 100:
            raise serializers.ValidationError({"recargo": "Como porcentaje, no puede pasar de 100."})
        if data.get("desde") and data["desde"] < timezone.localdate():
            raise serializers.ValidationError({"desde": "Un precio nuevo rige desde hoy o desde una fecha futura."})
        return data

    # -------------------------------------------------------
    # Obtener valores vigentes (usa fecha_inicio en lugar de modificacion)
    # -------------------------------------------------------
    # Los valores vigentes y los contadores se precalculan en la vista para
    # todo el listado (context "precalculado"); antes eran ~8 queries por carrera.
    # Los conceptos se buscan por id (ctacte/constantes.py), no por el texto.
    def _vigente(self, obj, concepto_id):
        pre = self.context.get("precalculado")
        if pre is not None:
            return pre["valores"].get((obj.id_carrera, concepto_id))
        valor = (Valor.objects.filter(id_carrera=obj, id_concepto_id=concepto_id, fecha_inicio__lte=timezone.localdate())
                 .order_by("-fecha_inicio", "-id_valor").first())
        return valor.importe if valor else None

    def get_programados(self, obj):
        """CAR-20: precios cargados para una fecha futura, por concepto
        ({"cuota": {"importe": "…", "desde": "2027-03-01"}})."""
        pre = self.context.get("precalculado")
        if pre is not None:
            return pre["programados"].get(obj.id_carrera, {})
        salida = {}
        for v in (Valor.objects.filter(id_carrera=obj, fecha_inicio__gt=timezone.localdate())
                  .select_related("id_concepto").order_by("fecha_inicio")):
            salida.setdefault(clave_concepto(v.id_concepto.descripcion), {"importe": str(v.importe), "desde": v.fecha_inicio.isoformat()})
        return salida

    def get_inscripcion_vigente(self, obj):
        return self._vigente(obj, CONCEPTO_INSCRIPCION)

    def get_cuota_vigente(self, obj):
        return self._vigente(obj, CONCEPTO_CUOTA)

    def get_recargo_vigente(self, obj):
        return self._vigente(obj, CONCEPTO_RECARGO)

    def get_sin_precios(self, obj):
        """True si falta la cuota o la inscripción (o están en $0): no se le
        puede cobrar a sus alumnos hasta cargarlas."""
        return not self.get_cuota_vigente(obj) or not self.get_inscripcion_vigente(obj)

    # -------------------------------------------------------
    # Crear carrera + valores de inscripción y cuota. Todo o nada (CAR-06):
    # antes, si fallaba un precio, la carrera quedaba creada a medias.
    # -------------------------------------------------------
    def _autor(self):
        usuario = getattr(self.context.get("request"), "user", None)
        if not usuario or not getattr(usuario, "id", None):
            return {}
        nombre = f"{getattr(usuario, 'nombre', '')} {getattr(usuario, 'apellido', '')}".strip()
        return {"registrado_por": nombre or getattr(usuario, "username", None),
                "registrado_por_usuario": usuario.id}

    @transaction.atomic
    def create(self, validated_data):
        inscripcion = validated_data.pop("inscripcion", None)
        cuota = validated_data.pop("cuota", None)
        recargo = validated_data.pop("recargo", None)
        validated_data.pop("desde", None)       # una carrera nueva rige desde hoy
        carrera = Carrera.objects.create(**validated_data)
        hoy = timezone.localdate()

        concepto_insc, _ = Concepto.objects.get_or_create(
            pk=CONCEPTO_INSCRIPCION, defaults={"descripcion": "Inscripción"}
        )
        concepto_cuota, _ = Concepto.objects.get_or_create(
            pk=CONCEPTO_CUOTA, defaults={"descripcion": "Importe cuota"}
        )
        concepto_recargo = Concepto.objects.filter(pk=CONCEPTO_RECARGO).first()

        if inscripcion is not None:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_insc,
                fecha_inicio=hoy,
                importe=inscripcion,
                **self._autor(),
            )
        if cuota is not None:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_cuota,
                fecha_inicio=hoy,
                importe=cuota,
                **self._autor(),
            )
        if recargo is not None and concepto_recargo:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_recargo,
                fecha_inicio=hoy,
                importe=recargo,
                **self._autor(),
            )

        return carrera

    # -------------------------------------------------------
    # Actualizar carrera — solo crea un Valor nuevo si el importe
    # realmente cambió (antes: el form siempre manda inscripcion/cuota,
    # así que cualquier edición —hasta cambiar solo el color— insertaba
    # 2 filas "fantasma" en el historial con la fecha de hoy y el mismo
    # importe de antes). Al crear el nuevo vigente, se cierra el anterior
    # con fecha_fin (antes quedaba siempre en null, sin usar). Todo o nada
    # (CAR-06): cerrar el precio anterior y crear el nuevo van juntos.
    # -------------------------------------------------------
    @transaction.atomic
    def update(self, instance, validated_data):
        inscripcion = validated_data.pop("inscripcion", None)
        cuota = validated_data.pop("cuota", None)
        recargo = validated_data.pop("recargo", None)
        desde = validated_data.pop("desde", None) or timezone.localdate()
        instance = super().update(instance, validated_data)

        concepto_insc = Concepto.objects.filter(pk=CONCEPTO_INSCRIPCION).first()
        concepto_cuota = Concepto.objects.filter(pk=CONCEPTO_CUOTA).first()
        concepto_recargo = Concepto.objects.filter(pk=CONCEPTO_RECARGO).first()

        cambio = False
        cambio |= self._actualizar_valor_si_cambio(instance, concepto_insc, inscripcion, desde)
        cambio |= self._actualizar_valor_si_cambio(instance, concepto_cuota, cuota, desde)
        self._actualizar_valor_si_cambio(instance, concepto_recargo, recargo, desde)

        if cambio and desde <= timezone.localdate():
            # COB-20 / CAR-21: las cuotas no pagadas pasan al precio nuevo. Un
            # precio programado lo aplica la tarea diaria el día que empieza.
            from ctacte.services import actualizar_cuotas_al_precio_vigente
            carrera_id = instance.pk
            transaction.on_commit(lambda: actualizar_cuotas_al_precio_vigente(carrera_id=carrera_id))
        return instance

    def _actualizar_valor_si_cambio(self, carrera, concepto, importe_nuevo, desde):
        """Carga un precio nuevo que rige desde `desde` (hoy o una fecha
        futura, CAR-20). Si había otro programado para más adelante, lo
        reemplaza. Devuelve True si cargó uno."""
        if importe_nuevo is None or not concepto:
            return False
        hoy = timezone.localdate()
        base = Valor.objects.filter(id_carrera=carrera, id_concepto=concepto)
        programado = base.filter(fecha_inicio__gt=hoy).order_by("fecha_inicio").first()
        vigente = base.filter(fecha_inicio__lte=hoy).order_by("-fecha_inicio", "-id_valor").first()
        # Sin cambios reales (el formulario manda siempre los tres precios con
        # el valor vigente): no ensuciar el historial ni tocar lo programado.
        # Vale también con fecha futura: cambiar solo la cuota "desde marzo"
        # programaba además la inscripción y el recargo con el mismo importe.
        if vigente and vigente.importe == importe_nuevo:
            return False
        if programado and programado.importe == importe_nuevo and programado.fecha_inicio == desde:
            return False

        # ADM-13: la vista lo deja en la auditoría ("cuota: $ 80.000 → $ 90.000")
        from ctacte.services import importe_texto
        antes = importe_texto(vigente.importe) if vigente else "—"
        if not hasattr(self, "cambios_precio"):
            self.cambios_precio = []
        self.cambios_precio.append(
            f"{concepto.descripcion.lower()}: {antes} → {importe_texto(importe_nuevo)}"
            + (f" desde {desde:%d/%m/%Y}" if desde > hoy else ""))

        base.filter(fecha_inicio__gt=hoy).delete()      # lo programado se reemplaza
        if vigente:
            vigente.fecha_fin = desde - timedelta(days=1) if desde > hoy else hoy
            vigente.save(update_fields=["fecha_fin"])

        Valor.objects.create(
            id_carrera=carrera,
            id_concepto=concepto,
            fecha_inicio=desde,
            importe=importe_nuevo,
            **self._autor(),
        )
        return True

    # -------------------------------------------------------
    # Contadores de alumnos por estado
    # -------------------------------------------------------
    def _contador(self, obj, estado):
        pre = self.context.get("precalculado")
        if pre is not None:
            return pre["contadores"].get((obj.id_carrera, estado), 0)
        qs = CarreraCursada.objects.filter(carrera=obj)
        return qs.count() if estado is None else qs.filter(id_estado__descripcion__iexact=estado).count()

    def get_total_alumnos(self, obj):
        return self._contador(obj, None)

    def get_activos(self, obj):
        return self._contador(obj, "activo")

    def get_finalizados(self, obj):
        return self._contador(obj, "finalizado")

    def get_inactivos(self, obj):
        return self._contador(obj, "inactivo")


def clave_concepto(descripcion):
    """Nombre corto del concepto para la API: inscripcion, cuota o recargo."""
    d = (descripcion or "").lower()
    return "cuota" if "cuota" in d else "inscripcion" if "inscrip" in d else "recargo" if "recargo" in d else d


class CarrerasCursadasSerializer(serializers.ModelSerializer):

    # Lectura
    alumno_id  = serializers.IntegerField(source="alumno.id_alumno",    read_only=True)
    carrera_id = serializers.IntegerField(source="carrera.id_carrera",  read_only=True)
    estado_id  = serializers.IntegerField(source="id_estado.id_estado", read_only=True)

    # Escritura
    alumno       = serializers.PrimaryKeyRelatedField(queryset=Alumno.objects.all(),   write_only=True)
    carrera      = serializers.PrimaryKeyRelatedField(queryset=Carrera.objects.all(),  write_only=True)
    id_estado    = serializers.PrimaryKeyRelatedField(queryset=Estado.objects.all(),   write_only=True, required=False)
    anio_ingreso = serializers.IntegerField(write_only=True, required=False)

    class Meta:
        model  = CarreraCursada
        fields = ["alumno_id", "carrera_id", "estado_id", "alumno", "carrera", "id_estado", "anio_ingreso"]
        # Sin el UniqueTogetherValidator automático: la unicidad alumno+carrera
        # la resuelve create() (reactiva una cursada quitada en vez de fallar).
        validators = []

    def validate(self, data):
        carrera = data.get("carrera")
        if carrera and carrera.id_estado_id != estados.ACTIVO:
            raise serializers.ValidationError({"carrera": "La carrera está dada de baja: no admite inscripciones."})
        return data

    def create(self, validated_data):
        # CAR-05: sin año de ingreso, el del día (antes: 500, la columna es obligatoria)
        anio_ingreso = validated_data.pop("anio_ingreso", None) or date.today().year
        estado       = validated_data.pop("id_estado",    None) or Estado.objects.get(id_estado=estados.ACTIVO)

        # Si el alumno ya la cursó y se le había quitado (Eliminado) o estaba
        # Inactivo, se reactiva en vez de fallar por la unicidad alumno+carrera.
        existente = CarreraCursada.objects.filter(
            alumno=validated_data["alumno"], carrera=validated_data["carrera"]
        ).first()
        if existente:
            if existente.id_estado_id not in (estados.INACTIVO, estados.ELIMINADO):
                raise serializers.ValidationError({"carrera": "El alumno ya cursa esa carrera."})
            existente.id_estado = estado
            if anio_ingreso:
                existente.anio_ingreso = anio_ingreso
            # CAR-04: reinscribirse es una inscripción nueva: fecha de hoy y
            # cuota de inscripción del año de ingreso (antes conservaba la vieja
            # y no generaba la cuota, porque la señal solo corre al crear)
            existente.inscripcion = date.today()
            existente.save()
            from .signals import crear_cuota_inscripcion
            crear_cuota_inscripcion(existente)
            return existente

        return CarreraCursada.objects.create(
            alumno=validated_data["alumno"],
            carrera=validated_data["carrera"],
            id_estado=estado,
            anio_ingreso=anio_ingreso,
        )
    
class EstadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estado
        fields = ['id_estado', 'descripcion']
        read_only_fields = ['id_estado']