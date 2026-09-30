"""Decide si este proceso tiene que arrancar los hilos en segundo plano
(robot de Mensajería, tarea diaria de cuotas).

Antes solo se miraba RUN_MAIN == 'true', variable que pone el recargador
automático de runserver en su proceso hijo. Con `runserver --noreload` (o en
un servidor de producción) esa variable no existe y los hilos nunca arrancaban:
no se mandaban los correos programados ni se generaban/vencían cuotas.
Detectado 2026-09-30 (sigeco.md, Sesión 20).
"""
import os
import sys


def debe_iniciar_hilos():
    # Forzado explícito (ej. servidor de producción): SIGECO_HILOS=1
    if os.environ.get('SIGECO_HILOS') == '1':
        return True
    if 'runserver' not in sys.argv:
        return False            # shell, migrate, check, tests: nunca
    if '--noreload' in sys.argv:
        return True             # un solo proceso: es este
    return os.environ.get('RUN_MAIN') == 'true'   # con recargador: solo el hijo
