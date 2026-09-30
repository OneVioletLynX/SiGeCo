# En mensajes/views.py
from django.shortcuts import get_object_or_404, render
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from django.db.models import Q  # Importante para la búsqueda OR

from auditoria.models import registrar, registrar_log

from .models import Mensaje, MensajeEnvio, PlantillaEmail
from .serializers import MensajeSerializer, MensajeEnvioSerializer, PlantillaEmailSerializer
from .destinatarios import resolver_alumnos, cupo_restante_hoy
from .mensajes_instantaneos import enviar_mensaje_instantaneo, crear_envios
from .enviar_whatsapp import enviar_whatsapp

# -------------------------------
# Vistas para la plantilla (Frontend)
# -------------------------------
def index(request):
    """
    Renderiza la página principal de mensajes.
    """
    return render(request, 'mensajes/index.html')

# -------------------------------
# Vistas principales de la API
# -------------------------------
class MensajeListCreate(APIView):
    """
    GET: lista todos los mensajes (ordenados por fecha_creacion desc) con búsqueda y paginación.
    POST: crea un nuevo mensaje y envía instantáneamente (Correo o WhatsApp) si no es programado.
    """

    def get(self, request):
        # 1. Obtener parámetros
        tipo_envio = request.GET.get('tipo_envio', '')
        search = request.GET.get('search', '').strip()

        # Paginación
        try:
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 10))
        except ValueError:
            page = 1
            page_size = 10
        # Mismo tope que Auditoría/Logs; el paginador ofrece como máximo 100
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)

        # 2. Queryset base
        qs = Mensaje.objects.all().order_by('-fecha_creacion')

        # 3. Aplicar filtros
        if tipo_envio:
            qs = qs.filter(tipo_envio=tipo_envio)

        if search:
            qs = qs.filter(
                Q(titulo__icontains=search) |
                Q(descripcion__icontains=search)
            )

        # Orden pedido desde la grilla (click en el encabezado). Lista blanca:
        # solo campos reales del modelo; Alumnos/Carreras/Envíos son calculados.
        ORDEN_PERMITIDO = {'id', 'titulo', 'descripcion', 'tipo_envio', 'fecha_envio'}
        ordering = request.GET.get('ordering', '').strip()
        if ordering.lstrip('-') in ORDEN_PERMITIDO:
            # desempate estable por id para que la paginación no repita/saltee filas
            desempate = '-id' if ordering.startswith('-') else 'id'
            qs = qs.order_by(ordering, desempate) if ordering.lstrip('-') != 'id' else qs.order_by(ordering)

        # 4. Paginación manual
        total = qs.count()
        start = (page - 1) * page_size
        end = start + page_size

        serializer = MensajeSerializer(qs[start:end], many=True)

        return Response({
            'count': total,
            'num_pages': (total + page_size - 1) // page_size,
            'page': page,
            'page_size': page_size,
            'next': end < total,
            'results': serializer.data,
        })

    def post(self, request):
        serializer = MensajeSerializer(data=request.data)

        if serializer.is_valid():
            # 1. Determinamos la fecha y guardamos el mensaje en estado 'pendiente'
            fecha_envio_aware = serializer.validated_data.get('fecha_envio')
            fecha_final = fecha_envio_aware if fecha_envio_aware else timezone.now()

            uid = getattr(request.user, 'id', None)
            nombre_creador = ""
            if uid:
                nombre_creador = f"{getattr(request.user, 'nombre', '')} {getattr(request.user, 'apellido', '')}".strip()
                if not nombre_creador:
                    nombre_creador = getattr(request.user, 'username', '')

            mensaje = serializer.save(
                fecha_envio=fecha_final,
                estado_envio='pendiente',
                creado_por_id=uid,
                creado_por_nombre=nombre_creador,
            )

            ids_alumnos = request.data.get('destino_deudores', [])
            ids_carreras = request.data.get('destino_carrera', [])
            filtros = request.data.get('filtros') or {}

            registrar(
                request, 'ALTA', 'Mensaje',
                f"Creó mensaje '{mensaje.titulo}' ({mensaje.tipo_envio})",
                entidad_id=mensaje.id,
            )

            if mensaje.tipo_envio == 'correo':
                if mensaje.en_programado:
                    # Programado: solo se crean los envíos pendientes; el poller de apps.py
                    # los procesará cuando llegue fecha_envio.
                    total = crear_envios(mensaje, ids_alumnos, ids_carreras, filtros)
                    if total == 0:
                        mensaje.estado_envio = 'fallido'
                        mensaje.save(update_fields=['estado_envio'])
                else:
                    # Instantáneo: crea los envíos y dispara el procesamiento en un hilo aparte
                    # para no bloquear el request con el envío secuencial de correos.
                    mensaje.estado_envio = 'procesando'
                    mensaje.save(update_fields=['estado_envio'])
                    enviar_mensaje_instantaneo(
                        mensaje,
                        alumnos_destino=ids_alumnos,
                        carreras_destino=ids_carreras,
                        filtros=filtros,
                    )

            elif mensaje.tipo_envio == 'whatsapp' and not mensaje.en_programado:
                destinatarios = list(resolver_alumnos(ids_alumnos, ids_carreras, filtros))

                enviados_ok = 0
                for alumno in destinatarios:
                    telefono = getattr(alumno, 'telefono', None)
                    prefijo = getattr(alumno, 'prefijo', None)
                    if telefono and prefijo:
                        exito = enviar_whatsapp(prefijo, telefono, mensaje.descripcion)
                        if exito:
                            enviados_ok += 1

                total_destinatarios = len(destinatarios)
                mensaje.estado_envio = 'enviado' if enviados_ok > 0 else 'fallido'
                mensaje.save(update_fields=['estado_envio'])

                if total_destinatarios == 0:
                    resultado_log = 'error'
                elif enviados_ok == total_destinatarios:
                    resultado_log = 'ok'
                elif enviados_ok == 0:
                    resultado_log = 'error'
                else:
                    resultado_log = 'parcial'

                registrar_log(
                    'mensajeria', 'envio_whatsapp',
                    f"Envío de WhatsApp '{mensaje.titulo}': {enviados_ok} de {total_destinatarios} enviados",
                    request=request, referencia_id=mensaje.id, resultado=resultado_log,
                    detalle={'total': total_destinatarios, 'enviados': enviados_ok},
                )

            # Devolvemos el mensaje creado con sus datos actualizados
            mensaje.refresh_from_db()
            return Response(MensajeSerializer(mensaje).data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MensajeDetail(APIView):
    """
    Maneja operaciones sobre un mensaje específico (GET, PUT, DELETE).
    """
    def get(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        serializer = MensajeSerializer(mensaje)
        return Response(serializer.data)

    def put(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        serializer = MensajeSerializer(mensaje, data=request.data)
        if serializer.is_valid():
            serializer.save()

            # Si es un correo que todavía no empezó a mandarse (todos sus envíos siguen
            # 'pendiente', o no tiene ninguno todavía), regeneramos los MensajeEnvio con los
            # destinatarios/filtros actualizados — si no, la edición de filtros no tendría
            # ningún efecto sobre a quién le llega realmente. Si ya se envió algo (enviado/
            # fallido), no se toca nada para no perder el historial de un envío en curso.
            if mensaje.tipo_envio == 'correo':
                ya_proceso = mensaje.envios.exclude(estado='pendiente').exists()
                if not ya_proceso:
                    mensaje.envios.all().delete()
                    ids_alumnos = request.data.get('destino_deudores', [])
                    ids_carreras = request.data.get('destino_carrera', [])
                    filtros = request.data.get('filtros') or {}
                    total = crear_envios(mensaje, ids_alumnos, ids_carreras, filtros)
                    mensaje.estado_envio = 'fallido' if total == 0 else 'pendiente'
                    mensaje.save(update_fields=['estado_envio'])

            registrar(request, 'MODIFICACION', 'Mensaje', f"Editó mensaje '{mensaje.titulo}'", entidad_id=mensaje.id)
            return Response(MensajeSerializer(mensaje).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        registrar(request, 'BAJA', 'Mensaje', f"Eliminó mensaje '{mensaje.titulo}'", entidad_id=mensaje.id)
        mensaje.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PreviewDestinatarios(APIView):
    """
    GET: dado destino_deudores/destino_carrera/filtros (por query string), devuelve
    el conteo y una lista liviana de los alumnos que matchean, para mostrar antes de enviar.
    """
    def get(self, request):
        ids_alumnos = [int(i) for i in request.GET.getlist('alumno') if i.isdigit()]
        ids_carreras = [int(i) for i in request.GET.getlist('carrera') if i.isdigit()]
        filtros = {}
        if request.GET.get('solo_deudores') == 'true':
            filtros['solo_deudores'] = True
        if request.GET.get('solo_egresados') == 'true':
            filtros['solo_egresados'] = True
        if request.GET.get('ingresante_anio', '').isdigit():
            filtros['ingresante_anio'] = int(request.GET['ingresante_anio'])
        localidades = [int(i) for i in request.GET.getlist('localidad') if i.isdigit()]
        if localidades:
            filtros['localidades'] = localidades

        canal = request.GET.get('canal', 'correo')

        qs = resolver_alumnos(ids_alumnos, ids_carreras, filtros)
        total = qs.count()

        if canal == 'whatsapp':
            sin_contacto = qs.filter(Q(telefono__isnull=True) | Q(telefono=0)).count()
            muestra = list(qs.values('id_alumno', 'nombre', 'apellido', 'telefono')[:20])
        else:
            sin_contacto = qs.filter(Q(email__isnull=True) | Q(email='')).count()
            muestra = list(qs.values('id_alumno', 'nombre', 'apellido', 'email')[:20])

        data = {
            'total': total,
            'sin_email': sin_contacto,  # se mantiene el nombre por compatibilidad; representa "sin contacto"
            'muestra': muestra,
            'canal': canal,
        }
        if canal == 'correo':
            data['cupo_restante_hoy'] = cupo_restante_hoy()

        return Response(data)


class MensajeReenviarFallidos(APIView):
    """POST: vuelve a poner en 'pendiente' los envíos fallidos de un mensaje y dispara su reenvío."""
    def post(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        actualizados = MensajeEnvio.objects.filter(mensaje=mensaje, estado='fallido').update(estado='pendiente', error=None)

        if actualizados:
            mensaje.estado_envio = 'procesando'
            mensaje.save(update_fields=['estado_envio'])

            registrar_log(
                'mensajeria', 'reenvio_solicitado',
                f"Se pidió reintentar {actualizados} envío(s) fallido(s) de '{mensaje.titulo}'",
                request=request, referencia_id=mensaje.id, resultado='ok',
                detalle={'reenviados': actualizados},
            )

            import threading

            def worker():
                from .mensajes_programados import procesar_envios_pendientes
                procesar_envios_pendientes(mensaje_id=mensaje.id)

            threading.Thread(target=worker, daemon=True).start()

        return Response({'reenviados': actualizados})


class MensajeEnviosList(APIView):
    """GET: detalle de envíos (por destinatario) de un mensaje, para ver quién falló."""
    def get(self, request, pk):
        envios = MensajeEnvio.objects.filter(mensaje_id=pk).select_related('alumno')
        return Response(MensajeEnvioSerializer(envios, many=True).data)


class PlantillaEmailListCreate(APIView):
    def get(self, request):
        plantillas = PlantillaEmail.objects.all()
        return Response(PlantillaEmailSerializer(plantillas, many=True).data)

    def post(self, request):
        serializer = PlantillaEmailSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class PlantillaEmailDetail(APIView):
    def put(self, request, pk):
        plantilla = get_object_or_404(PlantillaEmail, pk=pk)
        serializer = PlantillaEmailSerializer(plantilla, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        plantilla = get_object_or_404(PlantillaEmail, pk=pk)
        plantilla.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
