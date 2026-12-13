"""Historial de estados de las cursadas (modelo HistorialEstado, Sesión 77).

Quién hizo el cambio: RolMiddleware guarda el usuario del pedido en
`usuario_actual` mientras dura el pedido; el modelo no conoce el request.
Fuera de un pedido (hilo de cuotas, consola, tests) queda sin usuario.
"""
import contextvars

from . import estados

usuario_actual = contextvars.ContextVar("usuario_historial", default=None)


def _autor():
    u = usuario_actual.get()
    if u is None:
        return None, ""
    nombre = f"{getattr(u, 'nombre', '')} {getattr(u, 'apellido', '')}".strip()
    return getattr(u, "id", None), nombre or getattr(u, "username", "")


def _fila(cursada_id, anterior, nuevo, motivo_id):
    from .models import HistorialEstado
    uid, nombre = _autor()
    return HistorialEstado(
        cursada_id=cursada_id, estado_anterior_id=anterior, estado_nuevo_id=nuevo,
        # El motivo solo tiene sentido en una baja
        motivo_id=motivo_id if nuevo == estados.INACTIVO else None,
        usuario_id=uid, usuario_nombre=nombre,
    )


def registrar(cursada_id, anterior, nuevo, motivo_id=None):
    """Un cambio de estado (anterior None = alta). Si no cambia, no registra."""
    if anterior == nuevo:
        return
    _fila(cursada_id, anterior, nuevo, motivo_id).save()


def registrar_masivo(cursada_ids, anterior, nuevo):
    """Para los cambios hechos con .update(), que no pasan por save()."""
    from .models import HistorialEstado
    HistorialEstado.objects.bulk_create([_fila(i, anterior, nuevo, None) for i in cursada_ids])
