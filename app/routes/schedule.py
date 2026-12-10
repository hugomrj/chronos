from datetime import time

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    AnioLectivo, AreaConocimiento, Aula, Bloque, Grado, HorarioCelda, Materia,
    Nivel, PlanEstudio, PlanGrado,
    PlanMateria, PlantillaHorario, Profesor, Seccion, SeccionMateria, Turno,
)
from app.utils.helpers import (
    DIAS_SEMANA, parse_int, parse_time,
)
from app.utils.colegio import anio_activo, colegio_actual



def register_schedule_routes(app):
    """Plantillas de horario, secciones y planes de estudio."""

    def _colegio():
        colegio = colegio_actual()
        if not colegio:
            flash('Primero creá un colegio para continuar.', 'warning')
        return colegio

    def _plantilla(plantilla_id, colegio):
        item = db.session.get(PlantillaHorario, plantilla_id)
        if not item or item.colegio_id != colegio.id:
            abort(404)
        return item

    def _seccion(seccion_id, colegio):
        item = db.session.get(Seccion, seccion_id)
        if not item:
            abort(404)
        if item.anio_lectivo.colegio_id != colegio.id:
            abort(404)
        return item

    def _planificada(seccion):
        return bool(seccion.plan_id and seccion.turno_id and seccion.plantilla_id)

    def _grado(grado_id, colegio):
        item = db.session.get(Grado, grado_id)
        if not item or item.nivel.colegio_id != colegio.id:
            abort(404)
        return item

    def _clase_count(plantilla):
        if not plantilla:
            return 0
        return Bloque.query.filter_by(plantilla_id=plantilla.id, tipo='clase').count()

    def _plantillas_ctx(colegio, edit=None, form=None, errors=None):
        return dict(
            crumb='Plantillas',
            items=PlantillaHorario.query.filter_by(colegio_id=colegio.id)
                                        .order_by(PlantillaHorario.nombre).all(),
            turnos=Turno.query.filter_by(colegio_id=colegio.id)
                               .order_by(Turno.nombre).all(),
            edit=edit,
            form=form or {},
            errors=errors or [],
        )

    def _detalle_ctx(plantilla, edit_bloque=None, form=None, errors=None, dia=None):
        bloques = sorted(plantilla.bloques, key=lambda b: (b.dia_semana, b.hora_inicio))
        por_dia = {d: [] for d in DIAS_SEMANA}
        for b in bloques:
            por_dia.setdefault(b.dia_semana, []).append(b)
        colegio = colegio_actual()
        return dict(
            crumb='Bloques',
            plantilla=plantilla,
            minutos_hora_catedra=(colegio.minutos_hora_catedra if colegio else 40),
            por_dia=por_dia,
            dias=DIAS_SEMANA,
            edit_bloque=edit_bloque,
            form=form or {},
            errors=errors or [],
            dia_sel=dia or 1,
            clases=_clase_count(plantilla),
            recesos=sum(1 for b in bloques if b.tipo == 'receso'),
        )

    def _secciones_ctx(colegio, edit=None, form=None, errors=None,
                       grado_id=None, plan_id=None, turno_id=None,
                       plantilla_id=None, seccion_nombre=None):
        anio = anio_activo(colegio.id)
        grado_sel = None
        items = []
        if grado_id:
            grado_sel = db.session.get(Grado, grado_id)
            if (grado_sel is None
                    or grado_sel.nivel.colegio_id != colegio.id):
                grado_sel = None
        secciones_nombres = []
        divisiones_por_grado = {}
        if anio:
            todos = Seccion.query.filter_by(anio_lectivo_id=anio.id).all()
            for sec in todos:
                if sec.nombre:
                    divisiones_por_grado.setdefault(
                        str(sec.grado_id), []).append(sec.nombre)

            consulta = Seccion.query.filter_by(anio_lectivo_id=anio.id) \
                                    .join(Grado)
            if grado_sel:
                consulta = consulta.filter(Seccion.grado_id == grado_sel.id)
            if plan_id:
                consulta = consulta.filter(Seccion.plan_id == plan_id)
            if turno_id:
                consulta = consulta.filter(Seccion.turno_id == turno_id)
            if plantilla_id:
                consulta = consulta.filter(Seccion.plantilla_id == plantilla_id)
            if seccion_nombre:
                consulta = consulta.filter(Seccion.nombre == seccion_nombre)
            items = consulta.order_by(Grado.nombre, Seccion.nombre).all()

            secciones_nombres = sorted({
                sec.nombre for sec in todos
                if sec.nombre
                and (not grado_sel or sec.grado_id == grado_sel.id)
            })

        planes = PlanEstudio.query.filter_by(
            colegio_id=colegio.id, activo=True)
        if grado_sel:
            planes = planes.filter(PlanEstudio.nivel_id == grado_sel.nivel_id)
        return dict(
            crumb='Unidades académicas',
            anio=anio,
            items=items,
            secciones_nombres=secciones_nombres,
            divisiones_por_grado=divisiones_por_grado,
            seccion_filtro=seccion_nombre,
            grados=Grado.query.join(Grado.nivel)
                              .filter_by(colegio_id=colegio.id)
                              .order_by(Grado.nombre).all(),
            planes=planes.order_by(PlanEstudio.nombre).all(),
            grado_sel=grado_sel,
            plan_filtro=plan_id,
            turno_filtro=turno_id,
            plantilla_filtro=plantilla_id,
            turnos=Turno.query.filter_by(colegio_id=colegio.id)
                               .order_by(Turno.nombre).all(),
            aulas=Aula.query.filter_by(colegio_id=colegio.id, activa=True)
                             .order_by(Aula.nombre).all(),
            plantillas=PlantillaHorario.query.filter_by(colegio_id=colegio.id)
                                             .order_by(PlantillaHorario.nombre).all(),
            edit=edit,
            form=form or {},
            errors=errors or [],
        )

    def _plan_materias_ctx(plan, edit=None, form=None, errors=None):
        items = PlanMateria.query.filter_by(
            plan_id=plan.id
        ).join(Materia).order_by(Materia.nombre).all()
        grados = sorted(plan.grados, key=lambda g: g.nombre)
        return dict(
            crumb=f'Plan · {plan.nombre}',
            plan=plan,
            grados=grados,
            items=items,
            total_horas=sum(
                gm.horas_curso(g.id) for gm in items for g in grados),
            materias=[
                m for m in Materia.query.filter_by(
                    colegio_id=plan.colegio_id, nivel_id=plan.nivel_id
                ).order_by(Materia.nombre).all()
                if (plan.especialidad and (
                        not m.especialidades or plan.especialidad in m.especialidades))
                or (not plan.especialidad and not m.especialidades)
            ],
            edit=edit,
            form=form or {},
            errors=errors or [],
        )

    def _propagar_a_secciones(plan, materia):
        """El plan es la fuente de verdad: actualiza las copias de las secciones."""
        gm = db.session.get(PlanMateria, (plan.id, materia.id))
        if gm is None:
            return
        for seccion in Seccion.query.filter_by(plan_id=plan.id).all():
            sm = SeccionMateria.query.filter_by(
                seccion_id=seccion.id, materia_id=materia.id).first()
            horas = gm.horas_curso(seccion.grado_id)
            if horas <= 0:
                if sm is not None:
                    db.session.delete(sm)
                continue
            if sm is None:
                db.session.add(SeccionMateria(
                    seccion_id=seccion.id, materia_id=materia.id,
                    horas_semanales=horas,
                    max_bloques_por_dia=gm.max_bloques_por_dia,
                    requiere_bloque_doble=gm.requiere_bloque_doble,
                ))
            else:
                sm.horas_semanales = horas
                sm.max_bloques_por_dia = gm.max_bloques_por_dia
                sm.requiere_bloque_doble = gm.requiere_bloque_doble

    def _seccion_plan_ctx(seccion, edit=None, form=None, errors=None):
        items = SeccionMateria.query.filter_by(seccion_id=seccion.id) \
                                    .join(Materia).order_by(Materia.nombre).all()
        total = sum(sm.horas_semanales for sm in items)
        disponible = _clase_count(seccion.plantilla)
        gm_map = {gm.materia_id: gm for gm in PlanMateria.query.filter_by(
            plan_id=seccion.plan_id).all()}
        profesores_activos = Profesor.query.filter_by(
            colegio_id=seccion.anio_lectivo.colegio_id, activo=True).all()
        sin_docente = set()
        for sm in items:
            hay = False
            for prof in profesores_activos:
                if sm.materia not in prof.materias:
                    continue
                if (sm.materia.especialidades and (
                        not seccion.especialidad
                        or seccion.especialidad not in prof.especialidades)):
                    continue
                permitidas = {
                    f.seccion_id for f in prof.materia_secciones
                    if f.materia_id == sm.materia_id
                }
                if permitidas and seccion.id not in permitidas:
                    continue
                hay = True
                break
            if not hay:
                sin_docente.add(sm.id)
        return dict(
            crumb=f'Plan · {seccion.grado.nombre} {seccion.nombre}',
            seccion=seccion,
            items=items,
            gm_map=gm_map,
            sin_docente=sin_docente,
            total_horas=total,
            disponible=disponible,
            materias=[
                m for m in Materia.query.filter_by(
                    colegio_id=seccion.anio_lectivo.colegio_id,
                    nivel_id=seccion.grado.nivel_id,
                ).order_by(Materia.nombre).all()
                if not m.especialidades or (
                    seccion.especialidad and seccion.especialidad in m.especialidades)
            ],
            profesores=Profesor.query.filter_by(
                colegio_id=seccion.anio_lectivo.colegio_id, activo=True
            ).order_by(Profesor.nombre).all(),
            aulas=Aula.query.filter_by(
                colegio_id=seccion.anio_lectivo.colegio_id, activa=True
            ).order_by(Aula.nombre).all(),
            edit=edit,
            form=form or {},
            errors=errors or [],
        )

    # ------------------------------------------------------------------
    # PLANTILLAS
    # ------------------------------------------------------------------
    @app.route('/plantillas')
    @login_required
    def plantillas():
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))

        edit = None
        edit_id = request.args.get('editar', type=int)
        if edit_id:
            edit = db.session.get(PlantillaHorario, edit_id)
            if edit and edit.colegio_id != colegio.id:
                edit = None

        return render_template('schedule/plantillas.html',
                               **_plantillas_ctx(colegio, edit=edit))

    @app.route('/plantillas/guardar', methods=['POST'])
    @login_required
    def plantilla_guardar():
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))

        item_id = request.form.get('id', type=int)
        item = db.session.get(PlantillaHorario, item_id) if item_id else None
        if item and item.colegio_id != colegio.id:
            item = None

        nombre = (request.form.get('nombre') or '').strip() or None
        turno_id = parse_int(request.form.get('turno_id'))
        turno = db.session.get(Turno, turno_id) if turno_id else None
        if turno and turno.colegio_id != colegio.id:
            turno = None

        errors = []
        if not nombre:
            errors.append('El nombre de la plantilla es obligatorio.')
        if not turno:
            errors.append('Seleccioná un turno válido.')

        if errors:
            return render_template('schedule/plantillas.html',
                                   **_plantillas_ctx(colegio, edit=item,
                                                     form=request.form,
                                                     errors=errors))

        if item:
            item.nombre = nombre
            item.turno_id = turno.id
        else:
            item = PlantillaHorario(colegio_id=colegio.id, nombre=nombre,
                                    turno_id=turno.id)
            db.session.add(item)

        try:
            db.session.commit()
            flash('Plantilla guardada correctamente.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('Ya existe una plantilla con ese nombre.', 'error')

        return redirect(url_for('plantillas'))

    @app.route('/plantillas/<int:plantilla_id>/eliminar', methods=['POST'])
    @login_required
    def plantilla_eliminar(plantilla_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        item = _plantilla(plantilla_id, colegio)

        try:
            db.session.delete(item)
            db.session.commit()
            flash('Plantilla eliminada.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se puede eliminar: hay secciones que usan esta plantilla.', 'error')
        return redirect(url_for('plantillas'))

    @app.route('/plantillas/<int:plantilla_id>')
    @login_required
    def plantilla_detalle(plantilla_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        item = _plantilla(plantilla_id, colegio)

        edit_bloque = None
        edit_id = request.args.get('editar', type=int)
        if edit_id:
            edit_bloque = db.session.get(Bloque, edit_id)
            if edit_bloque and edit_bloque.plantilla_id != item.id:
                edit_bloque = None

        dia = request.args.get('dia', type=int) or (edit_bloque.dia_semana if edit_bloque else 1)
        return render_template('schedule/plantilla_detalle.html',
                               **_detalle_ctx(item, edit_bloque=edit_bloque, dia=dia))

    @app.route('/plantillas/<int:plantilla_id>/bloques/guardar', methods=['POST'])
    @login_required
    def bloque_guardar(plantilla_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plantilla = _plantilla(plantilla_id, colegio)

        bloque_id = request.form.get('id', type=int)
        bloque = db.session.get(Bloque, bloque_id) if bloque_id else None
        if bloque and bloque.plantilla_id != plantilla.id:
            bloque = None
        es_edicion = bloque is not None

        inicio = parse_time(request.form.get('hora_inicio'))
        fin = parse_time(request.form.get('hora_fin'))
        tipo = request.form.get('tipo') or 'clase'
        cantidad = 1 if es_edicion else (parse_int(
            request.form.get('cantidad'), 1) or 1)

        if es_edicion:
            dia = parse_int(request.form.get('dia_semana'))
            dias = [dia] if dia in DIAS_SEMANA else []
        else:
            dias = [parse_int(x) for x in request.form.getlist('dias')]
            dias = [d for d in dias if d in DIAS_SEMANA]

        errors = []
        if not dias:
            errors.append('Seleccioná al menos un día.')
        if not inicio:
            errors.append('Completá la hora de inicio.')
        if not fin:
            errors.append('Completá la hora de fin.')
        if cantidad < 1 or cantidad > 4:
            errors.append('La cantidad de bloques debe estar entre 1 y 4.')
        if tipo not in ('clase', 'receso'):
            errors.append('El tipo de bloque no es válido.')

        inicio_min = fin_min = None
        cada = None
        if inicio and fin:
            inicio_min = inicio.hour * 60 + inicio.minute
            fin_min = fin.hour * 60 + fin.minute
            if fin_min <= inicio_min:
                errors.append('La hora de fin debe ser posterior a la de inicio.')
            else:
                total = fin_min - inicio_min
                if total % cantidad != 0:
                    errors.append(
                        f'No se puede dividir {total} min en {cantidad} bloques iguales.')
                else:
                    cada = total // cantidad
                    if cada < 1:
                        errors.append('Cada bloque debe durar al menos 1 minuto.')

        numero_edit = None
        if es_edicion:
            numero_edit = parse_int(request.form.get('numero'))
            if not numero_edit or numero_edit < 1:
                errors.append('El número de bloque debe ser mayor a cero.')

        nuevos = []
        if not errors:
            for dia in dias:
                existentes = Bloque.query.filter_by(
                    plantilla_id=plantilla.id, dia_semana=dia).all()
                if es_edicion:
                    existentes = [b for b in existentes if b.id != bloque.id]
                    base = numero_edit
                else:
                    base = max((b.numero for b in existentes), default=0) + 1

                for i in range(cantidad):
                    ini_i = inicio_min + i * cada
                    fin_i = ini_i + cada
                    h_ini = time(ini_i // 60, ini_i % 60)
                    h_fin = time(fin_i // 60, fin_i % 60)
                    numero_i = base + i

                    for b in existentes:
                        if h_ini < b.hora_fin and h_fin > b.hora_inicio:
                            errors.append(
                                f'{DIAS_SEMANA[dia]}: el bloque '
                                f'{h_ini.strftime("%H:%M")}–{h_fin.strftime("%H:%M")} '
                                f'se solapa con {b.hora_inicio.strftime("%H:%M")}–'
                                f'{b.hora_fin.strftime("%H:%M")}.')
                            break
                    for b in nuevos:
                        if (b['dia'] == dia and h_ini < b['fin']
                                and h_fin > b['inicio']):
                            errors.append(
                                f'{DIAS_SEMANA[dia]}: los bloques nuevos se solapan.')
                            break

                    nuevos.append({
                        'dia': dia, 'numero': numero_i,
                        'inicio': h_ini, 'fin': h_fin,
                    })

        if errors:
            return render_template(
                'schedule/plantilla_detalle.html',
                **_detalle_ctx(plantilla, edit_bloque=bloque, form=request.form,
                               errors=errors,
                               dia=dias[0] if dias else 1),
            )

        if es_edicion:
            bloque.dia_semana = nuevos[0]['dia']
            bloque.numero = nuevos[0]['numero']
            bloque.hora_inicio = nuevos[0]['inicio']
            bloque.hora_fin = nuevos[0]['fin']
            bloque.tipo = tipo
        else:
            for datos in nuevos:
                db.session.add(Bloque(
                    plantilla_id=plantilla.id,
                    dia_semana=datos['dia'],
                    numero=datos['numero'],
                    hora_inicio=datos['inicio'],
                    hora_fin=datos['fin'],
                    tipo=tipo,
                ))

        try:
            db.session.commit()
            flash('Bloque(s) guardado(s) correctamente.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar. Revisá el número y el horario.', 'error')

        return redirect(url_for('plantilla_detalle', plantilla_id=plantilla.id,
                                dia=nuevos[0]['dia']))

    @app.route('/plantillas/<int:plantilla_id>/bloques/<int:bloque_id>/eliminar',
               methods=['POST'])
    @login_required
    def bloque_eliminar(plantilla_id, bloque_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plantilla = _plantilla(plantilla_id, colegio)
        bloque = db.get_or_404(Bloque, bloque_id)
        if bloque.plantilla_id != plantilla.id:
            abort(404)

        dia = bloque.dia_semana
        try:
            db.session.delete(bloque)
            db.session.commit()
            flash('Bloque eliminado.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se puede eliminar: el bloque está usado en un horario.', 'error')
        return redirect(url_for('plantilla_detalle', plantilla_id=plantilla.id, dia=dia))

    # ------------------------------------------------------------------
    # SECCIONES DE UN CURSO
    # ------------------------------------------------------------------
    @app.route('/grados/<int:grado_id>/secciones')
    @login_required
    def grado_secciones(grado_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        grado = _grado(grado_id, colegio)

        anio = anio_activo(colegio.id)
        secciones = []
        if anio:
            secciones = Seccion.query.filter_by(
                anio_lectivo_id=anio.id, grado_id=grado.id
            ).order_by(Seccion.nombre).all()

        return render_template(
            'schedule/grado_secciones.html',
            crumb=f'Secciones · {grado.nombre}',
            grado=grado, anio=anio, secciones=secciones,
        )

    # ------------------------------------------------------------------
    # PLAN BASE POR GRADO
    # ------------------------------------------------------------------
    @app.route('/grados/<int:grado_id>/plan')
    @login_required
    def grado_plan(grado_id):
        """Compatibilidad: redirige a las materias del plan del grado."""
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        grado = _grado(grado_id, colegio)

        plan_id = request.args.get('plan_id', type=int)
        plan = db.session.get(PlanEstudio, plan_id) if plan_id else None
        if plan is None or plan.colegio_id != colegio.id or grado not in plan.grados:
            plan = next((p for p in grado.planes
                         if p.colegio_id == colegio.id), None)
        if plan is None:
            flash('El curso no tiene un plan asignado.', 'warning')
            return redirect(url_for('planes'))

        return redirect(url_for('plan_materias', plan_id=plan.id))

    @app.route('/planes/<int:plan_id>/materias')
    @login_required
    def plan_materias(plan_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plan = db.session.get(PlanEstudio, plan_id)
        if not plan or plan.colegio_id != colegio.id:
            abort(404)

        edit = None
        materia_id = request.args.get('editar', type=int)
        if materia_id:
            edit = db.session.get(PlanMateria, (plan.id, materia_id))

        return render_template('schedule/plan_materias.html',
                               **_plan_materias_ctx(plan, edit=edit))

    @app.route('/planes/<int:plan_id>/materias/obtener', methods=['POST'])
    @login_required
    def plan_materias_obtener(plan_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plan = db.session.get(PlanEstudio, plan_id)
        if not plan or plan.colegio_id != colegio.id:
            abort(404)

        existentes = {
            pm.materia_id for pm in PlanMateria.query.filter_by(
                plan_id=plan.id).all()
        }
        disponibles = [
            m for m in Materia.query.filter_by(
                colegio_id=colegio.id, nivel_id=plan.nivel_id
            ).order_by(Materia.nombre).all()
            if m.id not in existentes
            and (plan.especialidad is None
                 or not m.especialidades
                 or plan.especialidad in m.especialidades)
        ]
        for materia in disponibles:
            db.session.add(PlanMateria(
                plan_id=plan.id,
                materia_id=materia.id,
                horas_por_curso={str(g.id): 0 for g in plan.grados},
                max_bloques_por_dia=2,
                requiere_bloque_doble=False,
            ))
        db.session.commit()
        if disponibles:
            flash(
                f'Se agregaron {len(disponibles)} materias con 0 h. '
                'Completá las horas por curso.', 'success')
        else:
            flash('No hay materias nuevas para agregar.', 'warning')
        return redirect(url_for('plan_materias', plan_id=plan.id))

    @app.route('/planes/<int:plan_id>/materias/guardar', methods=['POST'])
    @login_required
    def plan_materia_guardar(plan_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plan = db.session.get(PlanEstudio, plan_id)
        if not plan or plan.colegio_id != colegio.id:
            abort(404)

        materia_id = parse_int(request.form.get('materia_id'))
        original_id = parse_int(request.form.get('materia_original'))
        horas = parse_int(request.form.get('horas_semanales'))
        max_dia = parse_int(request.form.get('max_bloques_por_dia'), 2) or 2
        doble = request.form.get('requiere_bloque_doble') == 'on'

        materia = db.session.get(Materia, materia_id) if materia_id else None
        if materia and materia.colegio_id != colegio.id:
            materia = None

        edit = db.session.get(PlanMateria, (plan.id, original_id)) if original_id else None
        if edit is not None:
            materia = edit.materia

        errors = []
        if not materia:
            errors.append('Seleccioná una materia válida.')
        elif materia.nivel_id != plan.nivel_id:
            errors.append('La materia pertenece a otro nivel.')
        elif materia.especialidades and (
                not plan.especialidad or plan.especialidad not in materia.especialidades):
            errors.append('La materia no pertenece a la especialidad del plan.')
        if horas is None or horas < 1:
            errors.append('Cargá las horas semanales de la materia.')
        if max_dia < 1:
            errors.append('El máximo por día debe ser mayor a cero.')

        # Validar el máximo de horas del área de la materia, por curso.
        if materia and materia.area and materia.area.horas_max_semana:
            area = materia.area
            limite = area.horas_max_semana
            for g in plan.grados:
                total = horas_por_curso.get(str(g.id), 0)
                for gm in PlanMateria.query.filter_by(plan_id=plan.id).all():
                    if edit is not None and gm.materia_id == edit.materia_id:
                        continue
                    if gm.materia.area_id == area.id:
                        total += gm.horas_curso(g.id)
                if total > limite:
                    errors.append(
                        f'{g.nombre}: el área {area.nombre} quedaría con '
                        f'{total} h y su máximo es {limite} h.')
                    break

        if materia and not original_id:
            if db.session.get(PlanMateria, (plan.id, materia.id)):
                errors.append('Esa materia ya está en el plan.')

        if errors:
            return render_template('schedule/plan_materias.html',
                                   **_plan_materias_ctx(plan, edit=edit,
                                                        form=request.form,
                                                        errors=errors))

        if edit is None:
            edit = PlanMateria(plan_id=plan.id, materia_id=materia.id)
            db.session.add(edit)

        edit.horas_semanales = horas
        edit.max_bloques_por_dia = max_dia
        edit.requiere_bloque_doble = doble
        db.session.flush()

        # El plan rige: se actualizan todas las secciones que lo usan.
        _propagar_a_secciones(plan, materia)

        try:
            db.session.commit()
            flash('Materias del plan actualizadas y aplicadas a sus secciones.',
                  'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar la materia del plan. Revisá los datos.',
                  'error')
        return redirect(url_for('plan_materias', plan_id=plan.id))

    @app.route('/planes/<int:plan_id>/materias/<int:materia_id>/eliminar',
               methods=['POST'])
    @login_required
    def plan_materia_eliminar(plan_id, materia_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        plan = db.session.get(PlanEstudio, plan_id)
        if not plan or plan.colegio_id != colegio.id:
            abort(404)
        item = db.session.get(PlanMateria, (plan.id, materia_id))
        if not item:
            abort(404)

        db.session.delete(item)

        # Quitar también de las secciones que lo usan, salvo que ya tengan
        # clases ubicadas (ahí hay que vaciar el horario primero).
        con_celdas = 0
        for seccion in Seccion.query.filter_by(plan_id=plan.id).all():
            sm = SeccionMateria.query.filter_by(
                seccion_id=seccion.id, materia_id=materia_id).first()
            if sm is None:
                continue
            if HorarioCelda.query.filter_by(seccion_materia_id=sm.id).first():
                con_celdas += 1
                continue
            db.session.delete(sm)

        db.session.commit()
        if con_celdas:
            flash(f'Materia quitada del plan. {con_celdas} sección(es) la '
                  f'conservan porque tienen clases ya ubicadas.', 'warning')
        else:
            flash('Materia quitada del plan y de sus secciones.', 'success')
        return redirect(url_for('plan_materias', plan_id=plan.id))

    # ------------------------------------------------------------------
    # SECCIONES
    # ------------------------------------------------------------------
    @app.route('/secciones')
    @login_required
    def secciones():
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))

        edit = None
        edit_id = request.args.get('editar', type=int)
        if edit_id:
            edit = db.session.get(Seccion, edit_id)
            if edit and edit.anio_lectivo.colegio_id != colegio.id:
                edit = None

        grado_id = request.args.get('grado_id', type=int)
        return render_template('schedule/secciones.html',
                               **_secciones_ctx(
                                   colegio, edit=edit, grado_id=grado_id,
                                   plan_id=request.args.get('plan_id', type=int),
                                   turno_id=request.args.get('turno_id', type=int),
                                   plantilla_id=request.args.get(
                                       'plantilla_id', type=int),
                                   seccion_nombre=request.args.get('seccion')))

    @app.route('/secciones/crear/<int:grado_id>', methods=['POST'])
    @login_required
    def seccion_crear_implicita(grado_id):
        """Crea la sección A de un curso que todavía no tiene ninguna."""
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        anio = anio_activo(colegio.id)
        if not anio:
            flash('Activá un año lectivo antes de crear secciones.', 'warning')
            return redirect(url_for('anios'))
        grado = _grado(grado_id, colegio)
        seccion = Seccion.query.filter_by(
            anio_lectivo_id=anio.id, grado_id=grado.id).first()
        if seccion is None:
            seccion = Seccion(
                anio_lectivo_id=anio.id, grado_id=grado.id, nombre=None)
            db.session.add(seccion)
            db.session.commit()
            flash(f'Se creó la sección única de {grado.nombre}.', 'success')
        return redirect(url_for('secciones', editar=seccion.id))

    @app.route('/secciones/guardar', methods=['POST'])
    @login_required
    def seccion_guardar():
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))

        anio = anio_activo(colegio.id)
        if not anio:
            flash('Activá un año lectivo antes de crear secciones.', 'warning')
            return redirect(url_for('anios'))

        item_id = request.form.get('id', type=int)
        item = db.session.get(Seccion, item_id) if item_id else None
        if item and item.anio_lectivo.colegio_id != colegio.id:
            item = None

        nombre = (request.form.get('nombre') or '').strip() or None
        grado_id = parse_int(request.form.get('grado_id'))
        plan_id = parse_int(request.form.get('plan_id'))
        turno_id = parse_int(request.form.get('turno_id'))
        plantilla_id = parse_int(request.form.get('plantilla_id'))
        aula_id = parse_int(request.form.get('aula_base_id'))

        grado = db.session.get(Grado, grado_id) if grado_id else None
        if grado and grado.nivel.colegio_id != colegio.id:
            grado = None
        plan = db.session.get(PlanEstudio, plan_id) if plan_id else None
        if plan and plan.colegio_id != colegio.id:
            plan = None
        turno = db.session.get(Turno, turno_id) if turno_id else None
        if turno and turno.colegio_id != colegio.id:
            turno = None
        plantilla = db.session.get(PlantillaHorario, plantilla_id) if plantilla_id else None
        if plantilla and plantilla.colegio_id != colegio.id:
            plantilla = None
        aula = db.session.get(Aula, aula_id) if aula_id else None
        if aula and aula.colegio_id != colegio.id:
            aula = None

        errors = []
        if not grado:
            errors.append('Seleccioná un grado o curso válido.')
        if not plan and item:
            plan = item.plan
        if not plan:
            errors.append(
                'Seleccioná un plan de estudios. El plan define las materias y '
                'horas de la unidad académica.')
        elif grado and plan.nivel_id != grado.nivel_id:
            errors.append('El plan pertenece a otro nivel.')
        elif (grado and plan.especialidad_id and grado.especialidad_id
              and plan.especialidad_id != grado.especialidad_id):
            errors.append(
                'El plan no corresponde a la especialidad del curso.')
        elif grado:
            filas_plan = PlanMateria.query.filter_by(plan_id=plan.id).all()
            if not any(pm.horas_curso(grado.id) > 0 for pm in filas_plan):
                errors.append(
                    f'El plan {plan.nombre} no tiene materias con horas para '
                    f'{grado.nombre}. Cargalas en Planes de estudio antes de '
                    f'guardar la unidad.')

        if not turno:
            errors.append('Seleccioná un turno.')
        if not plantilla:
            errors.append('Seleccioná una estructura de horario.')
        elif turno and plantilla.turno_id != turno.id:
            errors.append('La estructura debe pertenecer al turno elegido.')
        if (item and item.plan_id and plan and item.plan_id != plan.id
                and HorarioCelda.query.filter_by(seccion_id=item.id).first()):
            errors.append(
                'La sección ya tiene horario generado. Eliminá esa versión '
                'antes de cambiarle el plan.')

        if grado:
            otras = [x for x in Seccion.query.filter_by(
                anio_lectivo_id=anio.id, grado_id=grado.id).all()
                if item is None or x.id != item.id]
            if nombre is None and otras:
                errors.append(
                    'El curso ya tiene secciones. Elegí una letra (A, B…).')
            if nombre and any((x.nombre or None) == nombre for x in otras):
                errors.append(f'Ya existe la sección {nombre}.')
            if nombre and any(not x.nombre for x in otras):
                errors.append(
                    'El curso ya tiene una sección única. Eliminala o ponele '
                    'una letra antes de agregar otra.')

        if errors:
            return render_template('schedule/secciones.html',
                                   **_secciones_ctx(colegio, edit=item,
                                                     form=request.form,
                                                     errors=errors))

        # Al planificar una sección, el plan puede no incluir todavía el curso.
        if plan and grado and plan not in grado.planes:
            db.session.add(PlanGrado(plan_id=plan.id, grado_id=grado.id))
            db.session.flush()

        creada = item is None
        plan_anterior = item.plan_id if item else None
        cambio_plan = bool(plan and plan_anterior and plan_anterior != plan.id)
        if item is None:
            item = Seccion(
                anio_lectivo_id=anio.id, grado_id=grado.id,
                plan_id=plan.id if plan else None,
                especialidad_id=plan.especialidad_id if plan else None,
                turno_id=turno.id if turno else None, nombre=nombre,
                aula_base_id=aula.id if aula else None,
                plantilla_id=plantilla.id if plantilla else None)
            db.session.add(item)
        else:
            item.grado_id = grado.id
            item.plan_id = plan.id if plan else None
            item.especialidad_id = plan.especialidad_id if plan else None
            item.turno_id = turno.id if turno else None
            item.nombre = nombre
            item.aula_base_id = aula.id if aula else None
            item.plantilla_id = plantilla.id if plantilla else None

        db.session.flush()

        if item.materias and cambio_plan:
            for sm in list(item.materias):
                db.session.delete(sm)
            db.session.flush()

        if plan and (creada or cambio_plan or not item.materias):
            for gm in PlanMateria.query.filter_by(plan_id=plan.id).all():
                horas = gm.horas_curso(item.grado_id)
                if horas <= 0:
                    continue
                db.session.add(SeccionMateria(
                    seccion_id=item.id,
                    materia_id=gm.materia_id,
                    horas_semanales=horas,
                    max_bloques_por_dia=gm.max_bloques_por_dia,
                    requiere_bloque_doble=gm.requiere_bloque_doble,
                ))

        try:
            db.session.commit()
            flash('Unidad académica guardada correctamente.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('Ya existe una sección con ese nombre en el curso.', 'error')
            return redirect(url_for('secciones'))

        if not item.materias:
            flash('La sección quedó sin materias: el plan no tiene materias '
                  'cargadas para este curso.', 'warning')

        total = sum(sm.horas_semanales for sm in item.materias)
        if item.plantilla and total > _clase_count(item.plantilla):
            flash(
                f'Atención: el plan suma {total} horas y la plantilla solo tiene '
                f'{_clase_count(item.plantilla)} bloques de clase.',
                'warning',
            )

        return redirect(url_for('secciones'))

    @app.route('/secciones/planificar', methods=['POST'])
    @login_required
    def secciones_planificar():
        """Asigna la misma planificación a varias secciones a la vez."""
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        anio = anio_activo(colegio.id)
        if not anio:
            flash('Activá un año lectivo antes de planificar.', 'warning')
            return redirect(url_for('anios'))

        ids = [parse_int(x) for x in request.form.getlist('seccion_ids')]
        ids = [x for x in ids if x]
        plan = db.session.get(PlanEstudio, parse_int(request.form.get('plan_id')))
        turno = db.session.get(Turno, parse_int(request.form.get('turno_id')))
        plantilla = db.session.get(PlantillaHorario,
                                   parse_int(request.form.get('plantilla_id')))
        aula = db.session.get(Aula, parse_int(request.form.get('aula_base_id')))

        if not ids:
            flash('Seleccioná al menos una sección.', 'warning')
            return redirect(url_for('secciones'))
        if not plan or not turno or not plantilla:
            flash('Elegí plan, turno y estructura para las seleccionadas.', 'warning')
            return redirect(url_for('secciones'))
        if (plan.colegio_id != colegio.id or turno.colegio_id != colegio.id
                or plantilla.colegio_id != colegio.id
                or plantilla.turno_id != turno.id):
            flash('Los datos elegidos no pertenecen al colegio o al turno.', 'error')
            return redirect(url_for('secciones'))

        secciones = Seccion.query.join(Grado).join(Nivel).filter(
            Seccion.id.in_(ids),
            Seccion.anio_lectivo_id == anio.id,
            Nivel.colegio_id == colegio.id,
        ).all()

        planificadas = 0
        omitidas = 0
        for seccion in secciones:
            if plan.nivel_id != seccion.grado.nivel_id:
                omitidas += 1
                continue
            con_celdas = HorarioCelda.query.filter_by(
                seccion_id=seccion.id).first()
            if con_celdas and seccion.plan_id != plan.id:
                omitidas += 1
                continue
            if plan not in seccion.grado.planes:
                db.session.add(PlanGrado(
                    plan_id=plan.id, grado_id=seccion.grado_id))
                db.session.flush()
            seccion.plan_id = plan.id
            seccion.especialidad_id = plan.especialidad_id
            seccion.turno_id = turno.id
            seccion.plantilla_id = plantilla.id
            seccion.aula_base_id = (
                aula.id if aula and colegio.usa_aulas else seccion.aula_base_id)
            db.session.flush()
            if not con_celdas:
                for sm in list(seccion.materias):
                    db.session.delete(sm)
                db.session.flush()
                for gm in PlanMateria.query.filter_by(
                        plan_id=plan.id).all():
                    horas = gm.horas_curso(seccion.grado_id)
                    if horas <= 0:
                        continue
                    db.session.add(SeccionMateria(
                        seccion_id=seccion.id, materia_id=gm.materia_id,
                        horas_semanales=horas,
                        max_bloques_por_dia=gm.max_bloques_por_dia,
                        requiere_bloque_doble=gm.requiere_bloque_doble,
                    ))
            planificadas += 1

        db.session.commit()
        flash(f'{planificadas} sección(es) planificadas.', 'success')
        if omitidas:
            flash(f'{omitidas} sección(es) no se pudieron planificar.', 'warning')
        grado_filtro = request.form.get('grado_filtro', type=int)
        return redirect(url_for('secciones', grado_id=grado_filtro))

    @app.route('/secciones/<int:seccion_id>/eliminar', methods=['POST'])
    @login_required
    def seccion_eliminar(seccion_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        item = _seccion(seccion_id, colegio)
        try:
            db.session.delete(item)
            db.session.commit()
            flash('Unidad académica eliminada.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se puede eliminar: la sección tiene horarios generados.', 'error')
        return redirect(url_for('secciones'))

    # ------------------------------------------------------------------
    # PLAN POR SECCIÓN
    # ------------------------------------------------------------------
    @app.route('/secciones/<int:seccion_id>/plan')
    @login_required
    def seccion_plan(seccion_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        seccion = _seccion(seccion_id, colegio)
        if not _planificada(seccion):
            flash('Planificá la sección antes de cargar sus materias.', 'warning')
            return redirect(url_for('secciones', editar=seccion.id))

        edit = None
        sm_id = request.args.get('editar', type=int)
        if sm_id:
            edit = db.session.get(SeccionMateria, sm_id)
            if edit and edit.seccion_id != seccion.id:
                edit = None

        return render_template('schedule/seccion_plan.html',
                               **_seccion_plan_ctx(seccion, edit=edit))

    @app.route('/secciones/<int:seccion_id>/plan/guardar', methods=['POST'])
    @login_required
    def seccion_plan_guardar(seccion_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        seccion = _seccion(seccion_id, colegio)
        if not _planificada(seccion):
            flash('Planificá la sección antes de cargar sus materias.', 'warning')
            return redirect(url_for('secciones', editar=seccion.id))

        sm_id = request.form.get('sm_id', type=int)
        edit = db.session.get(SeccionMateria, sm_id) if sm_id else None
        if edit and edit.seccion_id != seccion.id:
            edit = None

        materia_id = parse_int(request.form.get('materia_id'))
        materia = db.session.get(Materia, materia_id) if materia_id else None
        if materia and materia.colegio_id != colegio.id:
            materia = None
        if edit is not None:
            materia = edit.materia

        horas = parse_int(request.form.get('horas_semanales'))
        max_dia = parse_int(request.form.get('max_bloques_por_dia'), 2) or 2
        doble = request.form.get('requiere_bloque_doble') == 'on'
        profesor_id = parse_int(request.form.get('profesor_id'))
        profesor = db.session.get(Profesor, profesor_id) if profesor_id else None
        if profesor and profesor.colegio_id != colegio.id:
            profesor = None
        fijado = request.form.get('profesor_fijado') == 'on'
        aula_id = parse_int(request.form.get('aula_requerida_id'))
        aula = db.session.get(Aula, aula_id) if aula_id else None
        if aula and aula.colegio_id != colegio.id:
            aula = None

        errors = []
        if not materia:
            errors.append('Seleccioná una materia válida.')
        elif materia.nivel_id != seccion.grado.nivel_id:
            errors.append('La materia pertenece a otro nivel.')
        elif materia.especialidades and (
                not seccion.especialidad or
                seccion.especialidad not in materia.especialidades):
            errors.append('La materia no pertenece a la especialidad de la sección.')
        if horas is None or horas < 1:
            errors.append('Cargá las horas semanales de la materia.')
        if max_dia < 1:
            errors.append('El máximo por día debe ser mayor a cero.')
        if fijado and not profesor:
            errors.append('Para fijar un profesor tenés que seleccionarlo.')
        if profesor and materia and materia not in profesor.materias:
            errors.append('El profesor seleccionado no tiene habilitada esa materia.')
        if (profesor and materia and materia.especialidades and
                seccion.especialidad and
                seccion.especialidad not in profesor.especialidades):
            errors.append(
                'El profesor seleccionado no tiene la especialidad de la materia.'
            )
        if (materia and materia.area and materia.area.horas_max_semana
                and horas is not None and horas >= 1):
            area = materia.area
            total_area = 0
            for sm in SeccionMateria.query.filter_by(seccion_id=seccion.id).all():
                if edit is not None and sm.id == edit.id:
                    continue
                if sm.materia.area_id == area.id:
                    total_area += sm.horas_semanales
            if total_area + horas > area.horas_max_semana:
                errors.append(
                    f'El área {area.nombre} quedaría con '
                    f'{total_area + horas} h y su máximo es '
                    f'{area.horas_max_semana} h.'
                )
        if edit is None and materia and SeccionMateria.query.filter_by(
                seccion_id=seccion.id, materia_id=materia.id).first():
            errors.append('Esa materia ya está en el plan de la sección.')

        if errors:
            return render_template('schedule/seccion_plan.html',
                                   **_seccion_plan_ctx(seccion, edit=edit,
                                                       form=request.form,
                                                       errors=errors))

        es_nuevo = edit is None
        if es_nuevo:
            edit = SeccionMateria(seccion_id=seccion.id, materia_id=materia.id)
            db.session.add(edit)

        edit.horas_semanales = horas
        edit.max_bloques_por_dia = max_dia
        edit.requiere_bloque_doble = doble
        edit.profesor_id = profesor.id if profesor else None
        edit.profesor_fijado = bool(fijado and profesor)
        edit.aula_requerida_id = aula.id if aula else None

        try:
            db.session.commit()
            flash('Plan de la sección actualizado.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar la materia en el plan.', 'error')
            return redirect(url_for('seccion_plan', seccion_id=seccion.id))

        ctx = _seccion_plan_ctx(seccion)
        if ctx['total_horas'] > ctx['disponible']:
            flash(
                f'Atención: el plan suma {ctx["total_horas"]} horas y la plantilla '
                f'tiene {ctx["disponible"]} bloques de clase.',
                'warning',
            )

        return redirect(url_for('seccion_plan', seccion_id=seccion.id))

    @app.route('/secciones/<int:seccion_id>/plan/<int:sm_id>/eliminar',
               methods=['POST'])
    @login_required
    def seccion_plan_eliminar(seccion_id, sm_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        seccion = _seccion(seccion_id, colegio)
        if not _planificada(seccion):
            flash('Planificá la sección antes de quitar materias.', 'warning')
            return redirect(url_for('secciones', editar=seccion.id))
        item = db.session.get(SeccionMateria, sm_id)
        if not item or item.seccion_id != seccion.id:
            abort(404)

        try:
            db.session.delete(item)
            db.session.commit()
            flash('Materia quitada del plan.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se puede quitar: la materia tiene clases asignadas.', 'error')
        return redirect(url_for('seccion_plan', seccion_id=seccion.id))

    @app.route('/secciones/<int:seccion_id>/plan/sincronizar', methods=['POST'])
    @login_required
    def seccion_plan_sincronizar(seccion_id):
        colegio = _colegio()
        if not colegio:
            return redirect(url_for('dashboard'))
        seccion = _seccion(seccion_id, colegio)
        if not _planificada(seccion):
            flash('Planificá la sección antes de sincronizar.', 'warning')
            return redirect(url_for('secciones', editar=seccion.id))

        plan = seccion.plan
        if (plan and plan.especialidad_id and seccion.grado.especialidad_id
                and plan.especialidad_id != seccion.grado.especialidad_id):
            flash(
                f'El plan {plan.nombre} no corresponde a la especialidad del '
                f'curso {seccion.etiqueta}. Elegí un plan de la misma '
                f'especialidad.', 'error')
            return redirect(url_for('secciones', editar=seccion.id))

        creados = actualizados = 0
        for gm in PlanMateria.query.filter_by(
                plan_id=seccion.plan_id).all():
            sm = SeccionMateria.query.filter_by(
                seccion_id=seccion.id, materia_id=gm.materia_id
            ).first()
            if sm:
                horas = gm.horas_curso(seccion.grado_id)
                if horas <= 0:
                    db.session.delete(sm)
                else:
                    sm.horas_semanales = horas
                    sm.max_bloques_por_dia = gm.max_bloques_por_dia
                    sm.requiere_bloque_doble = gm.requiere_bloque_doble
                actualizados += 1
            else:
                horas = gm.horas_curso(seccion.grado_id)
                if horas <= 0:
                    continue
                db.session.add(SeccionMateria(
                    seccion_id=seccion.id,
                    materia_id=gm.materia_id,
                    horas_semanales=horas,
                    max_bloques_por_dia=gm.max_bloques_por_dia,
                    requiere_bloque_doble=gm.requiere_bloque_doble,
                ))
                creados += 1

        db.session.commit()
        flash(f'Plan sincronizado: {creados} nueva(s), {actualizados} actualizada(s).',
              'success')

        ctx = _seccion_plan_ctx(seccion)
        if ctx['total_horas'] > ctx['disponible']:
            flash(
                f'Atención: el plan suma {ctx["total_horas"]} horas y la plantilla '
                f'tiene {ctx["disponible"]} bloques de clase.',
                'warning',
            )

        return redirect(url_for('seccion_plan', seccion_id=seccion.id))
