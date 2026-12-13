from datetime import date
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from auditoria.models import registrar
from backend.permissions import SoloAdminModifica, TienePermisoRol
from .models import Valor, Concepto
from .serializers import ValorSerializer, ConceptoSerializer
from backend.parametros import id_de


# --- CRUD de Valores ---
class ValoresListCreate(APIView):
    def get(self, request):
        qs = Valor.objects.all()
        carrera = id_de(request.query_params.get("id_carrera"), "id_carrera")
        concepto = id_de(request.query_params.get("id_concepto"), "id_concepto")
        if carrera:
            qs = qs.filter(id_carrera=carrera)
        if concepto:
            qs = qs.filter(id_concepto=concepto)
        serializer = ValorSerializer(qs.order_by("-fecha_inicio", "-id_valor"), many=True)
        return Response(serializer.data)

    # Sin POST/PUT/DELETE a propósito (solo lectura, igual que meses y métodos
    # de pago): los precios se cargan desde el form de Carreras
    # (CarreraSerializer), que cierra el vigente anterior y queda auditado.
    # Escribir acá directo alteraba el historial y el precio que se cobra sin
    # rastro, y ninguna pantalla lo usa.


class ValoresDetail(APIView):
    def get(self, request, pk):
        valor = get_object_or_404(Valor, pk=pk)
        serializer = ValorSerializer(valor)
        return Response(serializer.data)


# --- NUEVO ENDPOINT: Valor vigente ---
class ValorVigenteView(APIView):
    """
    Devuelve el valor vigente para una carrera, un concepto y una fecha.
    Si la fecha es mayor al último valor, devuelve el último.
    Si la fecha es anterior al primero, devuelve el primero.
    """
    def get(self, request):
        carrera = request.query_params.get("carrera")
        concepto = request.query_params.get("concepto")
        fecha_str = request.query_params.get("fecha")
        
        if not carrera or not concepto:
            return Response({"error": "Debe indicar carrera y concepto"}, status=400)

        try:
            fecha = date.fromisoformat(fecha_str) if fecha_str else date.today()
        except:
            return Response({"error": "Fecha inválida"}, status=400)

        # 1) Primer intento: valor vigente exacto
        valor = (
            Valor.objects
            .filter(id_carrera=carrera, id_concepto=concepto, fecha_inicio__lte=fecha)
            .order_by("-fecha_inicio", "-id_valor")
            .first()
        )

        if valor:
            # Se encontró uno válido → devolverlo
            return Response(ValorSerializer(valor).data)

        # 2) Si NO se encontró (la fecha es anterior a todos)
        # devolver el PRIMERO cargado (el más antiguo)
        valor = (
            Valor.objects
            .filter(id_carrera=carrera, id_concepto=concepto)
            .order_by("fecha_inicio", "id_valor")
            .first()
        )

        if not valor:
            return Response({"error": "No hay valores disponibles"}, status=404)

        return Response(ValorSerializer(valor).data)


# --- CRUD de Conceptos ---
# Los conceptos (Cuota, Inscripción, Recargo...) los usa todo el cálculo de
# precios y cobros: leer, cualquier usuario con acceso a Carreras; crear,
# cambiar y borrar, solo ADMIN, y queda en la auditoría.
PERMISOS_CATALOGO = [IsAuthenticated, TienePermisoRol, SoloAdminModifica]


class ConceptoListCreate(APIView):
    permission_classes = PERMISOS_CATALOGO

    def get(self, request):
        conceptos = Concepto.objects.all().order_by("id_concepto")
        serializer = ConceptoSerializer(conceptos, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = ConceptoSerializer(data=request.data)
        if serializer.is_valid():
            concepto = serializer.save()
            registrar(request, 'ALTA', 'concepto',
                      f"Alta de concepto: {concepto.descripcion}", concepto.id_concepto)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ConceptoDetail(APIView):
    permission_classes = PERMISOS_CATALOGO

    def get(self, request, pk):
        concepto = get_object_or_404(Concepto, pk=pk)
        serializer = ConceptoSerializer(concepto)
        return Response(serializer.data)

    def put(self, request, pk):
        concepto = get_object_or_404(Concepto, pk=pk)
        anterior = concepto.descripcion
        serializer = ConceptoSerializer(concepto, data=request.data)
        if serializer.is_valid():
            serializer.save()
            registrar(request, 'MODIFICACION', 'concepto',
                      f"Modificación de concepto: {anterior} -> {concepto.descripcion}", pk)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Solo se borra un concepto sin precios ni cobros. Antes arrastraba en
        cascada todos los precios de ese concepto de todas las carreras (y con
        cobros daba un error 500)."""
        from ctacte.models import PagoDetalle
        concepto = get_object_or_404(Concepto, pk=pk)
        if (Valor.objects.filter(id_concepto=concepto).exists()
                or PagoDetalle.todos.filter(id_concepto=concepto).exists()):
            return Response(
                {"error": "El concepto tiene precios o cobros registrados: no se puede eliminar."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = concepto.descripcion
        concepto.delete()
        registrar(request, 'BAJA', 'concepto', f"Eliminación de concepto: {nombre}", pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
