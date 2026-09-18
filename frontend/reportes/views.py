from django.shortcuts import render

def reportes_index(request):
    return render(request, 'reportes/reportes_index.html')

def reportes_alumnos(request):
    return render(request, 'reportes/reportes_alumnos.html')

def reportes_bonos(request):
    return render(request, 'reportes/reportes_bonos.html')

def dashboard_estadisticas(request):
    return render(request, 'reportes/dashboard_estadisticas.html')

def reportes_demografico(request):
    return render(request, 'reportes/reportes_demografico.html')

def reportes_recaudacion(request):
    return render(request, 'reportes/reportes_recaudacion.html')