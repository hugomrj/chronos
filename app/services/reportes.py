"""Datos para los reportes de cobertura y exportaciones."""
from collections import defaultdict

from app.models import (
    HorarioCelda, HorarioVersion, Profesor, Seccion, SeccionMateria,
)


def versiones_vigentes(colegio, anio):
    """Una versión por turno: la publicada o, si no, la última creada."""
    if not anio:
        return {}
    vigentes = {}
    for version in HorarioVersion.query.filter_by(
            anio_lectivo_id=anio.id).order_by(
                HorarioVersion.creado_en.desc()).all():
        actual = vigentes.get(version.turno_id)
        if actual is None:
            vigentes[version.turno_id] = version
        elif version.estado == 'publicado' and actual.estado != 'publicado':
            vigentes[version.turno_id] = version
    return vigentes


def datos_cobertura(colegio, anio):
    """Horas planificadas, asignadas y faltantes por sección, nivel y área."""
    if not anio:
        return {
            'anio': None, 'secciones': [], 'niveles': [], 'areas': [],
            'docentes': [], 'sin_cubrir': [], 'resumen': {},
        }

    secciones = Seccion.query.filter_by(
        anio_lectivo_id=anio.id
    ).order_by(Seccion.grado_id, Seccion.nombre).all()

    vigentes = versiones_vigentes(colegio, anio)
    version_ids = [v.id for v in vigentes.values()]
    celdas = HorarioCelda.query.filter(
        HorarioCelda.version_id.in_(version_ids)).all() if version_ids else []

    asignadas_por_sm = defaultdict(int)
    asignadas_por_profesor = defaultdict(int)
    for celda in celdas:
        asignadas_por_sm[celda.seccion_materia_id] += 1
        if celda.profesor_id:
            asignadas_por_profesor[celda.profesor_id] += 1

    filas_seccion = []
    filas_materia = []
    sin_cubrir = []
    niveles = {}
    areas = {}
    total_plan = total_asignadas = 0

    for seccion in secciones:
        plan_seccion = 0
        asig_seccion = 0
        for sm in seccion.materias:
            plan = sm.horas_semanales
            asig = asignadas_por_sm.get(sm.id, 0)
            falta = max(plan - asig, 0)
            plan_seccion += plan
            asig_seccion += asig
            total_plan += plan
            total_asignadas += asig

            fila = {
                'seccion': seccion,
                'materia': sm.materia,
                'area': sm.materia.area,
                'plan': plan,
                'asignadas': asig,
                'faltan': falta,
                'cobertura': round(asig * 100 / plan, 1) if plan else 0,
            }
            filas_materia.append(fila)
            if falta:
                sin_cubrir.append(fila)

            nivel = seccion.grado.nivel
            n = niveles.setdefault(nivel.id, {
                'nivel': nivel, 'secciones': 0, 'plan': 0, 'asignadas': 0,
            })
            n['plan'] += plan
            n['asignadas'] += asig

            clave_area = sm.materia.area.nombre if sm.materia.area else 'Sin área'
            a = areas.setdefault(clave_area, {
                'area': sm.materia.area, 'nombre': clave_area,
                'plan': 0, 'asignadas': 0,
            })
            a['plan'] += plan
            a['asignadas'] += asig

        filas_seccion.append({
            'seccion': seccion,
            'plan': plan_seccion,
            'asignadas': asig_seccion,
            'faltan': max(plan_seccion - asig_seccion, 0),
            'cobertura': round(asig_seccion * 100 / plan_seccion, 1)
            if plan_seccion else 0,
            'version': vigentes.get(seccion.turno_id),
        })
        if seccion.grado.nivel_id in niveles:
            niveles[seccion.grado.nivel_id]['secciones'] += 1

    for n in niveles.values():
        n['faltan'] = max(n['plan'] - n['asignadas'], 0)
        n['cobertura'] = round(n['asignadas'] * 100 / n['plan'], 1) if n['plan'] else 0

    for a in areas.values():
        a['faltan'] = max(a['plan'] - a['asignadas'], 0)
        a['cobertura'] = round(a['asignadas'] * 100 / a['plan'], 1) if a['plan'] else 0

    docentes = []
    for profe in Profesor.query.filter_by(
            colegio_id=colegio.id, activo=True).order_by(Profesor.nombre).all():
        asig = asignadas_por_profesor.get(profe.id, 0)
        docentes.append({
            'profesor': profe,
            'asignadas': asig,
            'maximo': profe.horas_max_semana,
            'cobertura': round(asig * 100 / profe.horas_max_semana, 1)
            if profe.horas_max_semana else None,
        })

    resumen = {
        'plan': total_plan,
        'asignadas': total_asignadas,
        'faltan': max(total_plan - total_asignadas, 0),
        'cobertura': round(total_asignadas * 100 / total_plan, 1) if total_plan else 0,
        'secciones': len(secciones),
        'sin_cubrir': len(sin_cubrir),
    }
    return {
        'anio': anio,
        'secciones': filas_seccion,
        'niveles': sorted(niveles.values(), key=lambda x: x['nivel'].nombre),
        'areas': sorted(areas.values(), key=lambda x: x['nombre']),
        'docentes': docentes,
        'sin_cubrir': sorted(
            sin_cubrir,
            key=lambda f: (f['seccion'].grado.nombre, f['seccion'].nombre,
                           f['materia'].nombre)),
        'resumen': resumen,
        'versiones': vigentes,
    }


def horario_seccion(version, seccion):
    """Grilla de una sección: una fila por rango horario, días como columnas."""
    bloques = sorted(seccion.plantilla.bloques,
                     key=lambda b: (b.hora_inicio, b.hora_fin))
    dias = sorted({b.dia_semana for b in bloques})
    celdas = HorarioCelda.query.filter_by(
        version_id=version.id, seccion_id=seccion.id).all()
    mapa_celdas = {c.bloque_id: c for c in celdas}
    mapa_bloques = {(b.dia_semana, b.hora_inicio, b.hora_fin): b
                    for b in bloques}

    tiempos = sorted({(b.hora_inicio, b.hora_fin, b.tipo) for b in bloques})
    filas = []
    for inicio, fin, tipo in tiempos:
        fila = {
            'inicio': inicio, 'fin': fin, 'tipo': tipo, 'por_dia': {},
        }
        for dia in dias:
            bloque = mapa_bloques.get((dia, inicio, fin))
            fila['por_dia'][dia] = (
                mapa_celdas.get(bloque.id) if bloque and tipo == 'clase' else None
            )
        filas.append(fila)

    return {
        'version': version,
        'seccion': seccion,
        'dias': dias,
        'filas': filas,
        'total': len(celdas),
    }


def horario_docente(profesor, versiones):
    """Celdas del docente agrupadas por nivel y turno."""
    ids = [v.id for v in versiones]
    celdas = HorarioCelda.query.filter(
        HorarioCelda.version_id.in_(ids),
        HorarioCelda.profesor_id == profesor.id,
    ).all() if ids else []

    grupos = {}
    for celda in celdas:
        seccion = celda.seccion_materia.seccion
        clave = (seccion.grado.nivel_id, seccion.turno_id)
        grupo = grupos.setdefault(clave, {
            'nivel': seccion.grado.nivel,
            'turno': seccion.turno,
            'celdas': [],
        })
        grupo['celdas'].append(celda)

    salida = []
    for grupo in grupos.values():
        del_grupo = grupo['celdas']
        dias = sorted({c.dia_semana for c in del_grupo})
        horarios = sorted({(c.bloque.hora_inicio, c.bloque.hora_fin)
                           for c in del_grupo})
        mapa = {(c.dia_semana, c.bloque.hora_inicio, c.bloque.hora_fin): c
                for c in del_grupo}
        filas = [
            {'inicio': inicio, 'fin': fin,
             'por_dia': {d: mapa.get((d, inicio, fin)) for d in dias}}
            for inicio, fin in horarios
        ]
        salida.append({
            'nivel': grupo['nivel'],
            'turno': grupo['turno'],
            'dias': dias,
            'filas': filas,
            'total': len(del_grupo),
        })
    salida.sort(key=lambda g: (g['nivel'].nombre, g['turno'].nombre))
    return {'profesor': profesor, 'grupos': salida,
            'total': len(celdas)}
