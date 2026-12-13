import os
import threading
import time
import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class CtacteConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    verbose_name = 'Cuentas Corrientes'

    if os.path.basename(os.getcwd()) == 'frontend':
        name = 'backend.ctacte'
    else:
        name = 'ctacte'

    def ready(self):
        # Tarea diaria de cuotas: solo en el proceso real del backend
        # (no en el frontend, que también carga esta app para leer modelos, ni
        # en el proceso vigilante de runserver). Mismo patrón que mensajes.apps.
        if self.name != 'ctacte':
            return      # el frontend también carga esta app (backend.ctacte): nunca hilos ahí
        from backend.procesos import debe_iniciar_hilos
        if debe_iniciar_hilos():
            self._iniciar_tarea_diaria()

    def _iniciar_tarea_diaria(self):
        """
        Sin Celery/Redis: un hilo que una vez por día (al arrancar y después
        cada vez que cambia la fecha, revisando cada hora) genera las cuotas
        del mes en curso y marca como "Vencida" las impagas pasado su vencimiento.
        Ambas operaciones son idempotentes.
        """
        def worker():
            from datetime import date
            from .services import tarea_diaria

            ultimo_dia = None
            while True:
                hoy = date.today()
                if hoy != ultimo_dia:
                    try:
                        r = tarea_diaria(hoy)
                        logger.info("Tarea diaria de cuotas: %s generadas, %s vencidas.", r["generadas"], r["vencidas"])
                        ultimo_dia = hoy
                    except Exception:
                        logger.exception("Error en la tarea diaria de cuotas")
                    # Backup automático del día (ADM-06): usa este mismo hilo
                    # para no sumar otro. Nunca lanza; deja su estado registrado.
                    from usuarios.backup import backup_automatico
                    backup_automatico(hoy)
                    # ADM-29: logs de módulo de más de 2 años (la auditoría no se borra)
                    try:
                        from auditoria.models import limpiar_logs_viejos
                        borrados = limpiar_logs_viejos(hoy)
                        if borrados:
                            logger.info("Logs de módulo de más de 2 años borrados: %s", borrados)
                    except Exception:
                        logger.exception("Error al limpiar los logs de módulo viejos")
                time.sleep(3600)

        threading.Thread(target=worker, daemon=True, name="cuotas-diarias").start()
