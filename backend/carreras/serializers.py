from rest_framework import serializers
from .models import Carrera, CarreraCursada, Estado
from valores.models import Valor, Concepto
from django.utils import timezone
from alumnos.models import Alumno



class CarreraSerializer(serializers.ModelSerializer):
    # Campos que vienen del form (HTML)
    inscripcion = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    cuota = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    recargo = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True, required=False)
    id_estado = serializers.PrimaryKeyRelatedField(queryset=Estado.objects.all(), required=False)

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

    # -------------------------------------------------------
    # Obtener valores vigentes (usa fecha_inicio en lugar de modificacion)
    # -------------------------------------------------------
    # Los valores vigentes y los contadores se precalculan en la vista para
    # todo el listado (context "precalculado"); antes eran ~8 queries por carrera.
    def _vigente(self, obj, concepto_desc):
        pre = self.context.get("precalculado")
        if pre is not None:
            return pre["valores"].get((obj.id_carrera, concepto_desc.lower()))
        concepto = Concepto.objects.filter(descripcion__iexact=concepto_desc).first()
        if not concepto:
            return None
        valor = Valor.objects.filter(id_carrera=obj, id_concepto=concepto).order_by("-fecha_inicio", "-id_valor").first()
        return valor.importe if valor else None

    def get_inscripcion_vigente(self, obj):
        return self._vigente(obj, "Inscripcion")

    def get_cuota_vigente(self, obj):
        return self._vigente(obj, "Importe cuota")

    def get_recargo_vigente(self, obj):
        return self._vigente(obj, "Recargo")

    def get_sin_precios(self, obj):
        """True si falta la cuota o la inscripción (o están en $0): no se le
        puede cobrar a sus alumnos hasta cargarlas."""
        return not self.get_cuota_vigente(obj) or not self.get_inscripcion_vigente(obj)

    # -------------------------------------------------------
    # Crear carrera + valores de inscripción y cuota
    # -------------------------------------------------------
    def create(self, validated_data):
        inscripcion = validated_data.pop("inscripcion", None)
        cuota = validated_data.pop("cuota", None)
        recargo = validated_data.pop("recargo", None)
        carrera = Carrera.objects.create(**validated_data)

        concepto_insc, _ = Concepto.objects.get_or_create(
            descripcion__iexact="Inscripcion", defaults={"descripcion": "Inscripcion"}
        )
        concepto_cuota, _ = Concepto.objects.get_or_create(
            descripcion__iexact="Importe cuota", defaults={"descripcion": "Importe cuota"}
        )
        concepto_recargo = Concepto.objects.filter(descripcion__iexact="Recargo").first()

        if inscripcion is not None:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_insc,
                fecha_inicio=timezone.now(),
                importe=inscripcion,
            )
        if cuota is not None:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_cuota,
                fecha_inicio=timezone.now(),
                importe=cuota,
            )
        if recargo is not None and concepto_recargo:
            Valor.objects.create(
                id_carrera=carrera,
                id_concepto=concepto_recargo,
                fecha_inicio=timezone.now(),
                importe=recargo,
            )

        return carrera

    # -------------------------------------------------------
    # Actualizar carrera — solo crea un Valor nuevo si el importe
    # realmente cambió (antes: el form siempre manda inscripcion/cuota,
    # así que cualquier edición —hasta cambiar solo el color— insertaba
    # 2 filas "fantasma" en el historial con la fecha de hoy y el mismo
    # importe de antes). Al crear el nuevo vigente, se cierra el anterior
    # con fecha_fin (antes quedaba siempre en null, sin usar).
    # -------------------------------------------------------
    def update(self, instance, validated_data):
        inscripcion = validated_data.pop("inscripcion", None)
        cuota = validated_data.pop("cuota", None)
        recargo = validated_data.pop("recargo", None)
        instance = super().update(instance, validated_data)

        concepto_insc = Concepto.objects.filter(descripcion__iexact="Inscripcion").first()
        concepto_cuota = Concepto.objects.filter(descripcion__iexact="Importe cuota").first()
        concepto_recargo = Concepto.objects.filter(descripcion__iexact="Recargo").first()

        self._actualizar_valor_si_cambio(instance, concepto_insc, inscripcion)
        self._actualizar_valor_si_cambio(instance, concepto_cuota, cuota)
        self._actualizar_valor_si_cambio(instance, concepto_recargo, recargo)

        return instance

    def _actualizar_valor_si_cambio(self, carrera, concepto, importe_nuevo):
        if importe_nuevo is None or not concepto:
            return

        vigente = Valor.objects.filter(id_carrera=carrera, id_concepto=concepto).order_by("-fecha_inicio", "-id_valor").first()
        if vigente and vigente.importe == importe_nuevo:
            return  # sin cambios reales — no ensuciar el historial

        ahora = timezone.now()
        if vigente and not vigente.fecha_fin:
            vigente.fecha_fin = ahora.date()
            vigente.save(update_fields=["fecha_fin"])

        Valor.objects.create(
            id_carrera=carrera,
            id_concepto=concepto,
            fecha_inicio=ahora,
            importe=importe_nuevo,
        )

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
        if carrera and carrera.id_estado_id != 1:
            raise serializers.ValidationError({"carrera": "La carrera está dada de baja: no admite inscripciones."})
        return data

    def create(self, validated_data):
        anio_ingreso = validated_data.pop("anio_ingreso", None)
        estado       = validated_data.pop("id_estado",    None) or Estado.objects.get(id_estado=1)

        # Si el alumno ya la cursó y se le había quitado (Eliminado) o estaba
        # Inactivo, se reactiva en vez de fallar por la unicidad alumno+carrera.
        existente = CarreraCursada.objects.filter(
            alumno=validated_data["alumno"], carrera=validated_data["carrera"]
        ).first()
        if existente:
            if existente.id_estado_id not in (2, 3):
                raise serializers.ValidationError({"carrera": "El alumno ya cursa esa carrera."})
            existente.id_estado = estado
            if anio_ingreso:
                existente.anio_ingreso = anio_ingreso
            existente.save()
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