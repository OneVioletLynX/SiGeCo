from django.shortcuts import render

def login_view(request):
    return render(request, "login.html")

def olvide_password(request):
    return render(request, "usuarios_front/olvide_password.html")

def restablecer_password(request):
    resp = render(request, "usuarios_front/restablecer_password.html")
    # ADM-12: la dirección trae el enlace de un solo uso: que no viaje a otros
    # sitios ni quede en caché
    resp["Referrer-Policy"] = "no-referrer"
    resp["Cache-Control"] = "no-store"
    return resp

def mi_cuenta(request):
    return render(request, "usuarios_front/mi_cuenta.html")

def admin_index(request):
    return render(request, "usuarios_front/admin_index.html")

def admin_usuarios(request):
    return render(request, "usuarios_front/admin_usuarios.html")

def admin_config(request):
    return render(request, "usuarios_front/admin_config.html")

def admin_auditoria(request):
    return render(request, "usuarios_front/admin_auditoria.html")

def admin_logs(request):
    return render(request, "usuarios_front/admin_logs.html")

def admin_permisos(request):
    return render(request, "usuarios_front/admin_permisos.html")