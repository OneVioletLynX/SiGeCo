from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from django.db.models import Q, Prefetch, Sum, Count, F
from django.db.models.deletion import ProtectedError
from .models import Alumno
from .serializers import AlumnoSerializer
from carreras.models import CarreraCursada
from carreras import estados
from auditoria.models import registrar
from backend.permisos import get_permisos
from backend.parametros import id_de


def _deuda_vencida(alumno_ids):
    """Saldo y cantidad de cuotas vencidas por alumno (ALU-26), en una sola
    consulta. Sin recargo: es lo mismo que cuenta Cobros como "vencido"."""
    from ctacte.models import Cuota
    from ctacte.constantes import ESTADOS_DEUDA
    from ctacte.services import q_vencidas
    filas = (Cuota.objects.filter(q_vencidas(), alumno_id__in=alumno_ids, estado_id__in=ESTADOS_DEUDA)
             .values('alumno_id')
             .annotate(saldo=Sum(F('importe') - F('importe_pagado')), cuotas=Count('pk')))
    return {f['alumno_id']: (f['saldo'] or 0, f['cuotas']) for f in filas}


def _alumno_qs():
    return Alumno.objects.select_related('ciudad__departamento').prefetch_related(
        Prefetch(
            'carreras_cursadas',
            queryset=CarreraCursada.objects.select_related('carrera', 'id_estado')
        )
    )


def _entero(valor, defecto, minimo=0, maximo=None):
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return defecto
    n = max(n, minimo)
    return min(n, maximo) if maximo is not None else n


def _ordenar_listado(alumnos, orden, asc):
    """ALU-02: el orden de las columnas del listado, hecho en la base (antes
    se ordenaban en el navegador los 1.400 alumnos). Desempate: apellido y
    nombre. Mismos criterios que tenía la pantalla:
    - carrera: la primera alfabéticamente;
    - estado: primero los que cursan alguna carrera activa;
    - ingreso: el año de la cursada activa (o el de la primera);
    - deuda: saldo de las cuotas vencidas (sin recargo, como Cobros)."""
    from django.db.models import Case, When, IntegerField, Max, Min, OuterRef, Subquery, Value, DecimalField
    from django.db.models.functions import Coalesce
    desempate = ['apellido', 'nombre', 'id_alumno']
    if orden == 'carrera':
        alumnos = alumnos.annotate(_o=Min('carreras_cursadas__carrera__descripcion'))
    elif orden == 'estado':
        alumnos = alumnos.annotate(_o=Max(Case(
            When(carreras_cursadas__id_estado_id=estados.ACTIVO, then=Value(1)),
            default=Value(0), output_field=IntegerField())))
        asc = not asc     # "ascendente" = los activos primero, como antes
    elif orden == 'ingreso':
        alumnos = alumnos.annotate(_o=Coalesce(
            Max(Case(When(carreras_cursadas__id_estado_id=estados.ACTIVO,
                          then='carreras_cursadas__anio_ingreso'), output_field=IntegerField())),
            Min('carreras_cursadas__anio_ingreso'), Value(0), output_field=IntegerField()))
    elif orden == 'deuda':
        from ctacte.models import Cuota
        from ctacte.constantes import ESTADOS_DEUDA
        from ctacte.services import q_vencidas
        saldo = (Cuota.objects.filter(q_vencidas(), alumno_id=OuterRef('pk'), estado_id__in=ESTADOS_DEUDA)
                 .values('alumno_id').annotate(s=Sum(F('importe') - F('importe_pagado'))).values('s'))
        alumnos = alumnos.annotate(_o=Coalesce(Subquery(saldo, output_field=DecimalField(max_digits=14, decimal_places=2)),
                                               Value(0), output_field=DecimalField(max_digits=14, decimal_places=2)))
    else:
        return alumnos.order_by(*(desempate if asc else ['-apellido', '-nombre', '-id_alumno']))
    return alumnos.order_by('_o' if asc else '-_o', *desempate)


class AlumnoListCreate(APIView):
    def get(self, request):
        estado  = request.query_params.get('estado')
        carrera = request.query_params.get('carrera')
        search  = request.query_params.get('search')

        alumnos = _alumno_qs()

        # Por defecto solo activos; pasar estado=all para ver todos.
        # Estado y carrera van en un mismo filter() para que apliquen a la MISMA
        # cursada (en dos filter() separados, un alumno activo en otra carrera
        # aparecía como activo en una carrera donde está dado de baja).
        filtro_cursada = {}
        if estado == "all":
            pass
        elif estado:
            filtro_cursada['carreras_cursadas__id_estado_id'] = id_de(estado, 'estado')
        else:
            filtro_cursada['carreras_cursadas__id_estado_id'] = estados.ACTIVO

        if carrera and carrera != "all":
            filtro_cursada['carreras_cursadas__carrera_id'] = id_de(carrera, 'carrera')

        if filtro_cursada:
            alumnos = alumnos.filter(**filtro_cursada)

        if search:
            alumnos = alumnos.filter(
                Q(nombre__icontains=search)
                | Q(apellido__icontains=search)
                | Q(dni__icontains=search)
                | Q(legajo__icontains=search)
                | Q(email__icontains=search)
            )

        dni    = request.query_params.get('dni')
        email  = request.query_params.get('email')
        legajo = request.query_params.get('legajo')

        if dni:    alumnos = alumnos.filter(dni=dni)
        if email:  alumnos = alumnos.filter(email=email)
        if legajo: alumnos = alumnos.filter(legajo=legajo)

        alumnos = alumnos.order_by('apellido', 'nombre').distinct()

        # ALU-02: con ?por_pagina=N la respuesta viene paginada y ordenada en
        # el servidor ({total, resultados}); sin él, la lista completa como
        # siempre (la usan Cobros, Mensajería y el buscador de la barra).
        paginado = request.query_params.get('por_pagina')
        total = None
        if paginado:
            alumnos = _ordenar_listado(alumnos, request.query_params.get('orden'),
                                       request.query_params.get('dir') != 'desc')
            total = alumnos.count()
            por_pagina = _entero(paginado, 20, 1, 200)
            desde = _entero(request.query_params.get('desde'), 0, 0)
            alumnos = alumnos[desde:desde + por_pagina]

        # ?limite=N (1 a 50): el buscador de la barra superior pide solo las
        # primeras coincidencias, no el padrón entero.
        limite = request.query_params.get('limite')
        if limite and limite.isdigit() and not paginado:
            alumnos = alumnos[:max(1, min(int(limite), 50))]
        datos = AlumnoSerializer(alumnos, many=True).data

        # Deuda vencida en el listado (ALU-26): solo a roles con Cobros y solo
        # si la pantalla la pide (el buscador de la barra no la necesita).
        if request.query_params.get('con_deuda') == '1' and                 'cobros' in get_permisos(getattr(request.user, 'rol', None)):
            deuda = _deuda_vencida([a['id_alumno'] for a in datos])
            for a in datos:
                saldo, cuotas = deuda.get(a['id_alumno'], (0, 0))
                a['deuda_vencida'] = f"{saldo:.2f}"
                a['cuotas_vencidas'] = cuotas
        if total is not None:
            return Response({"total": total, "resultados": datos})
        return Response(datos)

    def post(self, request):
        serializer = AlumnoSerializer(data=request.data)
        if serializer.is_valid():
            alumno = serializer.save()
            registrar(request, 'ALTA', 'alumno',
                      f"Alta de alumno: {alumno.apellido}, {alumno.nombre}",
                      alumno.id_alumno)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)


# ALU-05: la auditoría dice qué cambió (antes → después)
CAMPOS_AUDITADOS = {
    "legajo": "legajo", "nombre": "nombre", "apellido": "apellido", "fecha_nacimiento": "fecha de nacimiento",
    "dni": "DNI", "cuit": "CUIT", "ciudad_id": "localidad", "direccion": "calle", "numero": "número",
    "piso": "piso", "departamento": "departamento", "prefijo": "característica", "telefono": "teléfono",
    "email": "correo", "genero": "género",
    "nacionalidad": "nacionalidad", "telefono_alternativo": "otro teléfono",
    "contacto_emergencia": "contacto de emergencia", "telefono_emergencia": "teléfono de emergencia",
    "observaciones": "observaciones",
}


def _foto(alumno):
    return {campo: getattr(alumno, campo) for campo in CAMPOS_AUDITADOS}


def _diferencias(antes, despues):
    cambios = []
    for campo, nombre in CAMPOS_AUDITADOS.items():
        a, d = antes.get(campo), despues.get(campo)
        if (a in (None, "") and d in (None, "")) or a == d:
            continue
        mostrar = lambda v: "—" if v in (None, "") else (v.strftime("%d/%m/%Y") if hasattr(v, "strftime") else str(v))
        cambios.append(f"{nombre}: {mostrar(a)} → {mostrar(d)}")
    return cambios


def _registrar_modificacion(request, alumno, antes):
    cambios = _diferencias(antes, _foto(alumno))
    detalle = "; ".join(cambios) if cambios else "sin cambios en los datos"
    registrar(request, 'MODIFICACION', 'alumno',
              f"Modificación de alumno: {alumno.apellido}, {alumno.nombre} ({detalle})"[:500], alumno.pk)


class AlumnoDetail(APIView):
    def get(self, request, pk):
        alumno = get_object_or_404(_alumno_qs(), pk=pk)
        return Response(AlumnoSerializer(alumno).data)

    def put(self, request, pk):
        alumno     = get_object_or_404(Alumno, pk=pk)
        antes      = _foto(alumno)
        serializer = AlumnoSerializer(alumno, data=request.data)
        if serializer.is_valid():
            serializer.save()
            _registrar_modificacion(request, alumno, antes)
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
            nuevo_estado = estados.como_estado(request.data.get('id_estado'))
            if nuevo_estado is None:
                return Response({"error": "Estado inválido"}, status=400)
            cursadas = alumno.carreras_cursadas.all()
            if not cursadas.exists():
                return Response({"error": "El alumno no tiene carrera asociada"}, status=400)
            if nuevo_estado == estados.INACTIVO:
                # Misma regla que el cambio de estado (ALU-22): borra las cuotas
                # no vencidas y deja fecha de baja (sin motivo por esta vía).
                from carreras import cambio_estado as ce
                filas = ce.evaluar(cursadas.filter(id_estado_id__in=estados.EN_CURSO).select_related("carrera"),
                                   estados.INACTIVO)
                afectadas, _ = ce.aplicar(filas, estados.INACTIVO)
            elif nuevo_estado == estados.ACTIVO:
                # ERR-014: solo en carreras activas (antes lo reactivaba en una
                # carrera dada de baja y se le volvían a generar cuotas)
                afectadas = cursadas.filter(id_estado_id=estados.INACTIVO, carrera__id_estado_id=estados.ACTIVO).update(
                    id_estado_id=estados.ACTIVO)
                if not afectadas:
                    return Response({"error": "No hay carreras para reactivar: las que tenía están dadas de baja."},
                                    status=400)
            else:
                return Response({"error": "Solo se admite baja (2) o reactivación (1)"}, status=400)
            accion = 'BAJA' if nuevo_estado == estados.INACTIVO else 'MODIFICACION'
            label  = 'Baja'  if nuevo_estado == estados.INACTIVO else 'Reactivación'
            registrar(request, accion, 'alumno',
                      f"{label} de alumno: {alumno.apellido}, {alumno.nombre} ({afectadas} carrera/s)", pk)
            return Response({"status": "estado actualizado", "carreras_afectadas": afectadas})

        antes = _foto(alumno)
        serializer = AlumnoSerializer(alumno, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            _registrar_modificacion(request, alumno, antes)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        # ERR-005: borrar es solo de Administración, y solo un alumno sin
        # cuotas (cargado por error). Con cuotas o cobros se da de baja.
        if getattr(request.user, 'rol', None) != 'ADMIN':
            return Response({"error": "Solo Administración puede eliminar un alumno."},
                            status=status.HTTP_403_FORBIDDEN)
        alumno = get_object_or_404(Alumno, pk=pk)
        nombre = f"{alumno.apellido}, {alumno.nombre}"
        from ctacte.models import Cuota
        if Cuota.objects.filter(alumno=alumno).exists():
            return Response(
                {"error": "El alumno tiene cuotas generadas y no se puede eliminar. Dalo de baja."},
                status=status.HTTP_409_CONFLICT,
            )
        # Un alumno con cobros no se borra (se perdería su historia de pagos
        # y cambiaría la recaudación): se da de baja su cursada.
        try:
            alumno.delete()
        except ProtectedError:
            return Response(
                {"error": "El alumno tiene cobros registrados y no se puede eliminar. "
                          "Dalo de baja desde su cursada."},
                status=status.HTTP_409_CONFLICT,
            )
        registrar(request, 'BAJA', 'alumno', f"Eliminación de alumno: {nombre}", pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlantillaImportacion(APIView):
    """ALU-25: plantilla .xlsx para el alta masiva."""
    def get(self, request):
        from django.http import HttpResponse
        from .importar import plantilla
        r = HttpResponse(plantilla(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        r['Content-Disposition'] = 'attachment; filename="plantilla_alumnos.xlsx"'
        return r


class ImportarAlumnos(APIView):
    """ALU-25: POST multipart con `archivo` (la plantilla completa). Sin
    `confirmar` devuelve la vista previa fila por fila; con `confirmar=1`
    da de alta solo las filas sin errores, todas juntas."""
    def post(self, request):
        from django.db import transaction
        from .importar import leer
        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response({"error": "Elegí el archivo de la plantilla."}, status=400)
        filas, error = leer(archivo)
        if error:
            return Response({"error": error}, status=400)
        validas = [f for f in filas if not f["errores"]]
        resumen = {
            "total": len(filas), "validas": len(validas), "con_errores": len(filas) - len(validas),
            "filas": [{"fila": f["fila"], "alumno": f["alumno"], "dni": f["dni"], "errores": f["errores"]}
                      for f in filas],
        }
        if request.data.get('confirmar') not in ('1', 'true', True):
            return Response({**resumen, "vista_previa": True})
        if not validas:
            return Response({"error": "No hay filas sin errores para importar."}, status=400)
        with transaction.atomic():
            for f in validas:
                alumno = f["serializer"].save()
                registrar(request, 'ALTA', 'alumno',
                          f"Alta de alumno (importación): {alumno.apellido}, {alumno.nombre}", alumno.id_alumno)
        return Response({**resumen, "vista_previa": False, "importados": len(validas),
                         "mensaje": f"Se dieron de alta {len(validas)} alumno(s)."
                                    + (f" {resumen['con_errores']} fila(s) con errores quedaron afuera." if resumen['con_errores'] else "")})


# =====================================================================
# ALU-28: documentación del alumno
# =====================================================================
MAX_BYTES_DOCUMENTO = 5 * 1024 * 1024
MAX_DOCUMENTOS = 30
# Extensión → (tipo de contenido, primeros bytes del archivo). Se mira el
# contenido real además de la extensión: un .pdf que no es PDF no entra.
FORMATOS_DOCUMENTO = {
    '.pdf':  ('application/pdf', (b'%PDF',)),
    '.jpg':  ('image/jpeg', (b'\xff\xd8\xff',)),
    '.jpeg': ('image/jpeg', (b'\xff\xd8\xff',)),
    '.png':  ('image/png', (b'\x89PNG\r\n\x1a\n',)),
}


def _error_documento(archivo):
    import os
    extension = os.path.splitext(archivo.name or '')[1].lower()
    if extension not in FORMATOS_DOCUMENTO:
        return None, "Solo se pueden subir PDF o imágenes JPG o PNG."
    if archivo.size == 0:
        return None, "El archivo está vacío."
    if archivo.size > MAX_BYTES_DOCUMENTO:
        return None, "El archivo pesa más de 5 MB. Escanealo con menos resolución o en blanco y negro."
    tipo, firmas = FORMATOS_DOCUMENTO[extension]
    inicio = archivo.read(8)
    archivo.seek(0)
    if not any(inicio.startswith(f) for f in firmas):
        return None, "El archivo no es lo que dice su extensión (por ejemplo, una foto renombrada a .pdf)."
    return tipo, None


def _documento_json(d):
    return {
        "id": d.pk, "tipo": d.tipo, "tipo_texto": d.get_tipo_display(), "descripcion": d.descripcion,
        "nombre": d.nombre, "tamanio": d.tamanio, "content_type": d.content_type,
        "subido_por": d.subido_por or "—", "fecha": d.fecha.isoformat(),
    }


def _puede_borrar_documentos(usuario):
    return getattr(usuario, 'rol', None) in ('ADMIN', 'SECRETARIA')


class DocumentosAlumno(APIView):
    """GET: documentos del alumno. POST (multipart: archivo, tipo,
    descripcion): sube uno. Cualquiera con acceso a Alumnos."""

    def get(self, request, pk):
        from .models import DocumentoAlumno
        alumno = get_object_or_404(Alumno, pk=pk)
        docs = DocumentoAlumno.objects.filter(alumno=alumno)
        return Response({
            "documentos": [_documento_json(d) for d in docs],
            "tipos": [{"valor": v, "texto": t} for v, t in DocumentoAlumno.TIPOS],
            "puede_borrar": _puede_borrar_documentos(request.user),
        })

    def post(self, request, pk):
        from .models import DocumentoAlumno
        alumno = get_object_or_404(Alumno, pk=pk)
        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response({"error": "Elegí el archivo.", "errores": {"archivo": "Elegí el archivo."}}, status=400)
        tipo_contenido, error = _error_documento(archivo)
        if error:
            return Response({"error": error, "errores": {"archivo": error}}, status=400)
        tipo = request.data.get('tipo') or 'OTRO'
        if tipo not in dict(DocumentoAlumno.TIPOS):
            return Response({"error": "Elegí qué documento es.", "errores": {"tipo": "Elegí qué documento es."}}, status=400)
        if DocumentoAlumno.objects.filter(alumno=alumno).count() >= MAX_DOCUMENTOS:
            return Response({"error": f"El alumno ya tiene {MAX_DOCUMENTOS} documentos: borrá alguno que no sirva."}, status=400)
        u = request.user
        nombre_usuario = f"{getattr(u, 'nombre', '')} {getattr(u, 'apellido', '')}".strip() or getattr(u, 'username', '')
        doc = DocumentoAlumno.objects.create(
            alumno=alumno, tipo=tipo, descripcion=(request.data.get('descripcion') or '').strip()[:150],
            archivo=archivo, nombre=(archivo.name or 'documento')[:255], tamanio=archivo.size,
            content_type=tipo_contenido, subido_por=nombre_usuario[:200],
            subido_por_usuario=getattr(u, 'id', None),
        )
        registrar(request, 'ALTA', 'alumno',
                  f"Documento agregado a {alumno.apellido}, {alumno.nombre}: {doc.get_tipo_display()} ({doc.nombre})"[:500],
                  alumno.pk)
        return Response(_documento_json(doc), status=201)


class DocumentoAlumnoDetalle(APIView):
    """GET: baja el archivo (con sesión). DELETE: ADMIN y SECRETARIA."""

    def _doc(self, pk, doc_id):
        from .models import DocumentoAlumno
        return get_object_or_404(DocumentoAlumno.objects.select_related('alumno'), pk=doc_id, alumno_id=pk)

    def get(self, request, pk, doc_id):
        from django.http import FileResponse, Http404
        doc = self._doc(pk, doc_id)
        try:
            archivo = doc.archivo.open('rb')
        except (FileNotFoundError, OSError):
            raise Http404("El archivo ya no está en el servidor.")
        # inline: un PDF o una foto se ven en el navegador; nosniff evita que
        # se interprete como otra cosa
        respuesta = FileResponse(archivo, as_attachment=request.GET.get('descargar') == '1',
                                 filename=doc.nombre, content_type=doc.content_type or 'application/octet-stream')
        respuesta['X-Content-Type-Options'] = 'nosniff'
        return respuesta

    def delete(self, request, pk, doc_id):
        if not _puede_borrar_documentos(request.user):
            return Response({"error": "Solo Administración y Secretaría pueden borrar documentos."}, status=403)
        doc = self._doc(pk, doc_id)
        alumno = doc.alumno
        texto = f"Documento borrado de {alumno.apellido}, {alumno.nombre}: {doc.get_tipo_display()} ({doc.nombre})"
        doc.delete()
        registrar(request, 'BAJA', 'alumno', texto[:500], alumno.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
