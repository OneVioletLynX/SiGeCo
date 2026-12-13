# =====================================================
# PERMISOS POR ROL
#
# Para agregar un rol: agregar clave en PERMISOS_POR_ROL.
# Para cambiar accesos: modificar la lista de secciones.
#
# Toda ruta del backend tiene que estar clasificada en UNO de estos lugares
# (si no, se niega a todos: ver clasificar()):
#   - ENDPOINT_SECCION: la ve solo quien tiene esa sección.
#   - RUTAS_COMUNES:    cualquier usuario logueado (la vista igual exige login).
#   - RUTAS_PUBLICAS / PREFIJOS_PUBLICOS: sin login.
# Una ruta nueva sin clasificar hace fallar el test ClasificacionDeRutasTests
# de usuarios/tests.py. El control lo hacen RolMiddleware (middleware.py) y
# TienePermisoRol (permissions.py), los dos con clasificar().
# =====================================================

PERMISOS_POR_ROL = {
    'ADMIN': [
        'cobros', 'alumnos', 'carreras',
        'mensajes', 'reportes', 'estadisticas',
        'administracion',
    ],
    'SECRETARIA': [
        'cobros', 'alumnos', 'carreras',
        'mensajes', 'reportes', 'estadisticas',
    ],
    'COORDINADOR': [
        # Sin cobros
        'alumnos', 'carreras',
        'mensajes', 'reportes', 'estadisticas',
    ],
}

# Comienzo de ruta -> sección. Gana el comienzo más largo que coincida
# (así /api/carreras-cursadas no cae en /api/carreras).
ENDPOINT_SECCION = {
    # Cobros: pantallas de Cobros (Listado, Nuevo cobro, Deudores, Caja)
    '/ctacte/registrar-pago/': 'cobros',
    '/ctacte/pagos/':          'cobros',
    '/ctacte/metodos-pagos/':  'cobros',
    '/ctacte/cobradores/':     'cobros',
    '/ctacte/caja/':           'cobros',
    '/ctacte/estado-cuotas/':  'cobros',
    '/ctacte/pendientes/':     'cobros',
    '/ctacte/resumen-hoy/':    'cobros',
    '/ctacte/cotizar-pago/':   'cobros',
    '/ctacte/deudores/':       'cobros',
    '/ctacte/generar-cuotas/': 'cobros',   # Listado de Cobros (cuotas de un mes faltante)

    # Alumnos (también los buscadores de Cobros, Mensajería y Reportes: los tres roles tienen alumnos)
    '/api/alumnos':            'alumnos',
    '/api/carreras-cursadas':  'alumnos',  # agregar o quitar una carrera a un alumno (pantallas de Alumnos)
                                           # y cambiar su estado: egreso, baja con motivo, en masa (ALU-20/22/24)
    '/api/motivos-baja':       'alumnos',  # motivos de baja: los lee Alumnos, los edita solo ADMIN en Configuración

    # Carreras y precios (también los selectores de carrera de otros módulos)
    '/api/carreras':           'carreras',
    '/api/valores':            'carreras',  # historial de precios de la pantalla Carreras; solo lectura
    '/api/concepto':           'carreras',  # conceptos de precio; ninguna pantalla los usa, escribir solo ADMIN

    # Mensajería (mensajes/urls.py). /mensajes/api/alumnos/<id>/ es el historial
    # de la ficha del alumno: los tres roles tienen mensajes.
    '/mensajes/api':           'mensajes',

    # Reportes (Listado de alumnos, Bonos, Demográfico, Recaudación)
    '/api/generar_pdf':        'reportes',
    '/api/preview_':           'reportes',   # preview_bonos, preview_demografico, preview_recaudacion
    '/api/bonos_matriz':       'reportes',
    # Reportes de la Sesión 51: listado de alumnos, cobrado vs. esperado y
    # exportación a Excel. Los pagos anulados son de caja: van con Cobros
    # (el Coordinador no los ve, igual que el resto de Cobros).
    '/api/reportes':                   'reportes',
    '/api/reportes/anulados':          'cobros',
    '/api/reportes/exportar/anulados': 'cobros',

    # Estadísticas (las tres pestañas del tablero y el registro de exportaciones)
    '/api/seccion':            'estadisticas',
    '/api/estadisticas':       'estadisticas',

    # Administración
    '/api/auditoria':                 'administracion',
    '/api/logs':                      'administracion',
    '/usuarios/api/usuarios':         'administracion',
    '/usuarios/api/permisos-matriz':  'administracion',
    '/usuarios/api/backup':           'administracion',
}

# Cualquier usuario logueado, sin importar el rol (comienzos de ruta).
RUTAS_COMUNES = {
    '/usuarios/api/mi-cuenta/':                 'Mi cuenta: datos propios',
    '/usuarios/api/password/solicitar-cambio/': 'Mi cuenta: pedir el cambio de la propia contraseña',
    '/ctacte/resumen-mes/':                     'Inicio: cuotas del mes, lo ven los tres roles',
    '/ctacte/parametros/':                      'Vencimiento y ciclo: los leen Inicio y Cobros; cambiarlos exige ADMIN en la vista',
    '/api/estados/':                            'Catálogo de estados: filtro de Reportes > Listado de alumnos; escribir solo ADMIN',
    '/api/provincias/':                         'Catálogo geográfico: formulario de Alumnos',
    '/api/localidades/':                        'Catálogo geográfico: formulario de Alumnos y filtro de Mensajería',
}

# Sin login (ruta exacta).
RUTAS_PUBLICAS = {
    '/':                                 'Redirige al frontend',
    '/usuarios/':                        'Redirige al frontend (ruta vieja)',
    '/usuarios/logout/':                 'Redirige al frontend (ruta vieja)',
    '/usuarios/admin/dashboard/':        'Redirige al frontend (ruta vieja)',
    '/config/panel/':                    'Redirige al frontend (ruta vieja)',
    '/usuarios/api/login/':              'Login',
    '/usuarios/api/logout/':             'Cerrar sesión: borra las cookies HttpOnly; tiene que andar aunque la sesión ya haya vencido',
    '/usuarios/api/password/olvide/':    'Olvidé mi contraseña',
    '/usuarios/api/password/resetear/':  'Restablecer la contraseña con el enlace del correo',
    '/api/token/refresh/':               'Renovar la sesión con el token de renovación',
    '/config/api/':                      'Nombre y datos del instituto (los lee el menú); cambiarlos exige ADMIN en la vista',
    '/config/logo/':                     'Logo del instituto (barra y PDF); subirlo o quitarlo exige ADMIN en la vista',
}

# Sin login (comienzo de ruta).
PREFIJOS_PUBLICOS = {
    '/static/': 'Archivos estáticos',
    '/mensajes/baja/': 'Enlace del pie de los correos para no recibir más mensajes; lo abre el alumno, sin sesión. Va firmado',
}

SECCION = 'seccion'
COMUN = 'comun'
PUBLICA = 'publica'


def tiene_permiso(rol, seccion):
    return seccion in PERMISOS_POR_ROL.get(rol, [])


def get_permisos(rol):
    return PERMISOS_POR_ROL.get(rol, [])


def _prefijo_mas_largo(path, prefijos):
    candidatos = [p for p in prefijos if path.startswith(p)]
    return max(candidatos, key=len) if candidatos else None


def clasificar(path):
    """
    Devuelve (tipo, seccion) para una ruta:
      (SECCION, 'cobros'), (COMUN, None), (PUBLICA, None) o (None, None) si
      la ruta no está clasificada (se niega a todos).
    """
    if path in RUTAS_PUBLICAS or _prefijo_mas_largo(path, PREFIJOS_PUBLICOS):
        return PUBLICA, None
    pref_seccion = _prefijo_mas_largo(path, ENDPOINT_SECCION)
    pref_comun = _prefijo_mas_largo(path, RUTAS_COMUNES)
    if pref_seccion and (not pref_comun or len(pref_seccion) >= len(pref_comun)):
        return SECCION, ENDPOINT_SECCION[pref_seccion]
    if pref_comun:
        return COMUN, None
    return None, None


def seccion_desde_path(path):
    """Devuelve la sección correspondiente a un path de la API (None si no tiene)."""
    tipo, seccion = clasificar(path)
    return seccion if tipo == SECCION else None
