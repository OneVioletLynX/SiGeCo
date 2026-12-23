"""Arranca y detiene SiGeCo en una PC con Windows (uso real, no desarrollo).

    python servidor.py abrir     abre SiGeCo en el navegador; si no estaba andando,
                                 lo levanta (lo usa el acceso directo del Escritorio)
    python servidor.py iniciar   lo mismo, mostrando el avance en la consola
                                 (--sin-navegador: no abre el navegador)
    python servidor.py detener   apaga los servidores y el ícono
    python servidor.py estado    dice qué está andando
    python servidor.py acceso-directo
                                 crea el acceso directo "SiGeCo" en el Escritorio
    python servidor.py inicio-automatico si|no
                                 que SiGeCo arranque solo al prender la PC (o no)

Cómo funciona: el ícono de SiGeCo junto al reloj de Windows ("bandeja") es el
que levanta los dos servidores y los vigila. Abrir el sistema muchas veces no
levanta servidores de más: si ya están andando, solo se abre el navegador.
Cerrar el navegador no los apaga (las tareas diarias y los mensajes
programados siguen corriendo); se apagan desde el menú del ícono, con
detener-sigeco.bat o al apagar la PC.

Cada sitio corre con waitress en un proceso propio y sin ventana; lo que
escriben queda en <sitio>/logs/consola.log y lo del ícono en
backend/logs/bandeja.log. Direcciones: las de BACKEND_URL y FRONTEND_URL del
backend/.env (por defecto http://127.0.0.1:8000 y http://127.0.0.1:8001).
"""
import ctypes
import hashlib
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parent
SCRIPT = RAIZ / 'servidor.py'
ICONO = RAIZ / 'frontend' / 'shared' / 'static' / 'shared' / 'sigeco.ico'
ESPERA_SEGUNDOS = 90          # hasta que los servidores respondan
ESPERA_MYSQL_SEGUNDOS = 180   # al prender la PC, MySQL puede tardar en arrancar
REVISAR_CADA = 10             # el ícono mira el estado cada tantos segundos

# Un ícono por instalación (dos carpetas distintas no se pisan)
_ID = hashlib.sha1(str(RAIZ).lower().encode('utf-8')).hexdigest()[:10]
NOMBRE_MUTEX = f'SiGeCo-bandeja-{_ID}'


def _leer_env(archivo):
    """Variables de un .env (solo para leer direcciones; Django lee el suyo)."""
    valores = {}
    if archivo.exists():
        for linea in archivo.read_text(encoding='utf-8', errors='replace').splitlines():
            linea = linea.strip()
            if linea and not linea.startswith('#') and '=' in linea:
                clave, _, valor = linea.partition('=')
                valores[clave.strip()] = valor.strip().strip('"').strip("'")
    return valores


ENV_BACKEND = _leer_env(RAIZ / 'backend' / '.env')


def _direccion(variable, defecto):
    partes = urlsplit(ENV_BACKEND.get(variable) or defecto)
    return partes.hostname or '127.0.0.1', partes.port or 80


SITIOS = {
    'backend': {
        'carpeta': RAIZ / 'backend',
        'settings': 'backend.settings',
        'direccion': _direccion('BACKEND_URL', 'http://127.0.0.1:8000'),
    },
    'frontend': {
        'carpeta': RAIZ / 'frontend',
        'settings': 'frontend.settings',
        'direccion': _direccion('FRONTEND_URL', 'http://127.0.0.1:8001'),
    },
}


def _url(nombre):
    host, puerto = SITIOS[nombre]['direccion']
    return f'http://{host}:{puerto}/'


def _python(sin_ventana=False):
    """python.exe (o pythonw.exe, que no abre consola) del mismo entorno."""
    actual = Path(sys.executable)
    otro = actual.with_name('pythonw.exe' if sin_ventana else 'python.exe')
    return str(otro if otro.exists() else actual)


def _puerto_ocupado(host, puerto):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex((host, puerto)) == 0


def _responde(nombre):
    """True si el sitio contesta algo por HTTP (un 302 o un 404 también cuentan)."""
    try:
        urllib.request.urlopen(_url(nombre), timeout=3)
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def _todo_responde():
    return all(_responde(n) for n in SITIOS)


def _ultimas_lineas(archivo, n=15):
    try:
        return '\n'.join(archivo.read_text(encoding='utf-8', errors='replace').splitlines()[-n:])
    except OSError:
        return '(sin registro)'


def _avisar(texto, error=True):
    """Cartel de Windows (para cuando no hay consola a la vista)."""
    ctypes.windll.user32.MessageBoxW(None, texto, 'SiGeCo', 0x10 if error else 0x40)


def _mysql_anda():
    """Mira el puerto de MySQL del .env del backend (por defecto 127.0.0.1:3306)."""
    host = ENV_BACKEND.get('DB_HOST') or '127.0.0.1'
    puerto = ENV_BACKEND.get('DB_PORT') or '3306'
    return _puerto_ocupado(host, int(puerto) if puerto.isdigit() else 3306)


def _falta_configuracion():
    if not (RAIZ / 'backend' / '.env').exists() or not (RAIZ / 'frontend' / 'frontend' / '.env').exists():
        return ('Falta la configuración (backend\\.env o frontend\\frontend\\.env).\n'
                'Ver el manual de instalación, paso "Completar la configuración".')
    return None


# ---------------------------------------------------------------------------
# Procesos
# ---------------------------------------------------------------------------

def _pids_en_puerto(puerto):
    """Procesos que escuchan en ese puerto (netstat de Windows)."""
    salida = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True,
                            errors='replace', creationflags=subprocess.CREATE_NO_WINDOW).stdout
    pids = set()
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) >= 5 and partes[3].upper() in ('LISTENING', 'ESCUCHANDO') \
                and partes[1].endswith(f':{puerto}'):
            pids.add(int(partes[4]))
    return pids


def _es_python(pid):
    salida = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'],
                            capture_output=True, text=True, errors='replace',
                            creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return 'python' in salida.lower()


def _matar(pid):
    subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


ARCHIVO_ESTADO = RAIZ / 'backend' / 'logs' / 'bandeja-estado.log'


def _leer_estado_bandeja():
    """Lo que el ícono dejó escrito ("andando", "error: ...", etc.)."""
    try:
        return ARCHIVO_ESTADO.read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def _bandeja_andando():
    """El ícono tiene tomado un mutex con nombre mientras está abierto."""
    h = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, NOMBRE_MUTEX)   # SYNCHRONIZE
    if h:
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    return False


def _pids_bandeja():
    """Procesos del ícono de ESTA instalación (por su línea de comandos)."""
    patron = f'*{SCRIPT}*bandeja*'.replace("'", "''")
    script = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
              f"Where-Object {{ $_.CommandLine -like '{patron}' }} | "
              "ForEach-Object { $_.ProcessId }")
    salida = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, text=True, errors='replace',
                            creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return [int(x) for x in salida.split() if x.isdigit() and int(x) != os.getpid()]


def _lanzar_bandeja():
    subprocess.Popen([_python(sin_ventana=True), str(SCRIPT), 'bandeja'], cwd=str(RAIZ),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def _levantar_servidores():
    """Levanta los sitios que no estén andando y espera a que respondan.
    Devuelve None si quedó todo andando, o el texto del problema."""
    lanzados = []
    for nombre, sitio in SITIOS.items():
        if _puerto_ocupado(*sitio['direccion']):
            if _responde(nombre):
                continue
            return f'El puerto {sitio["direccion"][1]} está ocupado por otro programa.'
        logs = sitio['carpeta'] / 'logs'
        logs.mkdir(exist_ok=True)
        with open(logs / 'consola.log', 'a', encoding='utf-8') as consola:
            consola.write(f'\n===== {time.strftime("%Y-%m-%d %H:%M:%S")} iniciando {nombre}\n')
            consola.flush()
            subprocess.Popen(
                [_python(), str(SCRIPT), 'servir', nombre],
                cwd=str(sitio['carpeta']), stdin=subprocess.DEVNULL, stdout=consola,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        lanzados.append(nombre)
        print(f'{nombre}: arrancando...')

    limite = time.time() + ESPERA_SEGUNDOS
    pendientes = list(lanzados)
    while pendientes and time.time() < limite:
        time.sleep(1)
        pendientes = [n for n in pendientes if not _responde(n)]
    if pendientes:
        partes = []
        for nombre in pendientes:
            registro = SITIOS[nombre]['carpeta'] / 'logs' / 'consola.log'
            partes.append(f'{nombre} no respondió en {ESPERA_SEGUNDOS} segundos (ver {registro}).')
            print(_ultimas_lineas(registro))
        return '\n'.join(partes)
    return None


def _detener_servidores():
    resultado = {}
    for nombre, sitio in SITIOS.items():
        pids = [p for p in _pids_en_puerto(sitio['direccion'][1]) if _es_python(p)]
        for pid in pids:
            _matar(pid)
        resultado[nombre] = bool(pids)
    return resultado


# ---------------------------------------------------------------------------
# Accesos directos (Escritorio e inicio automático)
# ---------------------------------------------------------------------------

def _carpeta_especial(csidl):
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return Path(buf.value)


def _ruta_escritorio():
    return _carpeta_especial(0x10) / 'SiGeCo.lnk'        # CSIDL_DESKTOPDIRECTORY


def _ruta_inicio_automatico():
    return _carpeta_especial(0x07) / 'SiGeCo.lnk'        # CSIDL_STARTUP


def _crear_acceso(ruta, orden, descripcion):
    """Acceso a "pythonw servidor.py <orden>" (sin ventana), con el ícono de SiGeCo.
    Las rutas van por variables de entorno para no pelear con comillas y acentos."""
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SIGECO_LNK);"
        "$s.TargetPath = $env:SIGECO_DESTINO;"
        "$s.Arguments = $env:SIGECO_ARGUMENTOS;"
        "$s.WorkingDirectory = $env:SIGECO_CARPETA;"
        "$s.IconLocation = $env:SIGECO_ICONO + ',0';"
        "$s.Description = $env:SIGECO_DESCRIPCION;"
        "$s.Save()"
    )
    entorno = dict(os.environ, SIGECO_LNK=str(ruta), SIGECO_DESTINO=_python(sin_ventana=True),
                   SIGECO_ARGUMENTOS=f'"{SCRIPT}" {orden}', SIGECO_CARPETA=str(RAIZ),
                   SIGECO_ICONO=str(ICONO), SIGECO_DESCRIPCION=descripcion)
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                       capture_output=True, text=True, errors='replace', env=entorno,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return None if r.returncode == 0 else (r.stderr.strip() or 'error desconocido')


def _inicio_automatico_activo():
    return _ruta_inicio_automatico().exists()


def _poner_inicio_automatico(activar):
    ruta = _ruta_inicio_automatico()
    if not activar:
        if ruta.exists():
            ruta.unlink()
        return None
    return _crear_acceso(ruta, 'bandeja', 'Levanta SiGeCo al prender la PC')


# ---------------------------------------------------------------------------
# Un sitio (proceso hijo)
# ---------------------------------------------------------------------------

def servir(nombre):
    sitio = SITIOS[nombre]
    os.chdir(sitio['carpeta'])
    sys.path.insert(0, str(sitio['carpeta']))
    os.environ['DJANGO_SETTINGS_MODULE'] = sitio['settings']
    if nombre == 'backend':
        # Hilos de fondo (cuotas diarias, copia de seguridad, robot de Mensajería):
        # solo en el backend y una sola vez (backend/procesos.py).
        os.environ['SIGECO_HILOS'] = '1'

    from django.core.wsgi import get_wsgi_application
    from waitress import serve

    host, puerto = sitio['direccion']
    aplicacion = get_wsgi_application()
    serve(aplicacion, host=host, port=puerto, threads=8, ident='SiGeCo')


# ---------------------------------------------------------------------------
# El ícono junto al reloj
# ---------------------------------------------------------------------------

def bandeja():
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, NOMBRE_MUTEX)
    if ctypes.windll.kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS: ya hay uno
        return 0

    logs = RAIZ / 'backend' / 'logs'
    logs.mkdir(exist_ok=True)
    logging.basicConfig(filename=str(logs / 'bandeja.log'), level=logging.INFO, encoding='utf-8',
                        format='%(asctime)s %(levelname)s %(message)s')
    log = logging.getLogger('bandeja')

    import pystray
    from PIL import Image

    from PIL import ImageDraw

    def con_punto(color):
        """El logo con un punto de color abajo a la derecha (borde blanco)."""
        img = Image.open(ICONO).convert('RGBA').resize((256, 256))
        lado, diam, borde = 256, 128, 15
        d = ImageDraw.Draw(img)
        d.ellipse([lado - diam, lado - diam, lado - 1, lado - 1], fill='#FFFFFF')
        d.ellipse([lado - diam + borde, lado - diam + borde, lado - 1 - borde, lado - 1 - borde],
                  fill=color)
        return img

    # Verde: andando. Amarillo: arrancando, reiniciando o esperando a MySQL.
    # Rojo: hay un problema (servidores caídos, MySQL o error al iniciar).
    # Apagado del todo ("Detener SiGeCo") el ícono no está.
    imagenes = {
        'andando': con_punto('#16A34A'),
        'iniciando': con_punto('#F59E0B'),
        'problema': con_punto('#DC2626'),
    }
    estado = {'texto': 'Iniciando...', 'andando': False, 'ocupado': True}
    fin = threading.Event()

    def poner(texto, andando, problema=None):
        estado['texto'], estado['andando'] = texto, andando
        try:
            ARCHIVO_ESTADO.write_text(f'error: {problema}' if problema else texto, encoding='utf-8')
        except OSError:
            pass
        if andando:
            clave = 'andando'
        elif problema or texto == 'detenido':
            clave = 'problema'
        else:
            clave = 'iniciando'
        icono.icon = imagenes[clave]
        icono.title = f'SiGeCo: {texto}'[:127]
        icono.update_menu()

    def arrancar():
        """Espera a MySQL (al prender la PC tarda) y levanta los servidores."""
        estado['ocupado'] = True
        try:
            if not _mysql_anda():
                poner('esperando a MySQL...', False)
                limite = time.time() + ESPERA_MYSQL_SEGUNDOS
                while not _mysql_anda() and time.time() < limite and not fin.is_set():
                    time.sleep(3)
                if not _mysql_anda():
                    poner('MySQL no responde', False,
                          'MySQL no responde. Encender el servicio MySQL80 desde "Servicios".')
                    icono.notify('MySQL no responde: encender el servicio MySQL80 y elegir '
                                 '"Reiniciar servidores" en este ícono.', 'SiGeCo')
                    log.error('MySQL no responde')
                    return
            poner('iniciando...', False)
            problema = _levantar_servidores()
            if problema:
                poner('no se pudo iniciar', False, problema)
                icono.notify(problema[:250], 'SiGeCo no se pudo iniciar')
                log.error(problema)
            else:
                poner('andando', True)
                log.info('servidores andando')
        except Exception as e:
            log.exception('error al iniciar')
            poner('error al iniciar', False, f'Error al iniciar: {e}')
        finally:
            estado['ocupado'] = False

    def vigilar():
        arrancar()
        while not fin.wait(REVISAR_CADA):
            if estado['ocupado']:
                continue
            anda = _todo_responde()
            if anda != estado['andando']:
                if anda:
                    poner('andando', True)
                else:
                    poner('detenido', False)
                    icono.notify('Los servidores de SiGeCo se detuvieron. Para levantarlos: '
                                 '"Reiniciar servidores" en este ícono.', 'SiGeCo')
                    log.warning('los servidores dejaron de responder')

    def abrir(_icono=None, _item=None):
        webbrowser.open(_url('frontend'))

    def reiniciar(_icono=None, _item=None):
        def tarea():
            estado['ocupado'] = True
            poner('reiniciando...', False)
            _detener_servidores()
            time.sleep(1)
            arrancar()
        threading.Thread(target=tarea, daemon=True).start()

    def alternar_inicio(_icono=None, _item=None):
        problema = _poner_inicio_automatico(not _inicio_automatico_activo())
        if problema:
            log.error('inicio automático: %s', problema)
            icono.notify('No se pudo cambiar el inicio automático.', 'SiGeCo')
        icono.update_menu()

    def detener_todo(_icono=None, _item=None):
        fin.set()
        poner('deteniendo...', False)
        _detener_servidores()
        log.info('detenido desde el ícono')
        icono.stop()

    menu = pystray.Menu(
        pystray.MenuItem('Abrir SiGeCo', abrir, default=True),
        pystray.MenuItem(lambda item: f'Estado: {estado["texto"]}', None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem('Iniciar con Windows', alternar_inicio,
                         checked=lambda item: _inicio_automatico_activo()),
        pystray.MenuItem('Reiniciar servidores', reiniciar),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem('Detener SiGeCo', detener_todo),
    )
    icono = pystray.Icon('SiGeCo', imagenes['iniciando'], 'SiGeCo: iniciando...', menu)

    def preparar(i):
        i.visible = True
        threading.Thread(target=vigilar, daemon=True).start()

    log.info('ícono iniciado')
    icono.run(setup=preparar)
    ctypes.windll.kernel32.CloseHandle(mutex)
    return 0


# ---------------------------------------------------------------------------
# Órdenes
# ---------------------------------------------------------------------------

def iniciar(abrir_navegador=True, avisar=False):
    """Se asegura de que el ícono esté andando (él levanta los servidores) y
    abre el navegador cuando responden. Si ya estaba todo andando, solo abre."""
    def fallar(texto):
        print('ERROR: ' + texto)
        if avisar:
            _avisar('No se pudo iniciar SiGeCo.\n\n' + texto)
        return 1

    problema = _falta_configuracion()
    if problema:
        return fallar(problema)

    if not _bandeja_andando():
        if not _mysql_anda():
            return fallar('MySQL no responde. Encender el servicio MySQL (en Windows, MySQL80) '
                          'desde "Servicios" y volver a intentar.')
        print('Iniciando SiGeCo...')
        ARCHIVO_ESTADO.unlink(missing_ok=True)      # que no quede un error de una vez anterior
        _lanzar_bandeja()
        time.sleep(3)
        if not _bandeja_andando():
            # Sin ícono (algo falló al abrirlo): se levantan los servidores igual.
            print('(no se pudo mostrar el ícono; se inician los servidores sin él)')
            problema = _levantar_servidores()
            if problema:
                return fallar(problema)

    registro = RAIZ / 'backend' / 'logs' / 'bandeja.log'
    limite = time.time() + ESPERA_SEGUNDOS + ESPERA_MYSQL_SEGUNDOS
    while not _todo_responde():
        texto = _leer_estado_bandeja()
        if texto.startswith('error:'):
            return fallar(texto[len('error:'):].strip() + f'\n\nMás detalle en {registro}.')
        if texto == 'detenido':
            # El ícono está, pero los servidores se cayeron: se levantan de nuevo
            # (el ícono lo nota solo en la próxima revisión).
            problema = _levantar_servidores()
            if problema:
                return fallar(problema)
            continue
        if time.time() > limite or not _bandeja_andando():
            time.sleep(2)
            if _todo_responde():
                break
            return fallar(f'Los servidores no respondieron. Ver {registro} '
                          'y backend\\logs\\consola.log.')
        time.sleep(1)

    print(f'SiGeCo está andando: {_url("frontend")}')
    if abrir_navegador:
        webbrowser.open(_url('frontend'))
    return 0


def detener():
    andaban = {n: _responde(n) for n in SITIOS}
    # Primero el ícono (si no, avisaría que los servidores se cayeron); los
    # servidores que levantó él se cierran con él, el resto se apaga abajo.
    for pid in _pids_bandeja():
        _matar(pid)
    _detener_servidores()
    ARCHIVO_ESTADO.unlink(missing_ok=True)
    for nombre, andaba in andaban.items():
        print(f'{nombre}: {"detenido" if andaba else "no estaba andando"}')
    return 0


def estado():
    todo = True
    for nombre in SITIOS:
        anda = _responde(nombre)
        todo = todo and anda
        print(f'{nombre}: {"andando en " + _url(nombre) if anda else "apagado"}')
    print(f'ícono: {"andando" if _bandeja_andando() else "no"}')
    print(f'inicio automático: {"sí" if _inicio_automatico_activo() else "no"}')
    print(f'MySQL: {"responde" if _mysql_anda() else "no responde"}')
    return 0 if todo else 1


def acceso_directo():
    ruta = _ruta_escritorio()
    existia = ruta.exists()
    problema = _crear_acceso(ruta, 'abrir', 'Abre SiGeCo (lo levanta si no estaba andando)')
    if problema:
        print('ERROR: no se pudo crear el acceso directo.\n' + problema)
        return 1
    print(f'Acceso directo {"actualizado" if existia else "creado"}: {ruta}')
    print('Doble clic en "SiGeCo" del Escritorio abre el sistema.')
    return 0


def inicio_automatico(valor):
    if valor not in ('si', 'no'):
        print('Usar: servidor.py inicio-automatico si|no')
        return 2
    problema = _poner_inicio_automatico(valor == 'si')
    if problema:
        print('ERROR: ' + problema)
        return 1
    print('SiGeCo ' + ('arranca solo al prender la PC.' if valor == 'si'
                       else 'ya no arranca solo al prender la PC.'))
    return 0


def main(argv):
    orden = argv[1] if len(argv) > 1 else ''
    if orden == 'servir' and len(argv) >= 3 and argv[2] in SITIOS:
        servir(argv[2])
        return 0
    if orden == 'bandeja':
        return bandeja()
    if orden == 'abrir':
        return iniciar(abrir_navegador=True, avisar=True)
    if orden == 'iniciar':
        return iniciar(abrir_navegador='--sin-navegador' not in argv, avisar='--avisar' in argv)
    if orden == 'detener':
        return detener()
    if orden == 'estado':
        return estado()
    if orden == 'acceso-directo':
        return acceso_directo()
    if orden == 'inicio-automatico':
        return inicio_automatico(argv[2] if len(argv) > 2 else '')
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
