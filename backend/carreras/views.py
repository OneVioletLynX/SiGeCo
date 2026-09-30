from datetime import date

from django.shortcuts import render, get_object_or_404
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q, Count

from .models import Carrera, Estado, CarreraCursada
from .serializers import CarreraSerializer, EstadoSerializer, CarrerasCursadasSerializer
from auditoria.models import registrar


# ============================================================================
# 1. VISTAS DE CARRERA
# ============================================================================

def _precalcular(carreras):
    """Valores vigentes y contadores de alumnos de todas las carreras en 2
    queries (antes el serializer hacía ~8 queries por carrera)."""
    from valores.models import Valor
    ids = [c.id_carrera for c in carreras]
    valores = {}
    for v in (Valor.objects.filter(id_carrera_id__in=ids)
              .select_related("id_concepto").order_by("id_carrera_id", "-fecha_inicio", "-id_valor")):
        clave = (v.id_carrera_id, v.id_concepto.descripcion.lower())
        valores.setdefault(clave, v.importe)          # el primero es el vigente
    contadores = {}
    for fila in (CarreraCursada.objects.filter(carrera_id__in=ids)
                 .values("carrera_id", "id_estado__descripcion").annotate(n=Count("id"))):
        cid, n = fila["carrera_id"], fila["n"]
        contadores[(cid, (fila["id_estado__descripcion"] or "").lower())] = n
        contadores[(cid, None)] = contadores.get((cid, None), 0) + n
    return {"valores": valores, "contadores": contadores}


class CarreraListCreate(APIView):

    def get(self, request):
        carreras = Carrera.objects.select_related("id_estado").order_by("descripcion")
        # ?activas=1 → solo carreras activas (selectores de inscripción: una
        # carrera dada de baja no admite alumnos nuevos)
        if request.query_params.get("activas") == "1":
            carreras = carreras.filter(id_estado_id=1)
        carreras = list(carreras)
        serializer = CarreraSerializer(carreras, many=True, context={"precalculado": _precalcular(carreras)})
        return Response(serializer.data)

    def post(self, request):
        serializer = CarreraSerializer(data=request.data)
        if serializer.is_valid():
            carrera = serializer.save()
            registrar(request, 'ALTA', 'carrera',
                      f"Alta de carrera: {carrera.descripcion}",
                      carrera.id_carrera)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CarreraDetail(APIView):

    def get(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        serializer = CarreraSerializer(carrera)
        return Response(serializer.data)

    def put(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        serializer = CarreraSerializer(carrera, data=request.data)
        if serializer.is_valid():
            serializer.save()
            registrar(request, 'MODIFICACION', 'carrera',
                      f"Modificación de carrera: {carrera.descripcion}", pk)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, pk):
        carrera    = get_object_or_404(Carrera, pk=pk)
        serializer = CarreraSerializer(carrera, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            nuevo_estado = request.data.get('id_estado')
            accion  = 'BAJA' if nuevo_estado == 2 else 'MODIFICACION'
            label   = 'Baja' if nuevo_estado == 2 else 'Modificación'
            registrar(request, accion, 'carrera',
                      f"{label} de carrera: {carrera.descripcion}", pk)

            inactivados = 0
            if nuevo_estado == 2 and request.data.get('inactivar_alumnos'):
                estado_inactivo = Estado.objects.filter(descripcion__iexact="Inactivo").first()
                if estado_inactivo:
                    inactivados = CarreraCursada.objects.filter(
                        carrera=carrera,
                        id_estado__descripcion__iexact="Activo"
                    ).update(id_estado=estado_inactivo)

            data = dict(serializer.data)
            data["alumnos_inactivados"] = inactivados
            return Response(data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Borrado físico solo para carreras sin ningún dato asociado (cargadas
        por error). Antes borraba en cascada todas sus cursadas y cuotas, o
        tiraba un 500 si tenía pagos. Con datos, se da de baja (PATCH)."""
        from ctacte.models import Cuota, PagoDetalle
        carrera = get_object_or_404(Carrera, pk=pk)
        if (CarreraCursada.objects.filter(carrera=carrera).exists()
                or Cuota.objects.filter(carrera=carrera).exists()
                or PagoDetalle.todos.filter(carrera=carrera).exists()):
            return Response(
                {"error": "La carrera tiene alumnos, cuotas o pagos asociados: no se puede eliminar, solo dar de baja."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = carrera.descripcion
        with transaction.atomic():
            carrera.valores.all().delete()   # sus precios cargados
            carrera.delete()
        registrar(request, 'BAJA', 'carrera', f"Eliminación de carrera: {nombre}", pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ============================================================================
# 2. VISTAS DE ESTADO
# ============================================================================

class EstadoListCreate(APIView):
    def get(self, request):
        estados    = Estado.objects.all().order_by('id_estado')
        serializer = EstadoSerializer(estados, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = EstadoSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class EstadoDetail(APIView):
    def get(self, request, pk):
        estado     = get_object_or_404(Estado, pk=pk)
        serializer = EstadoSerializer(estado)
        return Response(serializer.data)

    def put(self, request, pk):
        estado     = get_object_or_404(Estado, pk=pk)
        serializer = EstadoSerializer(estado, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # Sin DELETE a propósito: `Estado` es una tabla compartida entre Carrera y
    # CarreraCursada (el estado de la carrera en sí Y el estado de cada
    # alumno cursándola). Borrar un estado en uso arrastraría en cascada
    # todas las carreras y cursadas que lo referencian — nada de la UI llama
    # a este endpoint, así que se saca directamente en vez de dejarlo
    # expuesto sin ninguna protección.


# ============================================================================
# 3. VISTAS DE CURSADAS
# ============================================================================

class CarreraCursadasListCreate(APIView):
    def get(self, request):
        qs         = CarreraCursada.objects.all().order_by('alumno_id')
        serializer = CarrerasCursadasSerializer(qs, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = CarrerasCursadasSerializer(data=request.data)
        if serializer.is_valid():
            cc = serializer.save()
            registrar(request, 'MODIFICACION', 'alumno',
                      f"Carrera agregada: {cc.carrera.descripcion} — {cc.alumno.apellido}, {cc.alumno.nombre}",
                      cc.alumno_id)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CarreraCursadasDetail(APIView):
    def get_object(self, alumno_id, carrera_id):
        return get_object_or_404(CarreraCursada, alumno_id=alumno_id, carrera_id=carrera_id)

    def get(self, request, alumno_id, carrera_id):
        obj        = self.get_object(alumno_id, carrera_id)
        serializer = CarrerasCursadasSerializer(obj)
        return Response(serializer.data)

    def put(self, request, alumno_id, carrera_id):
        obj        = self.get_object(alumno_id, carrera_id)
        serializer = CarrerasCursadasSerializer(obj, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, alumno_id, carrera_id):
        """
        Quitar una carrera a un alumno (decisión del usuario, 2026-09-29: "mixto").
          - Sin pagos de esa carrera (carga por error): se elimina la cursada
            y todas sus cuotas.
          - Con pagos: la cursada pasa a "Eliminado" (id 3; historial intacto)
            y se eliminan sus cuotas Pendientes todavía no vencidas; las
            vencidas y las parciales quedan como deuda. Se usa "Eliminado" y no
            "Inactivo" porque Inactivo es lo que pone la baja del alumno, y su
            reactivación (Inactivo → Activo) revivía la carrera quitada.
        """
        from ctacte.models import Cuota, PagoDetalle
        from ctacte.constantes import ESTADO_PENDIENTE, esta_vencida

        obj = self.get_object(alumno_id, carrera_id)
        alumno, carrera = obj.alumno, obj.carrera
        etiqueta = f"{carrera.descripcion} — {alumno.apellido}, {alumno.nombre}"

        tiene_pagos = PagoDetalle.objects.filter(
            pago__id_alumno_id=alumno_id, carrera_id=carrera_id
        ).exists()

        with transaction.atomic():
            cuotas = Cuota.objects.filter(alumno_id=alumno_id, carrera_id=carrera_id)
            if not tiene_pagos:
                borradas = cuotas.count()
                cuotas.delete()
                obj.delete()
                registrar(request, 'BAJA', 'alumno',
                          f"Carrera quitada (eliminada, sin pagos): {etiqueta}", alumno_id)
                return Response({
                    "resultado": "eliminada",
                    "mensaje": f"Se quitó {carrera.descripcion}. No tenía pagos: se eliminó junto con {borradas} cuota(s).",
                })

            hoy = date.today()
            a_borrar = [c.pk for c in cuotas.filter(estado_id=ESTADO_PENDIENTE)
                        if not esta_vencida(c.anio, c.mes_id, hoy) and c.mes_id != 13]
            Cuota.objects.filter(pk__in=a_borrar).delete()
            obj.id_estado_id = 3   # Eliminado
            obj.save(update_fields=["id_estado"])
            registrar(request, 'BAJA', 'alumno',
                      f"Carrera dada de baja (tiene pagos): {etiqueta}", alumno_id)
            return Response({
                "resultado": "baja",
                "mensaje": (f"{carrera.descripcion} tiene pagos registrados: quedó dada de baja en el "
                            f"historial del alumno y se anularon {len(a_borrar)} cuota(s) pendiente(s) a futuro. "
                            "La deuda vencida, si hay, se mantiene."),
            })
