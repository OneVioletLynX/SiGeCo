import mimetypes

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from alumnos.models import Alumno
from auditoria.models import registrar, registrar_log
from backend.permissions import SoloAdminModifica, TienePermisoRol

from . import bajas, lista_blanca
from .destinatarios import LIMITE_CORREOS_DIARIO, correos_enviados_hoy, cupo_restante_hoy, resolver_alumnos
from .enviar_correo import nombre_remitente, remitente
from .enviar_whatsapp import formatear_numero_argentina, whatsapp_automatico
from .mensajes_instantaneos import (
    crear_envios, enviar_mensaje_instantaneo, envio_en_segundo_plano, lanzar_procesamiento,
)
from .mensajes_programados import VARIABLES, _actualizar_estado_mensaje, vista_previa
from .models import BajaMensajeria, Mensaje, MensajeAdjunto, MensajeEnvio, PlantillaEmail
from .serializers import (
    MensajeAdjuntoSerializer, MensajeEnvioSerializer, MensajeSerializer, PlantillaEmailSerializer,
    _validar_sintaxis, validar_archivo_adjunto,
)


def _nombre_usuario(request):
    nombre = f"{getattr(request.user, 'nombre', '')} {getattr(request.user, 'apellido', '')}".strip()
    return nombre or getattr(request.user, 'username', '')


def _destinatarios_del_pedido(datos):
    """Alumnos, carreras y filtros tal como los manda el formulario: en el
    query string (GET) o en el cuerpo JSON (POST)."""
    if hasattr(datos, 'getlist'):
        ids_alumnos = [int(i) for i in datos.getlist('alumno') if str(i).isdigit()]
        ids_carreras = [int(i) for i in datos.getlist('carrera') if str(i).isdigit()]
        filtros = {}
        if datos.get('solo_deudores') == 'true':
            filtros['solo_deudores'] = True
        if datos.get('solo_egresados') == 'true':
            filtros['solo_egresados'] = True
        if str(datos.get('ingresante_anio', '')).isdigit():
            filtros['ingresante_anio'] = int(datos['ingresante_anio'])
        localidades = [int(i) for i in datos.getlist('localidad') if str(i).isdigit()]
        if localidades:
            filtros['localidades'] = localidades
        return ids_alumnos, ids_carreras, filtros

    def enteros(valor):
        return [int(i) for i in (valor or []) if str(i).isdigit()]

    filtros = datos.get('filtros') if isinstance(datos.get('filtros'), dict) else {}
    return enteros(datos.get('destino_deudores')), enteros(datos.get('destino_carrera')), filtros


# -------------------------------
# Mensajes
# -------------------------------
class MensajeListCreate(APIView):
    """
    GET: lista todos los mensajes (ordenados por fecha_creacion desc) con búsqueda y paginación.
    POST: crea un mensaje con sus envíos (uno por destinatario) y, si no es
          programado, dispara el envío. Un WhatsApp sin envío automático queda
          'pendiente' para mandarlo desde la lista de envío.
    """

    def get(self, request):
        tipo_envio = request.GET.get('tipo_envio', '')
        estado = request.GET.get('estado', '')
        search = request.GET.get('search', '').strip()

        try:
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 10))
        except ValueError:
            page = 1
            page_size = 10
        # Mismo tope que Auditoría/Logs; el paginador ofrece como máximo 100
        # Tope de página: un número enorme rompía el OFFSET de MySQL (500)
        page = min(max(page, 1), 100000)
        page_size = min(max(page_size, 1), 100)

        qs = Mensaje.objects.all().order_by('-fecha_creacion')
        if tipo_envio:
            qs = qs.filter(tipo_envio=tipo_envio)
        if estado:
            qs = qs.filter(estado_envio=estado)
        if search:
            qs = qs.filter(Q(titulo__icontains=search) | Q(descripcion__icontains=search))

        # Orden pedido desde la grilla (click en el encabezado). Lista blanca:
        # solo campos reales del modelo; Destinatarios/Envíos son calculados.
        ORDEN_PERMITIDO = {'id', 'titulo', 'descripcion', 'tipo_envio', 'fecha_envio', 'estado_envio'}
        ordering = request.GET.get('ordering', '').strip()
        if ordering.lstrip('-') in ORDEN_PERMITIDO:
            # desempate estable por id para que la paginación no repita/saltee filas
            desempate = '-id' if ordering.startswith('-') else 'id'
            qs = qs.order_by(ordering, desempate) if ordering.lstrip('-') != 'id' else qs.order_by(ordering)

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
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        fecha_envio_aware = serializer.validated_data.get('fecha_envio')
        fecha_final = fecha_envio_aware if fecha_envio_aware else timezone.now()
        uid = getattr(request.user, 'id', None)

        mensaje = serializer.save(
            fecha_envio=fecha_final,
            estado_envio='pendiente',
            creado_por_id=uid,
            creado_por_nombre=_nombre_usuario(request) if uid else '',
        )
        ids_alumnos, ids_carreras, filtros = _destinatarios_del_pedido(request.data)

        registrar(
            request, 'ALTA', 'Mensaje',
            f"Creó mensaje '{mensaje.titulo}' ({mensaje.tipo_envio})",
            entidad_id=mensaje.id,
        )

        if mensaje.en_programado:
            # Programado: solo se crean los envíos pendientes; el robot de
            # apps.py los procesa cuando llegue fecha_envio.
            total = crear_envios(mensaje, ids_alumnos, ids_carreras, filtros)
            if total == 0:
                mensaje.estado_envio = 'fallido'
                mensaje.save(update_fields=['estado_envio'])
        else:
            # Instantáneo: crea los envíos y los manda en un hilo aparte (o
            # los deja listos para el envío asistido de WhatsApp).
            enviar_mensaje_instantaneo(
                mensaje, alumnos_destino=ids_alumnos, carreras_destino=ids_carreras, filtros=filtros,
            )

        mensaje.refresh_from_db()
        return Response(MensajeSerializer(mensaje).data, status=status.HTTP_201_CREATED)


class MensajeDetail(APIView):
    """GET, PUT y DELETE de un mensaje."""

    def get(self, request, pk):
        return Response(MensajeSerializer(get_object_or_404(Mensaje, pk=pk)).data)

    def put(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        serializer = MensajeSerializer(mensaje, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()

        # Si todavía no empezó a mandarse (todos sus envíos siguen 'pendiente',
        # o no tiene ninguno), se regeneran los envíos con los destinatarios y
        # filtros actualizados. Si ya se envió algo, no se toca nada para no
        # perder el historial de un envío en curso.
        if not mensaje.envios.exclude(estado='pendiente').exists():
            mensaje.envios.all().delete()
            ids_alumnos, ids_carreras, filtros = _destinatarios_del_pedido(request.data)
            total = crear_envios(mensaje, ids_alumnos, ids_carreras, filtros)
            # 'pendiente': el correo lo retoma el robot; el WhatsApp asistido
            # se manda desde la lista de envío.
            mensaje.estado_envio = 'fallido' if total == 0 else 'pendiente'
            mensaje.save(update_fields=['estado_envio'])

        registrar(request, 'MODIFICACION', 'Mensaje', f"Editó mensaje '{mensaje.titulo}'", entidad_id=mensaje.id)
        return Response(MensajeSerializer(mensaje).data)

    def delete(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        registrar(request, 'BAJA', 'Mensaje', f"Eliminó mensaje '{mensaje.titulo}'", entidad_id=mensaje.id)
        mensaje.delete()   # sus adjuntos y archivos se borran con él
        return Response(status=status.HTTP_204_NO_CONTENT)


class EstadoMensajeria(APIView):
    """
    GET: lo que la pantalla avisa arriba de la grilla: lista blanca activa
    (MSJ-03), tope diario de Gmail (MSJ-05), canal de WhatsApp, remitente y
    las variables que se pueden insertar.
    """

    def get(self, request):
        enviados = correos_enviados_hoy()
        return Response({
            'lista_blanca_activa': lista_blanca.activa(),
            'lista_blanca_cantidad': len(lista_blanca._entradas()),
            'limite_diario': LIMITE_CORREOS_DIARIO,
            'enviados_hoy': enviados,
            'cupo_restante_hoy': max(0, LIMITE_CORREOS_DIARIO - enviados),
            'whatsapp_automatico': whatsapp_automatico(),
            'remitente': remitente(),
            'variables': [{'clave': k, 'texto': v} for k, v in VARIABLES.items()],
            'puede_editar_plantillas': getattr(request.user, 'rol', None) == 'ADMIN',
        })


class PreviewDestinatarios(APIView):
    """
    GET: dado alumno/carrera/filtros (por query string), devuelve el conteo y
    una lista liviana de los alumnos que coinciden, para mostrar antes de enviar:
    cuántos no tienen contacto (MSJ-16), cuántos pidieron no recibir mensajes
    (MSJ-18) y cuántos bloquea la lista blanca.
    """

    def get(self, request):
        ids_alumnos, ids_carreras, filtros = _destinatarios_del_pedido(request.GET)
        canal = request.GET.get('canal', 'correo')

        qs = resolver_alumnos(ids_alumnos, ids_carreras, filtros)
        total = qs.count()
        con_baja = bajas.ids_con_baja(qs.values_list('pk', flat=True))
        qs_reciben = qs.exclude(pk__in=con_baja)

        if canal == 'whatsapp':
            # Sin contacto = sin teléfono o sin código de área (no se le puede escribir)
            sin_numero = (Q(telefono__isnull=True) | Q(telefono=0) | Q(prefijo__isnull=True) | Q(prefijo=0))
            sin_contacto = qs_reciben.filter(sin_numero).count()
            muestra = [
                {'id_alumno': a['id_alumno'], 'nombre': a['nombre'], 'apellido': a['apellido'],
                 'telefono': (formatear_numero_argentina(a['prefijo'], a['telefono']) or ''),
                 'no_recibe': a['id_alumno'] in con_baja}
                for a in qs.order_by('apellido', 'nombre')
                           .values('id_alumno', 'nombre', 'apellido', 'prefijo', 'telefono')[:20]
            ]
        else:
            sin_contacto = qs_reciben.filter(Q(email__isnull=True) | Q(email='')).count()
            muestra = [
                dict(a, no_recibe=a['id_alumno'] in con_baja)
                for a in qs.order_by('apellido', 'nombre').values('id_alumno', 'nombre', 'apellido', 'email')[:20]
            ]

        data = {
            'total': total,
            'sin_contacto': sin_contacto,
            'sin_email': sin_contacto,   # nombre viejo, se mantiene por compatibilidad
            'no_reciben': len(con_baja),
            'reciben': total - len(con_baja) - sin_contacto,
            'muestra': muestra,
            'canal': canal,
        }
        if canal == 'correo':
            data['cupo_restante_hoy'] = cupo_restante_hoy()

        # Lista blanca activa: cuántos de los que tienen contacto no van a recibir nada.
        if lista_blanca.activa():
            if canal == 'whatsapp':
                numeros = [formatear_numero_argentina(p, t) for p, t in qs_reciben.values_list('prefijo', 'telefono')]
                bloqueados = sum(1 for n in numeros if n and not lista_blanca.numero_permitido(n))
            else:
                contactos = qs_reciben.exclude(Q(email__isnull=True) | Q(email='')).values_list('email', flat=True)
                bloqueados = sum(1 for email in contactos if not lista_blanca.correo_permitido(email))
            data['bloqueados_lista_blanca'] = bloqueados

        return Response(data)


class VistaPreviaMensaje(APIView):
    """
    POST: cómo le llega el mensaje a un alumno concreto (MSJ-11), sin guardar
    nada. Recibe lo mismo que el formulario; si no se elige `alumno`, usa el
    primero de los destinatarios.
    """

    def post(self, request):
        datos = request.data
        tipo = datos.get('tipo_envio') if datos.get('tipo_envio') in ('correo', 'whatsapp') else 'correo'
        try:
            titulo = _validar_sintaxis(str(datos.get('titulo') or ''), 'asunto')
            descripcion = _validar_sintaxis(str(datos.get('descripcion') or ''), 'cuerpo del mensaje')
        except Exception as e:
            detalle = getattr(e, 'detail', [str(e)])
            return Response({'error': ' '.join(str(d) for d in detalle)}, status=status.HTTP_400_BAD_REQUEST)

        plantilla = None
        if tipo == 'correo' and str(datos.get('plantilla') or '').isdigit():
            plantilla = PlantillaEmail.objects.filter(pk=int(datos['plantilla'])).first()

        alumno = None
        if str(datos.get('alumno') or '').isdigit():
            alumno = Alumno.objects.filter(pk=int(datos['alumno'])).first()
        else:
            ids_alumnos, ids_carreras, filtros = _destinatarios_del_pedido(datos)
            alumno = (resolver_alumnos(ids_alumnos, ids_carreras, filtros)
                      .exclude(pk__in=bajas.ids_con_baja()).order_by('apellido', 'nombre').first())
        if not alumno:
            return Response({'error': 'Elegí al menos un destinatario para ver cómo le llega el mensaje.'},
                            status=status.HTTP_400_BAD_REQUEST)

        mensaje = Mensaje(titulo=titulo, descripcion=descripcion, tipo_envio=tipo, plantilla=plantilla)
        try:
            previa = vista_previa(mensaje, alumno)
        except Exception as e:
            return Response({'error': f"No se pudo armar el mensaje: {e}"}, status=status.HTTP_400_BAD_REQUEST)

        return Response(dict(previa, alumno={
            'id_alumno': alumno.pk, 'nombre': alumno.nombre, 'apellido': alumno.apellido,
        }))


class MensajeReenviarFallidos(APIView):
    """POST: vuelve a poner en 'pendiente' los envíos fallidos de un mensaje y dispara su reenvío.
    No reintenta a quien pidió no recibir mensajes."""

    def post(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        actualizados = (MensajeEnvio.objects.filter(mensaje=mensaje, estado='fallido')
                        .exclude(alumno_id__in=bajas.ids_con_baja())
                        .update(estado='pendiente', error=None))

        if actualizados:
            automatico = envio_en_segundo_plano(mensaje)
            mensaje.estado_envio = 'procesando' if automatico else 'pendiente'
            mensaje.save(update_fields=['estado_envio'])

            registrar_log(
                'mensajeria', 'reenvio_solicitado',
                f"Se pidió reintentar {actualizados} envío(s) fallido(s) de '{mensaje.titulo}'",
                request=request, referencia_id=mensaje.id, resultado='ok',
                detalle={'reenviados': actualizados},
            )

            if automatico:
                lanzar_procesamiento(mensaje.id)

        return Response({'reenviados': actualizados})


class MensajeEnviosList(APIView):
    """GET: los destinatarios de un mensaje con el estado de cada envío. En
    WhatsApp es la lista de envío asistido (número y texto personalizado)."""

    def get(self, request, pk):
        envios = (MensajeEnvio.objects.filter(mensaje_id=pk)
                  .select_related('alumno', 'mensaje')
                  .order_by('alumno__apellido', 'alumno__nombre', 'id'))
        return Response(MensajeEnvioSerializer(envios, many=True).data)


class MensajeEnvioMarcar(APIView):
    """
    POST {"enviado": true|false}: en el envío asistido de WhatsApp, deja
    constancia de que ese destinatario ya fue contactado (o lo deshace).
    """

    def post(self, request, pk):
        envio = get_object_or_404(MensajeEnvio.objects.select_related('mensaje', 'alumno'), pk=pk)

        if envio.mensaje.tipo_envio != 'whatsapp':
            return Response({'error': 'Solo se marcan a mano los envíos de WhatsApp.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if envio.estado == 'procesando':
            return Response({'error': 'Este envío se está mandando en este momento.'},
                            status=status.HTTP_409_CONFLICT)
        if not lista_blanca.numero_permitido(envio.telefono):
            return Response({'error': lista_blanca.MOTIVO_BLOQUEO}, status=status.HTTP_403_FORBIDDEN)

        enviado = request.data.get('enviado', True)
        if enviado not in (True, False):
            return Response({'error': "El campo 'enviado' debe ser true o false."},
                            status=status.HTTP_400_BAD_REQUEST)
        if enviado and envio.alumno_id and bajas.tiene_baja(envio.alumno_id):
            return Response({'error': bajas.MOTIVO_BAJA}, status=status.HTTP_409_CONFLICT)

        if enviado:
            if envio.estado != 'enviado':
                envio.estado = 'enviado'
                envio.error = None
                envio.intentos += 1
                envio.fecha_envio = timezone.now()
        else:
            envio.estado = 'pendiente'
            envio.error = None
            envio.fecha_envio = None
        envio.save(update_fields=['estado', 'error', 'intentos', 'fecha_envio'])

        _actualizar_estado_mensaje(envio.mensaje_id)
        mensaje = Mensaje.objects.get(pk=envio.mensaje_id)
        return Response({
            'envio': MensajeEnvioSerializer(envio).data,
            'mensaje': {'id': mensaje.id, 'estado_envio': mensaje.estado_envio,
                        'envios_resumen': MensajeSerializer(mensaje).data['envios_resumen']},
        })


# -------------------------------
# Adjuntos (MSJ-17)
# -------------------------------
class AdjuntoSubir(APIView):
    """POST (multipart, campo 'archivo'): sube un adjunto todavía sin mensaje.
    Se vincula al guardar el correo; si no se usa, el robot lo borra al día."""
    parser_classes = [MultiPartParser]

    def post(self, request):
        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response({'error': 'Elegí un archivo para adjuntar.'}, status=status.HTTP_400_BAD_REQUEST)
        error = validar_archivo_adjunto(archivo)
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)

        tipo = archivo.content_type or mimetypes.guess_type(archivo.name)[0] or 'application/octet-stream'
        adjunto = MensajeAdjunto.objects.create(
            archivo=archivo, nombre=archivo.name[:255], tamanio=archivo.size, tipo=tipo[:100],
            subido_por_id=getattr(request.user, 'id', None),
        )
        return Response(MensajeAdjuntoSerializer(adjunto).data, status=status.HTTP_201_CREATED)


class AdjuntoDetail(APIView):
    """GET: descarga el archivo. DELETE: lo borra si todavía no se mandó."""

    def get(self, request, pk):
        adjunto = get_object_or_404(MensajeAdjunto, pk=pk)
        try:
            archivo = adjunto.archivo.open('rb')
        except FileNotFoundError:
            raise Http404("El archivo ya no está en el servidor.")
        return FileResponse(archivo, as_attachment=True, filename=adjunto.nombre,
                            content_type=adjunto.tipo or 'application/octet-stream')

    def delete(self, request, pk):
        adjunto = get_object_or_404(MensajeAdjunto, pk=pk)
        if adjunto.mensaje_id and adjunto.mensaje.envios.exclude(estado='pendiente').exists():
            return Response({'error': 'Este correo ya empezó a salir: sus adjuntos no se pueden sacar.'},
                            status=status.HTTP_409_CONFLICT)
        adjunto.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# -------------------------------
# Mensajes de un alumno: historial y baja (MSJ-14, MSJ-18)
# -------------------------------
def _datos_alumno(alumno):
    baja = BajaMensajeria.objects.filter(alumno=alumno).first()
    envios = (MensajeEnvio.objects.filter(alumno=alumno).select_related('mensaje')
              .order_by('-mensaje__fecha_envio', '-id')[:50])
    return {
        'recibe': baja is None,
        'baja': None if baja is None else {
            'fecha': baja.fecha, 'origen': baja.origen,
            'origen_texto': baja.get_origen_display(), 'registrado_por': baja.registrado_por,
        },
        'envios': [{
            'id': e.id,
            'mensaje_id': e.mensaje_id,
            'titulo': e.mensaje.titulo,
            'canal': e.mensaje.tipo_envio,
            'fecha': e.fecha_envio or e.mensaje.fecha_envio,
            'estado': e.estado,
            'error': e.error,
        } for e in envios],
    }


class MensajesDeAlumno(APIView):
    """
    GET: qué mensajes se le mandaron al alumno, cuándo y si salieron, y si
    recibe mensajes. POST {"recibe": true|false}: el personal lo da de baja
    de Mensajería o lo vuelve a habilitar (queda en la auditoría).
    """

    def get(self, request, pk):
        alumno = get_object_or_404(Alumno, pk=pk)
        return Response(_datos_alumno(alumno))

    def post(self, request, pk):
        alumno = get_object_or_404(Alumno, pk=pk)
        recibe = request.data.get('recibe')
        if recibe not in (True, False):
            return Response({'error': "El campo 'recibe' debe ser true o false."},
                            status=status.HTTP_400_BAD_REQUEST)
        nombre = f"{alumno.apellido}, {alumno.nombre}"
        if recibe:
            if bajas.volver_a_habilitar(alumno.pk):
                registrar(request, 'MODIFICACION', 'Alumno',
                          f"Volvió a habilitar los mensajes a {nombre}", entidad_id=alumno.pk)
        else:
            _, creada = bajas.dar_de_baja(alumno.pk, 'personal', _nombre_usuario(request))
            if creada:
                registrar(request, 'MODIFICACION', 'Alumno',
                          f"Dio de baja de Mensajería a {nombre}", entidad_id=alumno.pk)
        return Response(_datos_alumno(alumno))


def baja_publica(request, token):
    """
    Página pública del enlace del pie de los correos (MSJ-18). GET muestra la
    confirmación; POST da la baja. Sin sesión: la abre el alumno.
    """
    contacto = ''
    try:
        from config.models import ConfigInstituto
        config = ConfigInstituto.objects.only('email_contacto').first()
        contacto = (config.email_contacto if config else '') or ''
    except Exception:
        pass   # sin configuración cargada la página igual funciona
    contexto = {
        'instituto': nombre_remitente() or 'el instituto',
        'contacto': contacto,
        'estado': 'confirmar',
    }

    alumno_id = bajas.alumno_del_token(token)
    alumno = Alumno.objects.filter(pk=alumno_id).first() if alumno_id else None
    if not alumno:
        contexto['estado'] = 'invalido'
        return render(request, 'mensajes/baja.html', contexto, status=404)

    contexto['nombre'] = alumno.nombre
    if request.method == 'POST':
        _, creada = bajas.dar_de_baja(alumno.pk, 'alumno')
        if creada:
            registrar_log(
                'mensajeria', 'baja_alumno',
                f"{alumno.apellido}, {alumno.nombre} pidió no recibir más mensajes",
                referencia_id=alumno.pk, resultado='ok',
            )
        contexto['estado'] = 'listo'
    elif bajas.tiene_baja(alumno.pk):
        contexto['estado'] = 'ya_estaba'
    return render(request, 'mensajes/baja.html', contexto)


# -------------------------------
# Plantillas de correo (MSJ-15): leer cualquiera, crear/cambiar/borrar solo ADMIN
# -------------------------------
PERMISOS_PLANTILLAS = [IsAuthenticated, TienePermisoRol, SoloAdminModifica]


class PlantillaEmailListCreate(APIView):
    permission_classes = PERMISOS_PLANTILLAS

    def get(self, request):
        return Response(PlantillaEmailSerializer(PlantillaEmail.objects.all(), many=True).data)

    def post(self, request):
        serializer = PlantillaEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        plantilla = serializer.save()
        registrar(request, 'ALTA', 'Plantilla', f"Creó la plantilla de correo '{plantilla.nombre}'",
                  entidad_id=plantilla.id)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class PlantillaEmailDetail(APIView):
    permission_classes = PERMISOS_PLANTILLAS

    def put(self, request, pk):
        plantilla = get_object_or_404(PlantillaEmail, pk=pk)
        serializer = PlantillaEmailSerializer(plantilla, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        registrar(request, 'MODIFICACION', 'Plantilla', f"Editó la plantilla de correo '{plantilla.nombre}'",
                  entidad_id=plantilla.id)
        return Response(serializer.data)

    def delete(self, request, pk):
        plantilla = get_object_or_404(PlantillaEmail, pk=pk)
        registrar(request, 'BAJA', 'Plantilla', f"Eliminó la plantilla de correo '{plantilla.nombre}'",
                  entidad_id=plantilla.id)
        plantilla.delete()   # los mensajes que la usaban quedan sin plantilla (SET_NULL)
        return Response(status=status.HTTP_204_NO_CONTENT)
