"""
Regla única para las contraseñas nuevas: la usan el alta y la edición de
usuarios y el restablecimiento por correo. No se aplica a las contraseñas ya
guardadas (el login solo compara el hash).
"""

LARGO_MINIMO = 8


def error_contrasena(password):
    """Devuelve el mensaje de error si la contraseña no cumple la regla, o None."""
    if len(password or "") < LARGO_MINIMO:
        return f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres."
    return None
