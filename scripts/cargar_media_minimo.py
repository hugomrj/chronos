"""Datos mínimos de Educación Media, 1er curso, secciones A–D.

Deja la base lista para generar el horario:

  Nivel:        Educación Media · 40 h semanales
  Curso:        1°
  Secciones:    A, B, C, D
  Plan:         40 h (7 materias)
  Estructura:   una sola · Doble escolaridad · 8 bloques por día
  Docentes:     uno por materia, de lunes a viernes, 07:30–16:00

Cada materia se dicta en bloques de 2 horas cátedra (2 bloques seguidos).

Uso recomendado sobre una base limpia:

  python scripts/drop_db.py
  python scripts/create_db.py
  python scripts/init_schema.py
  python scripts/seed_data.py
  python scripts/cargar_media_minimo.py

También es idempotente: si las entidades ya existen, las actualiza.
"""
from datetime import date, time
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db
from app.factory import create_app
from app.models import (
    AnioLectivo, AreaConocimiento, Bloque, Colegio, Grado, HorarioCelda,
    HorarioVersion,
    Materia, Nivel, PlanEstudio, PlanGrado, PlanMateria, PlantillaHorario,
    Profesor, ProfesorDisponibilidad, ProfesorMateria, Seccion, SeccionMateria,
    Turno, Usuario,
)

ANIO = 2026
NIVEL = 'Educación Media'
CURSO = '1°'
HORAS_NIVEL = 40
TURNO = 'Doble escolaridad'
ESTRUCTURA = 'Doble escolaridad'
SECCIONES = ['A', 'B', 'C', 'D']

# (materia, área, horas semanales)
# Todas las materias se dictan en bloques de 2 horas cátedra,
# por eso las horas son pares.
MATERIAS = [
    ('Matemática', 'Matemática y sus Tecnologías', 8),
    ('Lengua y Literatura', 'Lengua y Literatura', 8),
    ('Ciencias Naturales', 'Ciencias Básicas', 6),
    ('Ciencias Sociales', 'Ciencias Sociales', 6),
    ('Informática', 'Técnicas y Tecnológicas', 4),
    ('Educación Física', 'Ciencias Básicas', 4),
    ('Formación Ética y Ciudadana', 'Ciencias Sociales', 4),
]

# (nombre, documento, materia)
DOCENTES = [
    ('Prof. Matemática', '9100001', 'Matemática'),
    ('Prof. Lengua', '9100002', 'Lengua y Literatura'),
    ('Prof. Ciencias Naturales', '9100003', 'Ciencias Naturales'),
    ('Prof. Ciencias Sociales', '9100004', 'Ciencias Sociales'),
    ('Prof. Informática', '9100005', 'Informática'),
    ('Prof. Educación Física', '9100006', 'Educación Física'),
    ('Prof. Formación Ética', '9100007', 'Formación Ética y Ciudadana'),
]

# Doble escolaridad: 8 bloques de clase por día = 40 por semana.
# Cada materia ocupa 2 bloques consecutivos (2 horas cátedra).
# Cada tramo tiene 2 pares consecutivos, separados por un recreo.
BLOQUES = [
    ('clase', '07:30', '08:10'),
    ('clase', '08:10', '08:50'),
    ('receso', '08:50', '09:10'),
    ('clase', '09:10', '09:50'),
    ('clase', '09:50', '10:30'),
    ('receso', '10:30', '13:00'),
    ('clase', '13:00', '13:40'),
    ('clase', '13:40', '14:20'),
    ('receso', '14:20', '14:40'),
    ('clase', '14:40', '15:20'),
    ('clase', '15:20', '16:00'),
]
DIAS = [1, 2, 3, 4, 5]


def obtener_colegio():
    usuario = Usuario.query.order_by(Usuario.id).first()
    colegio = usuario.colegio if usuario and usuario.colegio else None
    if colegio is None:
        colegio = Colegio.query.order_by(Colegio.id).first()
    if colegio is None:
        colegio = Colegio(nombre='Colegio Demo')
        db.session.add(colegio)
        db.session.flush()
    colegio.usa_aulas = False
    return colegio


def obtener_anio(colegio):
    anio = AnioLectivo.query.filter_by(colegio_id=colegio.id, nombre=str(ANIO)).first()
    if anio is None:
        anio = AnioLectivo(
            colegio_id=colegio.id, nombre=str(ANIO),
            fecha_inicio=date(ANIO, 1, 1), fecha_fin=date(ANIO, 11, 30),
            activo=True,
        )
        db.session.add(anio)
        db.session.flush()
    for otro in AnioLectivo.query.filter_by(colegio_id=colegio.id).all():
        otro.activo = (otro.id == anio.id)
    return anio


def obtener_nivel(colegio):
    nivel = Nivel.query.filter_by(colegio_id=colegio.id, nombre=NIVEL).first()
    if nivel is None:
        nivel = Nivel(colegio_id=colegio.id, nombre=NIVEL)
        db.session.add(nivel)
    nivel.horas_semanales = HORAS_NIVEL
    db.session.flush()
    return nivel


def obtener_curso(nivel):
    grado = Grado.query.filter_by(nivel_id=nivel.id, nombre=CURSO).first()
    if grado is None:
        grado = Grado(nivel_id=nivel.id, nombre=CURSO)
        db.session.add(grado)
        db.session.flush()
    return grado


def obtener_area(colegio, nombre):
    area = AreaConocimiento.query.filter_by(colegio_id=colegio.id, nombre=nombre).first()
    if area is None:
        area = AreaConocimiento(colegio_id=colegio.id, nombre=nombre, activa=True)
        db.session.add(area)
        db.session.flush()
    return area


def obtener_turno(colegio):
    turno = Turno.query.filter_by(colegio_id=colegio.id, nombre=TURNO).first()
    if turno is None:
        turno = Turno(colegio_id=colegio.id, nombre=TURNO)
        db.session.add(turno)
        db.session.flush()
    return turno


def obtener_estructura(colegio, turno):
    plantilla = PlantillaHorario.query.filter_by(
        colegio_id=colegio.id, nombre=ESTRUCTURA).first()
    if plantilla is None:
        plantilla = PlantillaHorario(
            colegio_id=colegio.id, turno_id=turno.id, nombre=ESTRUCTURA)
        db.session.add(plantilla)
        db.session.flush()
    elif plantilla.turno_id != turno.id:
        plantilla.turno_id = turno.id

    deseados = []
    for dia in DIAS:
        for numero, (tipo, desde, hasta) in enumerate(BLOQUES, start=1):
            deseados.append((dia, numero, time.fromisoformat(desde),
                             time.fromisoformat(hasta), tipo))

    actuales = [
        (b.dia_semana, b.numero, b.hora_inicio, b.hora_fin, b.tipo)
        for b in plantilla.bloques
    ]
    if actuales != deseados:
        bloques_ids = [b.id for b in plantilla.bloques]
        con_celdas = HorarioCelda.query.filter(
            HorarioCelda.bloque_id.in_(bloques_ids)).first() if bloques_ids else None
        if con_celdas:
            print('  ! La estructura tiene horarios generados: no se reestructura.')
        else:
            for bloque in list(plantilla.bloques):
                db.session.delete(bloque)
            db.session.flush()
            for dia, numero, inicio, fin, tipo in deseados:
                db.session.add(Bloque(
                    plantilla_id=plantilla.id, dia_semana=dia, numero=numero,
                    hora_inicio=inicio, hora_fin=fin, tipo=tipo,
                ))
            db.session.flush()
    return plantilla


def crear_plan(colegio, nivel, grado, materias):
    plan = PlanEstudio.query.filter_by(
        colegio_id=colegio.id, nivel_id=nivel.id,
        nombre='Plan 1° Educación Media').first()
    if plan is None:
        plan = PlanEstudio(
            colegio_id=colegio.id, nivel_id=nivel.id,
            nombre='Plan 1° Educación Media', activo=True,
        )
        db.session.add(plan)
        db.session.flush()
    plan.activo = True

    if not PlanGrado.query.filter_by(plan_id=plan.id, grado_id=grado.id).first():
        db.session.add(PlanGrado(plan_id=plan.id, grado_id=grado.id))

    PlanMateria.query.filter_by(plan_id=plan.id, grado_id=grado.id).delete()
    db.session.flush()

    for materia, _area, horas in materias:
        db.session.add(PlanMateria(
            plan_id=plan.id, grado_id=grado.id, materia_id=materia.id,
            horas_semanales=horas, max_bloques_por_dia=2,
            requiere_bloque_doble=True, tipo_plan='comun',
        ))
    db.session.flush()
    return plan


def crear_secciones(colegio, anio, grado, plan, turno, plantilla):
    secciones = []
    for nombre in SECCIONES:
        seccion = Seccion.query.filter_by(
            anio_lectivo_id=anio.id, grado_id=grado.id, nombre=nombre).first()
        if seccion is None:
            seccion = Seccion(
                anio_lectivo_id=anio.id, grado_id=grado.id, plan_id=plan.id,
                especialidad_id=plan.especialidad_id, turno_id=turno.id,
                nombre=nombre, plantilla_id=plantilla.id,
            )
            db.session.add(seccion)
        else:
            seccion.plan_id = plan.id
            seccion.especialidad_id = plan.especialidad_id
            seccion.turno_id = turno.id
            seccion.plantilla_id = plantilla.id
        db.session.flush()

        deseadas = {
            pm.materia_id: pm for pm in PlanMateria.query.filter_by(
                plan_id=plan.id, grado_id=grado.id).all()
        }
        actuales = {sm.materia_id: sm for sm in seccion.materias}
        for materia_id, pm in deseadas.items():
            sm = actuales.get(materia_id)
            if sm is None:
                db.session.add(SeccionMateria(
                    seccion_id=seccion.id, materia_id=materia_id,
                    horas_semanales=pm.horas_semanales,
                    max_bloques_por_dia=pm.max_bloques_por_dia,
                    requiere_bloque_doble=pm.requiere_bloque_doble,
                ))
            else:
                sm.horas_semanales = pm.horas_semanales
                sm.max_bloques_por_dia = pm.max_bloques_por_dia
                sm.requiere_bloque_doble = pm.requiere_bloque_doble

        # Materias que ya no están en el plan.
        for materia_id, sm in actuales.items():
            if materia_id in deseadas:
                continue
            if HorarioCelda.query.filter_by(seccion_materia_id=sm.id).first():
                print(f'  ! {seccion.nombre}: conserva {sm.materia.nombre} (tiene clases)')
            else:
                db.session.delete(sm)
        secciones.append(seccion)
    db.session.flush()
    return secciones


def crear_docentes(colegio, materias):
    docentes = []
    for nombre, documento, materia_nombre in DOCENTES:
        materia = materias[materia_nombre]
        profe = Profesor.query.filter_by(
            colegio_id=colegio.id, documento=documento).first()
        if profe is None:
            profe = Profesor(colegio_id=colegio.id, documento=documento)
            db.session.add(profe)
        profe.nombre = nombre
        profe.horas_max_semana = 40
        profe.activo = True
        db.session.flush()

        if not ProfesorMateria.query.filter_by(
                profesor_id=profe.id, materia_id=materia.id).first():
            db.session.add(ProfesorMateria(
                profesor_id=profe.id, materia_id=materia.id))

        # Disponibilidad del escenario: lunes a viernes, jornada completa.
        for fila in list(profe.disponibilidad):
            db.session.delete(fila)
        db.session.flush()
        for dia in DIAS:
            db.session.add(ProfesorDisponibilidad(
                profesor_id=profe.id, dia_semana=dia,
                hora_desde=time(7, 30), hora_hasta=time(16, 0),
                tipo='disponible',
            ))
        docentes.append(profe)
    db.session.flush()
    return docentes


def main():
    app = create_app()
    with app.app_context():
        colegio = obtener_colegio()
        anio = obtener_anio(colegio)
        nivel = obtener_nivel(colegio)
        grado = obtener_curso(nivel)
        turno = obtener_turno(colegio)
        plantilla = obtener_estructura(colegio, turno)

        materias = {}
        for nombre, area_nombre, _horas in MATERIAS:
            area = obtener_area(colegio, area_nombre)
            materia = Materia.query.filter_by(
                colegio_id=colegio.id, nivel_id=nivel.id, nombre=nombre).first()
            if materia is None:
                materia = Materia(
                    colegio_id=colegio.id, nivel_id=nivel.id,
                    area_id=area.id, nombre=nombre,
                )
                db.session.add(materia)
                db.session.flush()
            materia.area_id = area.id
            materias[nombre] = materia

        plan = crear_plan(colegio, nivel, grado, list(zip(
            [materias[n] for n, _a, _h in MATERIAS],
            [a for _n, a, _h in MATERIAS],
            [h for _n, _a, h in MATERIAS],
        )))
        secciones = crear_secciones(colegio, anio, grado, plan, turno, plantilla)

        # Planes del mismo nivel que quedaron sin secciones: se desactivan
        # para que no confundan en el listado.
        usados = {s.plan_id for s in Seccion.query.filter_by(
            anio_lectivo_id=anio.id).all()}
        for otro in PlanEstudio.query.filter_by(
                colegio_id=colegio.id, nivel_id=nivel.id).all():
            if otro.id != plan.id and otro.id not in usados:
                otro.activo = False

        docentes = crear_docentes(colegio, materias)

        # Una sola estructura de horario: se eliminan las que ya no usa nadie.
        for otra in PlantillaHorario.query.filter(
                PlantillaHorario.colegio_id == colegio.id,
                PlantillaHorario.id != plantilla.id).all():
            en_uso = Seccion.query.filter_by(plantilla_id=otra.id).first()
            con_celdas = HorarioCelda.query.join(
                Bloque, HorarioCelda.bloque_id == Bloque.id
            ).filter(Bloque.plantilla_id == otra.id).first()
            if not en_uso and not con_celdas:
                db.session.delete(otra)
        db.session.flush()

        # Turnos que quedaron sin estructura ni secciones.
        for otro in Turno.query.filter(
                Turno.colegio_id == colegio.id, Turno.id != turno.id).all():
            tiene_plantilla = PlantillaHorario.query.filter_by(
                turno_id=otro.id).first()
            tiene_seccion = Seccion.query.filter_by(turno_id=otro.id).first()
            tiene_version = HorarioVersion.query.filter_by(
                turno_id=otro.id).first()
            if not tiene_plantilla and not tiene_seccion and not tiene_version:
                db.session.delete(otro)

        colegio.usa_aulas = False
        db.session.commit()

        print('Datos mínimos cargados:')
        print(f'  Colegio:    {colegio.nombre} (sin aulas)')
        print(f'  Año:        {anio.nombre} (activo)')
        print(f'  Nivel:      {nivel.nombre} · {nivel.horas_semanales} h semanales')
        print(f'  Curso:      {grado.nombre}')
        print(f'  Secciones:  {", ".join(s.nombre for s in secciones)}')
        print(f'  Plan:       {plan.nombre}')
        for nombre, _area, horas in MATERIAS:
            print(f'              {nombre}: {horas} h')
        print(f'  Estructura: {plantilla.nombre} (8 bloques de clase por día)')
        print(f'  Docentes:   {len(docentes)} (lunes a viernes, 07:30–16:00)')
        print()
        print('Listo. Entrá a Horarios, elegí «Doble escolaridad» y generá.')


if __name__ == '__main__':
    main()
