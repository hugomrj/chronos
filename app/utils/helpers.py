import re
from datetime import date, time

# Registros por página en los listados paginados.
POR_PAGINA = 10

TIPOS_AULA = ('regular', 'laboratorio', 'informatica', 'gimnasio', 'otro')

TIPOS_AULA_LABEL = {
    'regular': 'Aula regular',
    'laboratorio': 'Laboratorio',
    'informatica': 'Sala de informática',
    'gimnasio': 'Gimnasio',
    'otro': 'Otro',
}

TIPOS_PLAN = ('comun', 'especifico', 'optativo')

TIPOS_PLAN_LABEL = {
    'comun': 'Plan común',
    'especifico': 'Plan específico',
    'optativo': 'Plan optativo',
}

DIAS_SEMANA = {
    1: 'Lunes',
    2: 'Martes',
    3: 'Miércoles',
    4: 'Jueves',
    5: 'Viernes',
    6: 'Sábado',
    7: 'Domingo',
}


def parse_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def parse_time(value):
    """Acepta 'HH:MM' (input time) y devuelve datetime.time."""
    if not value:
        return None
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def hhmm(value):
    return value.strftime('%H:%M') if value else ''


def rango_horario(desde, hasta):
    return f'{hhmm(desde)} – {hhmm(hasta)}'


def is_safe_url(target):
    """Solo permite redirecciones internas (evita open redirect)."""
    from urllib.parse import urljoin, urlparse
    from flask import request

    if not target:
        return False
    ref = urlparse(request.host_url)
    test = urlparse(urljoin(request.host_url, target))
    return test.scheme in ('http', 'https') and ref.netloc == test.netloc


def clave_horario(bloque):
    return f'{bloque.hora_inicio.strftime("%H:%M")}-{bloque.hora_fin.strftime("%H:%M")}'


def etiqueta_bloque(bloque):
    """Texto visible para un bloque no clase, sin agregar columnas a la base."""
    if bloque.tipo == 'clase':
        return ''

    from flask import current_app
    etiquetas = current_app.config.get('ETIQUETAS_BLOQUES') or {}
    personalizada = etiquetas.get(clave_horario(bloque))
    if personalizada:
        return personalizada

    inicio = bloque.hora_inicio.hour * 60 + bloque.hora_inicio.minute
    fin = bloque.hora_fin.hour * 60 + bloque.hora_fin.minute
    if (fin - inicio) >= 40 and 12 * 60 <= inicio < 15 * 60:
        return 'Almuerzo'
    return 'Receso'


def etiqueta_seccion(seccion):
    """Etiqueta corta para reportes: '1° BATIN A' o '1°'."""
    especialidad = f' {seccion.especialidad.nombre}' if seccion.especialidad else ''
    nombre = f' {seccion.nombre}' if seccion.nombre else ''
    return f'{seccion.grado.nombre}{especialidad}{nombre}'.strip()
