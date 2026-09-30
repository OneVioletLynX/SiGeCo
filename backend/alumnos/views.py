from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from django.db.models import Q, Prefetch
from .models import Alumno
from .serializers import AlumnoSerializer
from carreras.models import CarreraCursada
from auditoria.models import registrar


def _alumno_qs():
    return Alumno.objects.prefetch_related(
        Prefetch(
            'carreras_cursadas',
            queryset=CarreraCursada.objects.select_related('carrera', 'id_estado')
        )
    )


class AlumnoListCreate(APIView):
    def get(self, request):
        estado  = request.query_params.get('estado')
        carrera = request.query_params.get('carrera')
        search  = request.query_params.get('search')

        alumnos = _alumno_qs()

        # Por defecto solo activos; pasar estado=all para ver todos
        if estado == "all":
            pass
        elif estado:
            alumnos = alumnos.filter(carreras_cursadas__id_estado_id=estado)
        else:
            alumnos = alumnos.filter(carreras_cursadas__id_estado_id=1)

        if carrera and carrera != "all":
            alumnos = alumnos.filter(carreras_cursadas__carrera_id=carrera)

        if search:
            alumnos = alumnos.filter(
                Q(nombre__icontains=search)
                | Q(apellido__icontains=search)
                | Q(dni__icontains=search)
            )

        dni    = request.query_params.get('dni')
        email  = request.query_params.get('email')
        legajo = request.query_params.get('legajo')

        if dni:    alumnos = alumnos.filter(dni=dni)
        if email:  alumnos = alumnos.filter(email=email)
        if legajo: alumnos = alumnos.filter(legajo=legajo)

        alumnos = alumnos.order_by('apellido', 'nombre').distinct()
        return Response(AlumnoSerializer(alumnos, many=True).data)

    def post(self, request):
        serializer = AlumnoSerializer(data=request.data)
        if serializer.is_valid():
            alumno = serializer.save()
            registrar(request, 'ALTA', 'alumno',
                      f"Alta de alumno: {alumno.apellido}, {alumno.nombre}",
                      alumno.id_alumno)
            return Response(serializer.data, status=201)
        print(serializer.errors)
        return Response(serializer.errors, status=400)


class AlumnoDetail(APIView):
    def get(self, request, pk):
        alumno = get_object_or_404(_alumno_qs(), pk=pk)
        return Response(AlumnoSerializer(alumno).data)

    def put(self, request, pk):
        alumno     = get_object_or_404(Alumno, pk=pk)
        serializer = AlumnoSerializer(alumno, data=request.data)
        if serializer.is_valid():
            serializer.save()
            registrar(request, 'MODIFICACION', 'alumno',
                      f"Modificación de alumno: {alumno.apellido}, {alumno.nombre}", pk)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, pk):
        alumno = get_object_or_404(Alumno, pk=pk)

        if list(request.data.keys()) == ['id_estado']:
            # Baja / reactivación del ALUMNO: afecta a todas sus carreras (antes
            # solo tocaba la primera cursada — un alumno con 2 carreras seguía
            # activo en la otra y se le seguían generando cuotas).
            #   Baja (2):       Activo/Ingresante → Inactivo
            #   Reactivar (1):  Inactivo → Activo  (Finalizado/Eliminado no se tocan)
            try:
                nuevo_estado = int(request.data.get('id_estado'))
            except (TypeError, ValueError):
                return Response({"error": "Estado inválido"}, status=400)
            cursadas = alumno.carreras_cursadas.all()
            if not cursadas.exists():
                return Response({"error": "El alumno no tiene carrera asociada"}, status=400)
            if nuevo_estado == 2:
                afectadas = cursadas.filter(id_estado_id__in=[1, 5]).update(id_estado_id=2)
            elif nuevo_estado == 1:
                afectadas = cursadas.filter(id_estado_id=2).update(id_estado_id=1)
            else:
                return Response({"error": "Solo se admite baja (2) o reactivación (1)"}, status=400)
            accion = 'BAJA' if nuevo_estado == 2 else 'MODIFICACION'
            label  = 'Baja'  if nuevo_estado == 2 else 'Reactivación'
            registrar(request, accion, 'alumno',
                      f"{label} de alumno: {alumno.apellido}, {alumno.nombre} ({afectadas} carrera/s)", pk)
            return Response({"status": "estado actualizado", "carreras_afectadas": afectadas})

        serializer = AlumnoSerializer(alumno, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            registrar(request, 'MODIFICACION', 'alumno',
                      f"Modificación de alumno: {alumno.apellido}, {alumno.nombre}", pk)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        alumno = get_object_or_404(Alumno, pk=pk)
        nombre = f"{alumno.apellido}, {alumno.nombre}"
        alumno.delete()
        registrar(request, 'BAJA', 'alumno', f"Eliminación de alumno: {nombre}", pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
