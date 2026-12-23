# SiGeCo — Sistema de Gestión de Cobros

Sistema web para la gestión administrativa de un instituto terciario: carreras y precios, alumnos, cuotas y cobros, mensajería por correo y WhatsApp, reportes y estadísticas.

Trabajo Final Integrador de la Tecnicatura Universitaria en Programación (UTN, Marcos Juárez).
Autores: Agustín Toledo, Carlos Caceres y Tiago Rocha.

## Cómo está armado

Son dos sitios Django que comparten la misma base MySQL:

| Sitio | Carpeta | Puerto | Qué hace |
|---|---|---|---|
| Backend | `backend/` | 8000 | API REST con la lógica, la base y las tareas de fondo |
| Frontend | `frontend/` | 8001 | Las pantallas que usa el personal del instituto |

Tecnologías: Python 3.13, Django 5.2, Django REST Framework, MySQL 8, JavaScript sin framework, Tailwind CSS, ECharts.

## Requisitos

- Python 3.13
- MySQL 8
- Git

## Instalación

Los comandos son para Windows (PowerShell), desde la carpeta del repositorio.

1. **Entorno de Python** (uno solo para los dos sitios):

   ```powershell
   python -m venv venv
   venv\Scripts\python -m pip install -r backend\requirements.txt
   ```

2. **Base de datos.** Como administrador de MySQL:

   ```sql
   CREATE DATABASE sigecodb CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
   CREATE USER 'backend_user'@'127.0.0.1' IDENTIFIED BY 'una-contraseña-segura';
   GRANT ALL PRIVILEGES ON sigecodb.* TO 'backend_user'@'127.0.0.1';
   ```

3. **Configuración.** Copiar los ejemplos y completarlos (cada archivo explica sus valores). La `SECRET_KEY` tiene que ser **la misma en los dos archivos**: el frontend valida con ella la sesión que firma el backend.

   ```powershell
   copy backend\.env.example backend\.env
   copy frontend\frontend\.env.example frontend\frontend\.env
   ```

4. **Tablas y datos iniciales.** Crea todas las tablas y carga los catálogos (estados, conceptos de precio, meses, métodos de pago y la geografía de la Argentina):

   ```powershell
   cd backend
   ..\venv\Scripts\python manage.py migrate
   ```

5. **Primer usuario Administrador.** Pide los datos y la contraseña:

   ```powershell
   ..\venv\Scripts\python manage.py crear_admin
   ```

6. **Acceso directo e inicio automático** (una sola vez): doble clic en **`crear-acceso-directo.bat`** (en la carpeta raíz). Crea "SiGeCo" en el Escritorio, con el ícono del sistema, y pregunta si SiGeCo tiene que **arrancar solo al prender la PC** (recomendado en la PC del instituto: así las tareas diarias, la copia de seguridad y los mensajes programados corren aunque nadie lo abra). Si se mueve la carpeta del sistema, correrlo de nuevo.

7. **Uso diario**: doble clic en **"SiGeCo"** del Escritorio. Si el sistema estaba apagado lo levanta; si ya estaba andando, solo abre el navegador (abrirlo muchas veces no levanta servidores de más). Cerrar el navegador **no** apaga el sistema.

   Mientras anda, hay un **ícono de SiGeCo junto al reloj de Windows** (con un punto **verde** si anda, **amarillo** mientras arranca y **rojo** si hay un problema; si se detuvo del todo, el ícono no está). Su menú: **Abrir SiGeCo** (también con doble clic en el ícono), el estado, **Iniciar con Windows** (marcar o desmarcar), **Reiniciar servidores** y **Detener SiGeCo**. Si los servidores se caen, el ícono avisa con una notificación.

   Sin el acceso: `iniciar-sigeco.bat` y `detener-sigeco.bat`, o desde una consola `venv\Scripts\python servidor.py iniciar | detener | estado | inicio-automatico si|no`. Registros en `backend\logs\` (`consola.log`, `bandeja.log`) y `frontend\logs\`.

   Para desarrollar (con `DEBUG=True`), cada sitio con el servidor de Django en su ventana:

   ```powershell
   cd backend;  ..\venv\Scripts\python manage.py runserver 127.0.0.1:8000 --noreload
   cd frontend; ..\venv\Scripts\python manage.py runserver 127.0.0.1:8001 --noreload
   ```

   El sistema queda en http://127.0.0.1:8001/. Al entrar como Administrador, lo primero es completar **Administración → Configuración** (nombre, logo y datos del instituto), crear las carreras con sus precios y los usuarios de Secretaría y Coordinación.

El paso a paso completo, con capturas y la solución de problemas comunes, está en el manual de instalación.

## Datos de demostración

Para mostrar el sistema sin usar datos reales, en una **base aparte recién instalada** (desde `backend/`):

```powershell
..\venv\Scripts\python manage.py cargar_demo
```

Carga 4 carreras, 60 alumnos inventados y sus cobros, con fechas calculadas desde el día en que se corre. Si la base ya tiene carreras, alumnos o cobros, no hace nada. Crea también los usuarios `secretaria` y `coordinacion` y muestra su contraseña.

- `--integrante "Nombre Apellido <correo>"` agrega un alumno con un correo real, para mostrar un envío (se puede repetir). Los demás correos no existen. Conviene cargar además `MENSAJERIA_SOLO_A` en `backend/.env` con esos mismos correos.
- `--rehacer` borra los datos de demostración y los carga de nuevo con la fecha de hoy (por ejemplo, el día de la presentación, para que la caja del día tenga cobros).

## Pruebas

Desde `backend/`:

```powershell
..\venv\Scripts\python manage.py test --settings=backend.settings_test
```

Usan una base SQLite en memoria y correo en memoria: no tocan MySQL ni envían nada.

## Roles

| Rol | Puede |
|---|---|
| Administrador | Todo, incluida la administración (usuarios, configuración, auditoría) |
| Secretaría | Todo menos la administración |
| Coordinación | Todo menos cobros y administración |
