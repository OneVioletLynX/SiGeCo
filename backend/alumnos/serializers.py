import re

from django.db import transaction
from rest_framework import serializers
from .models import Alumno
from carreras.models import CarreraCursada
from carreras import estados


def legajo_automatico(apellido, dni):
    """Legajo para un alta que llega sin él (ALU-29, design.md §13): inicial
    del apellido, guion y DNI, como "P-30123456", que es el formato de la
    mayoría de los legajos cargados. El formulario ya lo propone al escribir;
    esto cubre las altas por la API. Si no hay DNI o ese legajo ya lo tiene
    otro alumno (cargado a mano), queda vacío."""
    if not dni or not (apellido or "").strip():
        return None
    legajo = f"{apellido.strip()[0].upper()}-{dni}"
    return None if Alumno.objects.filter(legajo=legajo).exists() else legajo


def cuit_valido(digitos):
    """Dígito verificador del CUIT/CUIL (módulo 11)."""
    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    resto = 11 - sum(int(d) * p for d, p in zip(digitos[:10], pesos)) % 11
    verificador = 0 if resto == 11 else 9 if resto == 10 else resto
    return verificador == int(digitos[10])


class AlumnoSerializer(serializers.ModelSerializer):

    # --------- WRITE ONLY (desde el form) ----------
    id_carrera   = serializers.IntegerField(write_only=True, required=False)
    id_estado    = serializers.IntegerField(write_only=True, required=False)
    anio_ingreso = serializers.IntegerField(write_only=True, required=False)

    # --------- READ ONLY ----------
    # Campos legacy (primera carrera) — se mantienen para no romper otras vistas
    carrera_actual = serializers.SerializerMethodField()
    estado_actual  = serializers.SerializerMethodField()
    carrera_nombre = serializers.SerializerMethodField()
    estado_nombre  = serializers.SerializerMethodField()
    carrera_color  = serializers.SerializerMethodField()

    # NUEVO: lista completa de carreras del alumno
    carreras = serializers.SerializerMethodField()

    # Provincia de su localidad, para que el formulario cargue la correcta (ERR-006)
    provincia = serializers.SerializerMethodField()

    class Meta:
        model = Alumno
        fields = [
            'id_alumno',
            'legajo',
            'nombre',
            'apellido',
            'fecha_nacimiento',
            'dni',
            'cuit',
            'ciudad',
            'direccion',
            'numero',
            'piso',
            'departamento',
            'prefijo',
            'telefono',
            'email',
            'genero',
            'nacionalidad',
            'telefono_alternativo',
            'contacto_emergencia',
            'telefono_emergencia',
            'observaciones',

            # write
            'id_carrera',
            'id_estado',
            'anio_ingreso',

            # read — primera carrera (legacy)
            'carrera_actual',
            'estado_actual',
            'carrera_nombre',
            'estado_nombre',
            'carrera_color',

            # read — todas las carreras
            'carreras',
            'provincia',
        ]
        # Los repetidos los controla validate() con un mensaje legible (ALU-07):
        # sin esto ganaba el validador automático ("Ya existe un/a Alumno con
        # este/a dni."). El CUIT admite guiones al entrar y se guarda sin ellos.
        extra_kwargs = {
            'dni':    {'validators': []},
            'email':  {'validators': [], 'error_messages': {'invalid': 'Revisá el correo: falta la @ o el dominio.'}},
            'legajo': {'validators': []},
            'cuit':   {'validators': [], 'max_length': 13},
            'observaciones': {'max_length': 1000},
        }

    # --------------------------------------------------
    # Helper — primera carrera (para campos legacy)
    # Usa la caché del prefetch_related para evitar queries N+1.
    # --------------------------------------------------

    def _get_carrera(self, obj):
        # "Carrera actual" (ALU-06): la activa, si no la ingresante, si no la
        # de ingreso más reciente. Antes era la primera que devolvía la base.
        if not hasattr(obj, '_carrera_cache'):
            prioridad = {1: 0, 5: 1}
            all_cc = sorted(obj.carreras_cursadas.all(),
                            key=lambda cc: (prioridad.get(cc.id_estado_id, 2), -(cc.anio_ingreso or 0)))
            obj._carrera_cache = all_cc[0] if all_cc else None
        return obj._carrera_cache

    # --------------------------------------------------
    # Campos calculados — legacy (primera carrera)
    # --------------------------------------------------

    def get_carrera_actual(self, obj):
        cc = self._get_carrera(obj)
        return cc.carrera.id_carrera if cc else None

    def get_estado_actual(self, obj):
        cc = self._get_carrera(obj)
        return cc.id_estado.id_estado if cc else None

    def get_carrera_nombre(self, obj):
        cc = self._get_carrera(obj)
        return cc.carrera.descripcion if cc else None

    def get_estado_nombre(self, obj):
        cc = self._get_carrera(obj)
        return cc.id_estado.descripcion if cc else None

    def get_carrera_color(self, obj):
        cc = self._get_carrera(obj)
        return cc.carrera.color if cc else None

    # --------------------------------------------------
    # NUEVO: todas las carreras del alumno
    # --------------------------------------------------

    def get_provincia(self, obj):
        loc = obj.ciudad
        return loc.departamento.provincia_id if loc and loc.departamento_id else None

    def get_carreras(self, obj):
        carreras_cursadas = obj.carreras_cursadas.all()

        return [
            {
                "id_carrera":   cc.carrera.id_carrera,
                "descripcion":  cc.carrera.descripcion,
                "color":        cc.carrera.color,
                "estado_id":    cc.id_estado.id_estado,
                "estado":       cc.id_estado.descripcion,
                "anio_ingreso": cc.anio_ingreso,
                "activa":       cc.id_estado_id == estados.ACTIVO,
            }
            for cc in carreras_cursadas
        ]

    # --------------------------------------------------
    # Validaciones únicas
    # --------------------------------------------------

    # Validaciones de formato (ALU-04). Se aplican al dato nuevo o cambiado:
    # en la base hay registros viejos que no las cumplen (DNI fuera de rango)
    # y no hay que trabar la edición del resto de su ficha.
    def _cambio(self, campo, valor):
        return self.instance is None or getattr(self.instance, campo) != valor

    def validate_fecha_nacimiento(self, valor):
        from datetime import date
        if valor and self._cambio('fecha_nacimiento', valor):
            if valor > date.today():
                raise serializers.ValidationError("La fecha de nacimiento no puede ser futura.")
            if valor.year < 1920:
                raise serializers.ValidationError("Revisá el año de nacimiento.")
        return valor

    def validate_dni(self, valor):
        if valor is not None and self._cambio('dni', valor) and not (1_000_000 <= valor <= 99_999_999):
            raise serializers.ValidationError("El DNI tiene que tener 7 u 8 dígitos.")
        return valor

    def validate_cuit(self, valor):
        if not valor:
            return None   # único en la base: vacío va como NULL, no como ""
        digitos = re.sub(r'\D', '', valor)
        if self._cambio('cuit', valor) and self._cambio('cuit', digitos):
            if len(digitos) != 11 or not cuit_valido(digitos):
                raise serializers.ValidationError("El CUIT no es válido (11 dígitos con su dígito verificador).")
            return digitos
        return valor

    def validate_telefono(self, valor):
        if valor is not None and self._cambio('telefono', valor) and not (6 <= len(str(valor)) <= 8):
            raise serializers.ValidationError("El teléfono, sin la característica ni el 15, tiene entre 6 y 8 dígitos.")
        return valor

    def validate_prefijo(self, valor):
        if valor is not None and self._cambio('prefijo', valor) and not (2 <= len(str(valor)) <= 4):
            raise serializers.ValidationError("La característica tiene entre 2 y 4 dígitos, sin el 0.")
        return valor

    def validate(self, data):
        instance = self.instance
        nombres = {"dni": "DNI", "email": "correo", "legajo": "legajo", "cuit": "CUIT"}   # ALU-07

        def check_unique(field):
            value = data.get(field)
            if not value:
                return
            qs = Alumno.objects.filter(**{field: value})
            if instance:
                qs = qs.exclude(id_alumno=instance.id_alumno)
            if qs.exists():
                raise serializers.ValidationError({
                    field: f"Ya hay otro alumno con ese {nombres[field]}."
                })

        check_unique("dni")
        check_unique("email")
        check_unique("legajo")
        check_unique("cuit")

        # Alta: no se puede inscribir en una carrera dada de baja
        carrera_id = data.get("id_carrera")
        if carrera_id and not instance:
            from carreras.models import Carrera
            if not Carrera.objects.filter(pk=carrera_id, id_estado_id=estados.ACTIVO).exists():
                raise serializers.ValidationError({"id_carrera": "La carrera no existe o está dada de baja."})

        return data

    # --------------------------------------------------
    # CREATE
    # --------------------------------------------------

    @transaction.atomic
    def create(self, validated_data):
        carrera_id   = validated_data.pop("id_carrera",   None)
        estado_id    = validated_data.pop("id_estado",    estados.ACTIVO)
        anio_ingreso = validated_data.pop("anio_ingreso", None)

        if not validated_data.get("legajo"):
            validated_data["legajo"] = legajo_automatico(validated_data.get("apellido"), validated_data.get("dni"))
        alumno = Alumno.objects.create(**validated_data)

        if carrera_id:
            CarreraCursada.objects.create(
                alumno_id=alumno.id_alumno,
                carrera_id=carrera_id,
                id_estado_id=estado_id or estados.ACTIVO,
                anio_ingreso=anio_ingreso,
            )

        return alumno

    # --------------------------------------------------
    # UPDATE
    # --------------------------------------------------

    @transaction.atomic
    def update(self, instance, validated_data):
        # Editar un alumno solo toca sus datos personales/de contacto. Las
        # carreras se manejan con sus propios endpoints (agregar / quitar /
        # baja-reactivación). Antes, si llegaba otro id_carrera, se BORRABA la
        # cursada vieja y se creaba una nueva (perdiendo año de ingreso y
        # estado) y solo se miraba la primera carrera — ver sigeco.md, Sesión 16.
        for campo in ("id_carrera", "id_estado", "anio_ingreso"):
            validated_data.pop(campo, None)
        return super().update(instance, validated_data)
