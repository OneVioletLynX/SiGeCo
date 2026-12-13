import os

from django.template import Template, TemplateSyntaxError
from rest_framework import serializers
from . import lista_blanca
from .enviar_whatsapp import whatsapp_automatico
from .mensajes_programados import _USA_MENSAJE, demora_minutos, texto_personalizado
from .models import Mensaje, MensajeAdjunto, MensajeEnvio, PlantillaEmail, Alumno, Carrera

# Adjuntos (MSJ-17). Gmail acepta hasta 25 MB por correo; se deja margen.
MAX_ADJUNTOS = 5
MAX_TAMANIO_ADJUNTO = 10 * 1024 * 1024
MAX_TAMANIO_TOTAL = 15 * 1024 * 1024
EXTENSIONES_ADJUNTO = {'.pdf', '.jpg', '.jpeg', '.png', '.doc', '.docx', '.xls', '.xlsx'}


def validar_archivo_adjunto(archivo):
    """Devuelve el texto del error, o None si el archivo se puede adjuntar."""
    extension = os.path.splitext(archivo.name or '')[1].lower()
    if extension not in EXTENSIONES_ADJUNTO:
        return "Solo se pueden adjuntar archivos PDF, imágenes JPG o PNG, Word o Excel."
    if archivo.size > MAX_TAMANIO_ADJUNTO:
        return "El archivo pesa más de 10 MB. Achicalo o mandalo en otro correo."
    if archivo.size == 0:
        return "El archivo está vacío."
    return None


class MensajeAdjuntoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MensajeAdjunto
        fields = ['id', 'nombre', 'tamanio', 'tipo']


def _validar_sintaxis(valor, campo):
    """Rechaza un texto con variables mal escritas (p. ej. '{{ nombre }' sin cerrar)."""
    try:
        Template(valor)
    except TemplateSyntaxError as e:
        raise serializers.ValidationError(f"El {campo} tiene un error de sintaxis: {e}")
    return valor


class PlantillaEmailSerializer(serializers.ModelSerializer):
    # Si no incluye {{ mensaje }}, el texto escrito va al final (MSJ-07): la pantalla lo avisa.
    usa_mensaje = serializers.SerializerMethodField()

    class Meta:
        model = PlantillaEmail
        fields = ['id', 'nombre', 'asunto', 'cuerpo_html', 'fecha_creacion', 'usa_mensaje']
        read_only_fields = ['id', 'fecha_creacion', 'usa_mensaje']

    def get_usa_mensaje(self, obj):
        return bool(_USA_MENSAJE.search(obj.cuerpo_html or ''))

    def validate_asunto(self, valor):
        return _validar_sintaxis(valor, 'asunto')

    def validate_cuerpo_html(self, valor):
        return _validar_sintaxis(valor, 'cuerpo')


class MensajeEnvioSerializer(serializers.ModelSerializer):
    """Un destinatario de un mensaje. En WhatsApp trae además el texto ya
    personalizado para ese alumno (lo usa la lista de envío asistido)."""
    alumno_nombre = serializers.SerializerMethodField()
    bloqueado = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    texto = serializers.SerializerMethodField()

    class Meta:
        model = MensajeEnvio
        fields = ['id', 'alumno', 'alumno_nombre', 'email', 'telefono', 'estado', 'error',
                  'intentos', 'fecha_envio', 'bloqueado', 'texto']

    def _es_whatsapp(self, obj):
        return obj.mensaje.tipo_envio == 'whatsapp'

    def get_alumno_nombre(self, obj):
        if obj.alumno_id:
            return f"{obj.alumno.apellido}, {obj.alumno.nombre}"
        return None

    def get_bloqueado(self, obj):
        """Con la lista blanca activa: este destinatario no puede recibir nada."""
        if not lista_blanca.activa():
            return False
        if self._es_whatsapp(obj):
            return not lista_blanca.numero_permitido(obj.telefono)
        return not lista_blanca.correo_permitido(obj.email)

    def get_telefono(self, obj):
        # No se entrega el número de quien está bloqueado: así la pantalla no
        # puede armarle un link de WhatsApp.
        if not obj.telefono or self.get_bloqueado(obj):
            return ''
        return obj.telefono

    def get_texto(self, obj):
        if not self._es_whatsapp(obj) or not obj.alumno_id or self.get_bloqueado(obj):
            return ''
        try:
            return texto_personalizado(obj.mensaje, obj.alumno)
        except Exception:
            return obj.mensaje.descripcion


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
    destino_carrera_info = serializers.SerializerMethodField()
    # Lo elegido a mano y las localidades del filtro, con nombre: lo que
    # necesita el formulario de edición para volver a cargar la selección.
    destino_manual_info = serializers.SerializerMethodField()
    localidades_info = serializers.SerializerMethodField()
    # Texto corto de a quién va el mensaje ("Carrera X", "Deudores", "3 alumnos").
    # La lista real de destinatarios es la de sus envíos (GET <id>/envios/).
    destinatarios_resumen = serializers.SerializerMethodField()
    envios_resumen = serializers.SerializerMethodField()
    envio_asistido = serializers.SerializerMethodField()
    plantilla_nombre = serializers.CharField(source='plantilla.nombre', read_only=True, default=None)

    # Adjuntos: se suben antes (POST api/adjuntos/) y acá van sus ids (MSJ-17)
    adjuntos = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True, write_only=True
    )
    adjuntos_info = serializers.SerializerMethodField()
    # Programado que salió (o todavía no sale) bastante después de su hora (MSJ-06)
    demora_minutos = serializers.SerializerMethodField()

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
            'destino_deudores', 'destino_carrera', 'filtros', 'plantilla', 'adjuntos',

            # Campos de lectura
            'destino_carrera_info', 'destino_manual_info', 'localidades_info',
            'destinatarios_resumen', 'envios_resumen', 'envio_asistido', 'plantilla_nombre',
            'adjuntos_info', 'demora_minutos', 'creado_por_nombre',

            'fecha_creacion', 'fecha_modificacion'
        ]
        read_only_fields = [
            'id',
            'fecha_creacion', 'fecha_modificacion',
            'destino_carrera_info', 'destino_manual_info', 'localidades_info',
            'destinatarios_resumen', 'envios_resumen', 'envio_asistido', 'plantilla_nombre',
            'adjuntos_info', 'demora_minutos', 'creado_por_nombre',
            'estado_envio'
        ]

    # ------------------------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------------------------
    def get_destino_carrera_info(self, obj):
        if not obj.destino_carrera:
            return []
        return list(Carrera.objects.filter(id_carrera__in=obj.destino_carrera)
                         .values('id_carrera', 'descripcion'))

    def get_destino_manual_info(self, obj):
        if not obj.destino_deudores:
            return []
        return list(Alumno.objects.filter(pk__in=obj.destino_deudores)
                    .values('id_alumno', 'nombre', 'apellido'))

    def get_localidades_info(self, obj):
        ids = (obj.filtros or {}).get('localidades') or []
        if not ids:
            return []
        from geografia.models import Localidad
        return list(Localidad.objects.filter(pk__in=ids).values('id_loc', 'nombre'))

    def get_destinatarios_resumen(self, obj):
        partes = []
        manuales = self.get_destino_manual_info(obj)
        if len(manuales) == 1:
            partes.append(f"{manuales[0]['apellido']}, {manuales[0]['nombre']}")
        elif manuales:
            partes.append(f"{len(manuales)} alumnos elegidos")

        grupo = [c['descripcion'] for c in self.get_destino_carrera_info(obj)]
        filtros = obj.filtros or {}
        if filtros.get('solo_deudores'):
            grupo.append('Deudores')
        if filtros.get('solo_egresados'):
            grupo.append('Egresados')
        if filtros.get('ingresante_anio'):
            grupo.append(f"Ingresantes {filtros['ingresante_anio']}")
        localidades = [l['nombre'] for l in self.get_localidades_info(obj)]
        if localidades:
            grupo.append(', '.join(localidades))
        if grupo:
            partes.append(' · '.join(grupo))
        return partes

    def get_envios_resumen(self, obj):
        """Conteo de envíos por estado, para las columnas del listado."""
        envios = list(obj.envios.values_list('estado', flat=True))
        if not envios:
            return None
        return {
            'total': len(envios),
            'enviados': envios.count('enviado'),
            'fallidos': envios.count('fallido'),
            'pendientes': envios.count('pendiente') + envios.count('procesando'),
        }

    def get_envio_asistido(self, obj):
        """WhatsApp sin envío automático: se manda a mano desde la lista de envío."""
        return obj.tipo_envio == 'whatsapp' and not whatsapp_automatico()

    def get_adjuntos_info(self, obj):
        if not obj.pk:
            return []
        return MensajeAdjuntoSerializer(obj.adjuntos.all(), many=True).data

    def get_demora_minutos(self, obj):
        return demora_minutos(obj) if obj.pk else None

    # ------------------------------------------------------------------------------------
    # Validación
    # ------------------------------------------------------------------------------------
    def validate_titulo(self, valor):
        return _validar_sintaxis(valor, 'asunto')

    def validate_descripcion(self, valor):
        return _validar_sintaxis(valor, 'cuerpo del mensaje')

    def validate_adjuntos(self, ids):
        ids = list(dict.fromkeys(ids or []))
        if len(ids) > MAX_ADJUNTOS:
            raise serializers.ValidationError(f"Se pueden adjuntar hasta {MAX_ADJUNTOS} archivos por correo.")
        adjuntos = list(MensajeAdjunto.objects.filter(pk__in=ids))
        if len(adjuntos) != len(ids):
            raise serializers.ValidationError("Uno de los adjuntos ya no existe: volvé a subirlo.")
        propio = self.instance.pk if self.instance else None
        if any(a.mensaje_id not in (None, propio) for a in adjuntos):
            raise serializers.ValidationError("Uno de los adjuntos pertenece a otro mensaje.")
        if sum(a.tamanio for a in adjuntos) > MAX_TAMANIO_TOTAL:
            raise serializers.ValidationError("Entre todos los adjuntos pesan más de 15 MB. Sacá alguno.")
        return ids

    def validate_filtros(self, valor):
        if valor in (None, ''):
            return {}
        if not isinstance(valor, dict):
            raise serializers.ValidationError("Los filtros no tienen el formato esperado.")
        return valor

    def validate(self, datos):
        # Al crear, o al editar mandando los destinatarios: tiene que haber alguno.
        claves = ('destino_deudores', 'destino_carrera', 'filtros')
        if self.instance is None or any(c in datos for c in claves):
            actual = self.instance

            def valor(c):
                return datos[c] if c in datos else (getattr(actual, c, None) if actual else None)

            if not any(valor(c) for c in claves):
                raise serializers.ValidationError(
                    {'destinatarios': "Elegí al menos un alumno, una carrera o un filtro de destinatarios."}
                )

        tipo = datos.get('tipo_envio') or (self.instance.tipo_envio if self.instance else None)
        if datos.get('adjuntos') and tipo != 'correo':
            raise serializers.ValidationError(
                {'adjuntos': "Los archivos solo se pueden mandar por correo: WhatsApp no los adjunta."}
            )
        return datos

    def _vincular_adjuntos(self, mensaje, ids):
        """Deja vinculados al mensaje exactamente los adjuntos `ids`; los que
        se sacaron se borran (con su archivo)."""
        if ids is None:
            return
        for quitado in mensaje.adjuntos.exclude(pk__in=ids):
            quitado.delete()
        MensajeAdjunto.objects.filter(pk__in=ids, mensaje__isnull=True).update(mensaje=mensaje)

    # ------------------------------------------------------------------------------------
    # Crear mensaje
    # ------------------------------------------------------------------------------------
    def create(self, validated_data):
        deudores_ids = validated_data.pop('destino_deudores', [])
        carreras_ids = validated_data.pop('destino_carrera', [])
        adjuntos_ids = validated_data.pop('adjuntos', [])

        mensaje = super().create(validated_data)

        mensaje.destino_deudores = deudores_ids
        mensaje.destino_carrera = carreras_ids
        mensaje.save()
        self._vincular_adjuntos(mensaje, adjuntos_ids)

        return mensaje

    # ------------------------------------------------------------------------------------
    # Actualizar mensaje
    # ------------------------------------------------------------------------------------
    def update(self, instance, validated_data):
        deudores_ids = validated_data.pop('destino_deudores', None)
        carreras_ids = validated_data.pop('destino_carrera', None)
        adjuntos_ids = validated_data.pop('adjuntos', None)
        # Los adjuntos de un correo que ya empezó a salir no se cambian
        if instance.envios.exclude(estado='pendiente').exists():
            adjuntos_ids = None
        self._vincular_adjuntos(instance, adjuntos_ids)

        if deudores_ids is not None:
            instance.destino_deudores = deudores_ids
        if carreras_ids is not None:
            instance.destino_carrera = carreras_ids

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()
        return instance
