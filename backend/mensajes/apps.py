import os
import threading
import time
import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)

class MensajesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'mensajes'

    def ready(self):
        """
        Este método se ejecuta cuando Django arranca.
        Iniciamos aquí el hilo en segundo plano para los correos programados.
        """
        
        # EVITAR DUPLICADOS:
        # runserver inicia dos procesos (uno para vigilar cambios y otro para el servidor).
        # Solo queremos correr el hilo en el proceso principal del servidor ('RUN_MAIN' == 'true').
        from backend.procesos import debe_iniciar_hilos
        if debe_iniciar_hilos():
            self.start_background_worker()

    def start_background_worker(self):
        # Definimos la tarea repetitiva
        def worker():
            # Importamos aquí dentro para evitar errores de "Apps no cargadas"
            from .mensajes_programados import procesar_envios_pendientes, procesar_whatsapp_pendientes

            logger.info("Robot de mensajería iniciado en segundo plano.")

            try:
                from .mensajes_programados import recuperar_envios_interrumpidos
                recuperar_envios_interrumpidos()
            except Exception as e:
                logger.error(f"No se pudieron recuperar los envíos interrumpidos: {e}")

            vueltas = 0
            while True:
                try:
                    # Ejecutar la lógica de envío
                    procesar_envios_pendientes()
                    # WhatsApp solo sale solo si hay envío automático configurado
                    procesar_whatsapp_pendientes()
                except Exception as e:
                    logger.error(f"Error en el robot de mensajería: {e}")

                # Una vez por hora: adjuntos subidos que nunca se usaron (MSJ-17)
                if vueltas % 60 == 0:
                    try:
                        from .mensajes_programados import limpiar_adjuntos_huerfanos
                        limpiar_adjuntos_huerfanos()
                    except Exception as e:
                        logger.error(f"No se pudieron limpiar los adjuntos sin usar: {e}")
                vueltas += 1
                
                # Esperar 60 segundos antes de la próxima revisión
                time.sleep(60)

        # Crear y arrancar el hilo en modo 'daemon' (muere si cierras el servidor)
        hilo = threading.Thread(target=worker, daemon=True)
        hilo.start()