from rest_framework import serializers
from .models import MesPago, MetodoPago, Pago, PagoDetalle
from .constantes import CONCEPTO_RECARGO, CONCEPTO_INSCRIPCION, nombre_mes


class MesPagoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MesPago
        fields = ['id_mes', 'descripcion']
        read_only_fields = ['id_mes']


class MetodoPagoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MetodoPago
        fields = ['id_metodo_pago', 'descripcion', 'activo']
        read_only_fields = ['id_metodo_pago']


class PagoDetalleLiteSerializer(serializers.ModelSerializer):
    """Solo lectura — se usa para mostrar detalles dentro de un Pago (GET)."""
    mes_nombre      = serializers.SerializerMethodField()
    carrera_nombre  = serializers.CharField(source="carrera.descripcion")
    concepto_nombre = serializers.SerializerMethodField()

    def get_mes_nombre(self, obj):
        return nombre_mes(obj.mes_id, obj.mes.descripcion)

    def get_concepto_nombre(self, obj):
        return {CONCEPTO_RECARGO: "Recargo", CONCEPTO_INSCRIPCION: "Inscripción"}.get(obj.id_concepto_id, "Cuota")

    class Meta:
        model = PagoDetalle
        fields = [
            "id_detalle",
            "carrera",
            "carrera_nombre",
            "mes",
            "mes_nombre",
            "anio_pago",
            "id_concepto",
            "concepto_nombre",
            "importe",
        ]


class PagoReadSerializer(serializers.ModelSerializer):
    """
    Solo lectura — para GET de pagos.
    Muestra el nombre del método y los detalles anidados.
    """
    metodo       = serializers.CharField(source="id_metodo_pago.descripcion")
    alumno_nombre = serializers.SerializerMethodField()
    alumno_dni   = serializers.SerializerMethodField()
    carrera_nombre = serializers.SerializerMethodField()
    detalles     = serializers.SerializerMethodField()

    class Meta:
        model = Pago
        fields = [
            "id_pago",
            "nro_recibo",
            "id_alumno",
            "alumno_nombre",
            "alumno_dni",
            "carrera_nombre",
            "fecha_pago",
            "fecha_registro",
            "importe_total",
            "recargo_no_cobrado",
            "metodo",
            "nro_comprobante",
            "observacion",
            "registrado_por",
            "anulado",
            "motivo_anulacion",
            "fecha_anulacion",
            "anulado_por",
            "detalles",
        ]

    def _detalles(self, obj):
        # Un pago anulado trae sus detalles adjuntos a mano (el manager por
        # defecto de PagoDetalle excluye los de pagos anulados).
        detalles = getattr(obj, "_detalles_todos", None)
        if detalles is None:
            detalles = obj.detalles.all()
        return detalles

    def get_detalles(self, obj):
        return PagoDetalleLiteSerializer(self._detalles(obj), many=True).data

    def get_carrera_nombre(self, obj):
        nombres = []
        for d in self._detalles(obj):
            if d.carrera.descripcion not in nombres:
                nombres.append(d.carrera.descripcion)
        return " / ".join(nombres)

    def get_alumno_nombre(self, obj):
        if not obj.id_alumno:
            return ""
        return f"{obj.id_alumno.apellido}, {obj.id_alumno.nombre}"

    def get_alumno_dni(self, obj):
        return obj.id_alumno.dni if obj.id_alumno else None
