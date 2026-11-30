"""Generación de archivos Excel y PDF para los reportes."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

AZUL = '0F766E'
GRIS = 'E5E7EB'
FUENTE = 'Calibri'
BORDE = Border(*[Side(style='thin', color='D1D5DB')] * 4)


def _titulo(hoja, texto, columnas):
    hoja.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columnas)
    celda = hoja.cell(row=1, column=1, value=texto)
    celda.font = Font(name=FUENTE, bold=True, size=14, color='FFFFFF')
    celda.fill = PatternFill('solid', fgColor=AZUL)
    celda.alignment = Alignment(horizontal='center', vertical='center')
    hoja.row_dimensions[1].height = 24


def _encabezado(hoja, fila, valores):
    for col, valor in enumerate(valores, start=1):
        celda = hoja.cell(row=fila, column=col, value=valor)
        celda.font = Font(name=FUENTE, bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor=AZUL)
        celda.alignment = Alignment(horizontal='center', vertical='center',
                                    wrap_text=True)
        celda.border = BORDE


def _anchos(hoja, anchos):
    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho


def _cuerpo(hoja, fila, valores, negrita=False, fondo=None):
    for col, valor in enumerate(valores, start=1):
        celda = hoja.cell(row=fila, column=col, value=valor)
        celda.font = Font(name=FUENTE, bold=negrita)
        celda.border = BORDE
        celda.alignment = Alignment(vertical='center', wrap_text=True)
        if fondo:
            celda.fill = PatternFill('solid', fgColor=fondo)


def excel_cobertura(datos):
    wb = Workbook()
    resumen = datos['resumen']

    hoja = wb.active
    hoja.title = 'Resumen'
    _titulo(hoja, f"Cobertura · {datos['anio'].nombre}", 2)
    filas = [
        ('Horas planificadas', resumen['plan']),
        ('Horas asignadas', resumen['asignadas']),
        ('Horas sin cubrir', resumen['faltan']),
        ('Cobertura', f"{resumen['cobertura']} %"),
        ('Secciones', resumen['secciones']),
        ('Materias con horas sin cubrir', resumen['sin_cubrir']),
    ]
    for i, (etiqueta, valor) in enumerate(filas, start=3):
        _cuerpo(hoja, i, [etiqueta, valor], negrita=(i == 3))
    _anchos(hoja, [36, 22])

    hoja = wb.create_sheet('Por sección')
    _titulo(hoja, 'Horas por sección', 7)
    _encabezado(hoja, 3, ['Sección', 'Nivel', 'Plan', 'Planificadas',
                          'Asignadas', 'Sin cubrir', 'Cobertura'])
    for i, fila in enumerate(datos['secciones'], start=4):
        s = fila['seccion']
        _cuerpo(hoja, i, [f'{s.grado.nombre} · {s.nombre}',
                          s.grado.nivel.nombre, s.plan.nombre,
                          fila['plan'], fila['asignadas'], fila['faltan'],
                          f"{fila['cobertura']} %"])
    _anchos(hoja, [26, 22, 30, 12, 12, 12, 12])
    hoja.freeze_panes = 'A4'

    hoja = wb.create_sheet('Por nivel')
    _titulo(hoja, 'Carga por nivel', 6)
    _encabezado(hoja, 3, ['Nivel', 'Secciones', 'Planificadas',
                          'Asignadas', 'Sin cubrir', 'Cobertura'])
    for i, fila in enumerate(datos['niveles'], start=4):
        _cuerpo(hoja, i, [fila['nivel'].nombre, fila['secciones'],
                          fila['plan'], fila['asignadas'], fila['faltan'],
                          f"{fila['cobertura']} %"])
    _anchos(hoja, [26, 12, 14, 14, 12, 12])
    hoja.freeze_panes = 'A4'

    hoja = wb.create_sheet('Por área')
    _titulo(hoja, 'Carga por área', 5)
    _encabezado(hoja, 3, ['Área', 'Planificadas', 'Asignadas',
                          'Sin cubrir', 'Cobertura'])
    for i, fila in enumerate(datos['areas'], start=4):
        _cuerpo(hoja, i, [fila['nombre'], fila['plan'], fila['asignadas'],
                          fila['faltan'], f"{fila['cobertura']} %"])
    _anchos(hoja, [34, 14, 14, 12, 12])
    hoja.freeze_panes = 'A4'

    hoja = wb.create_sheet('Horas sin cubrir')
    _titulo(hoja, 'Horas sin cubrir', 6)
    _encabezado(hoja, 3, ['Sección', 'Materia', 'Área',
                          'Planificadas', 'Asignadas', 'Faltan'])
    for i, fila in enumerate(datos['sin_cubrir'], start=4):
        s = fila['seccion']
        _cuerpo(hoja, i, [f'{s.grado.nombre} · {s.nombre}',
                          fila['materia'].nombre,
                          fila['area'].nombre if fila['area'] else 'Sin área',
                          fila['plan'], fila['asignadas'], fila['faltan']])
    _anchos(hoja, [26, 30, 28, 12, 12, 10])
    hoja.freeze_panes = 'A4'

    hoja = wb.create_sheet('Docentes')
    _titulo(hoja, 'Carga docente asignada', 5)
    _encabezado(hoja, 3, ['Docente', 'Asignadas', 'Máximo',
                          'Cobertura', 'Estado'])
    for i, fila in enumerate(datos['docentes'], start=4):
        p = fila['profesor']
        _cuerpo(hoja, i, [p.nombre, fila['asignadas'],
                          fila['maximo'] if fila['maximo'] is not None else '—',
                          f"{fila['cobertura']} %" if fila['cobertura'] is not None else '—',
                          'Activo' if p.activo else 'Inactivo'])
    _anchos(hoja, [30, 12, 12, 12, 12])
    hoja.freeze_panes = 'A4'

    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida


def _hoja_horario(wb, titulo, datos, nombre_hoja):
    hoja = wb.create_sheet(nombre_hoja)
    dias = datos['dias']
    _titulo(hoja, titulo, 1 + len(dias))
    _encabezado(hoja, 3, ['Hora'] + [
        {1: 'Lunes', 2: 'Martes', 3: 'Miércoles', 4: 'Jueves',
         5: 'Viernes', 6: 'Sábado', 7: 'Domingo'}.get(d, str(d))
        for d in dias])

    fila = 4
    for item in datos['filas']:
        inicio = item['inicio']
        fin = item['fin']
        tipo = item.get('tipo', 'clase')
        if tipo == 'receso':
            _cuerpo(hoja, fila, [
                f"{inicio.strftime('%H:%M')}–{fin.strftime('%H:%M')}",
                'Receso'])
            for col in range(2, len(dias) + 2):
                hoja.cell(row=fila, column=col).fill = PatternFill(
                    'solid', fgColor=GRIS)
            fila += 1
            continue
        valores = [f"{inicio.strftime('%H:%M')}–{fin.strftime('%H:%M')}"]
        for d in dias:
            celda = item['por_dia'].get(d)
            if celda:
                texto = celda.seccion_materia.materia.nombre
                if celda.profesor:
                    texto += f"\n{celda.profesor.nombre}"
                if celda.aula:
                    texto += f"\n{celda.aula.nombre}"
                valores.append(texto)
            else:
                valores.append('')
        _cuerpo(hoja, fila, valores)
        fila += 1

    _anchos(hoja, [16] + [26] * len(dias))
    return hoja


def excel_horario_seccion(datos):
    wb = Workbook()
    wb.remove(wb.active)
    s = datos['seccion']
    _hoja_horario(wb, f"{s.grado.nombre} · {s.nombre} · {datos['version'].nombre}",
                  datos, 'Horario')
    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida


def excel_horario_docente(datos):
    wb = Workbook()
    wb.remove(wb.active)
    if not datos['grupos']:
        hoja = wb.create_sheet('Sin horario')
        _titulo(hoja, f"Sin clases asignadas · {datos['profesor'].nombre}", 1)
        _anchos(hoja, [50])
    for i, grupo in enumerate(datos['grupos'], start=1):
        _hoja_horario(
            wb,
            f"{datos['profesor'].nombre} · {grupo['nivel'].nombre} · {grupo['turno'].nombre}",
            {'dias': grupo['dias'], 'filas': grupo['filas']},
            f'Horario {i}')
    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida


def pdf_desde_html(html):
    from weasyprint import HTML
    salida = BytesIO()
    HTML(string=html).write_pdf(salida)
    salida.seek(0)
    return salida
