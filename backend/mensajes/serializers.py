from rest_framework import serializers
from .destinatarios import resolver_alumnos
from .models import Mensaje, MensajeEnvio, PlantillaEmail, Alumno, Carrera


class PlantillaEmailSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlantillaEmail
        fields = ['id', 'nombre', 'asunto', 'cuerpo_html', 'fecha_creacion']
        read_only_fields = ['id', 'fecha_creacion']


class MensajeEnvioSerializer(serializers.ModelSerializer):
    alumno_nombre = serializers.SerializerMethodField()

    class Meta:
        model = MensajeEnvio
        fields = ['id', 'alumno', 'alumno_nombre', 'email', 'estado', 'error', 'intentos', 'fecha_envio']

    def get_alumno_nombre(self, obj):
        if obj.alumno_id:
            return f"{obj.alumno.apellido}, {obj.alumno.nombre}"
        return None

class MensajeSerializer(serializers.ModelSerializer):
    # Campos que RECIBEN listas de IDs (solo para escribir)
    destino_deudores = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
        write_only=True
    )
    destino_carrera = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
        write_only=True
    )

    # Campos que MUESTRAN info (solo para leer)
    destino_deudores_info = serializers.SerializerMethodField()
    destino_carrera_info = serializers.SerializerMethodField()
    envios_resumen = serializers.SerializerMethodField()
    plantilla_nombre = serializers.CharField(source='plantilla.nombre', read_only=True, default=None)

    filtros = serializers.JSONField(required=False)

    # Fechas
    fecha_envio = serializers.DateTimeField(format="%Y-%m-%d %H:%M:%S", required=False, allow_null=True)
    fecha_creacion = serializers.DateTimeField(read_only=True)
    fecha_modificacion = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Mensaje
        fields = [
            'id',
            'titulo', 'descripcion', 'fecha_envio', 'tipo_envio',
            'en_programado', 'estado_envio',

            # Campos de escritura (los ListField)
            'destino_deudores', 'destino_carrera', 'filtros', 'plantilla',

            # Campos de lectura (los _info)
            'destino_deudores_info', 'destino_carrera_info', 'envios_resumen', 'plantilla_nombre',

            'fecha_creacion', 'fecha_modificacion'
        ]
        read_only_fields = [
            'id',
            'fecha_creacion', 'fecha_modificacion',
            'destino_deudores_info', 'destino_carrera_info', 'envios_resumen', 'plantilla_nombre',
            'estado_envio'
        ]

    # ------------------------------------------------------------------------------------
    # Métodos para mostrar info (ESTA ES LA PARTE CLAVE MODIFICADA)
    # ------------------------------------------------------------------------------------
    def get_destino_deudores_info(self, obj):
        """
        Construye la lista final de destinatarios (alumnos manuales + carrera + filtros)
        para el Frontend, vía el resolver único de mensajes.destinatarios.
        """
        qs = resolver_alumnos(obj.destino_deudores, obj.destino_carrera, obj.filtros)
        return list(qs.values('id_alumno', 'nombre', 'apellido', 'email', 'telefono'))

    def get_destino_carrera_info(self, obj):
        if not obj.destino_carrera:
            return []
        return list(Carrera.objects.filter(id_carrera__in=obj.destino_carrera)
                         .values('id_carrera', 'descripcion'))

    def get_envios_resumen(self, obj):
        """Conteo de envíos de correo por estado, para la columna 'Enviados/Total' del listado."""
        if obj.tipo_envio != 'correo':
            return None
        envios = list(obj.envios.values_list('estado', flat=True))
        if not envios:
            return None
        return {
            'total': len(envios),
            'enviados': envios.count('enviado'),
            'fallidos': envios.count('fallido'),
            'pendientes': envios.count('pendiente'),
        }

    # ------------------------------------------------------------------------------------
    # Crear mensaje
    # ------------------------------------------------------------------------------------
    def create(self, validated_data):
        deudores_ids = validated_data.pop('destino_deudores', [])
        carreras_ids = validated_data.pop('destino_carrera', [])

        mensaje = super().create(validated_data)

        mensaje.destino_deudores = deudores_ids
        mensaje.destino_carrera = carreras_ids
        mensaje.save()

        return mensaje

    # ------------------------------------------------------------------------------------
    # Actualizar mensaje
    # ------------------------------------------------------------------------------------
    def update(self, instance, validated_data):
        deudores_ids = validated_data.pop('destino_deudores', None)
        carreras_ids = validated_data.pop('destino_carrera', None)

        if deudores_ids is not None:
            instance.destino_deudores = deudores_ids
        if carreras_ids is not None:
            instance.destino_carrera = carreras_ids

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()
        return instance