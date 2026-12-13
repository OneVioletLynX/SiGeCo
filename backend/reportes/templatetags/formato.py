from django import template

from ctacte.services import importe_texto

register = template.Library()


@register.filter
def importe(valor):
    """$ 80.000,00 en los PDF de Reportes (REP-05); intcomma daba 80,000,50."""
    return importe_texto(valor or 0)
