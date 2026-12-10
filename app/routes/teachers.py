from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Especialidad, Materia, Profesor, ProfesorDisponibilidad, ProfesorHorasAnio,
    ProfesorMateriaSeccion, Seccion, SeccionMateria,
)
from app.utils.helpers import (
    DIAS_SEMANA, POR_PAGINA, parse_int, parse_time,
)
from app.utils.colegio import anio_activo, colegio_actual



def register_teachers_routes(app):
    """CRUD de profesores y su disponibilidad horaria."""

    def _pagina_profesores(colegio, texto, materia_id=None):
        consulta = Profesor.query.filter_by(colegio_id=colegio.id)
        if materia_id:
            consulta = consulta.filter(Profesor.materias.any(
                Materia.id == materia_id))
        if texto:
            patron = f'%{texto.strip()}%'
            consulta = consulta.filter(db.or_(
                Profesor.nombre.ilike(patron),
                Profesor.documento.ilike(patron),
                Profesor.materias.any(Materia.nombre.ilike(patron)),
                Profesor.especialidades.any(
                    Especialidad.nombre.ilike(patron)),
            ))
        return consulta.order_by(Profesor.nombre).paginate(
            page=request.args.get('pagina', 1, type=int),
            per_page=POR_PAGINA, error_out=False)

    def _ctx_profesores(colegio, edit=None, form=None, errors=None, seleccionadas=None):
        anio = anio_activo(colegio.id)
        secciones_anio = []
        if anio:
            secciones_anio = Seccion.query.filter_by(anio_lectivo_id=anio.id) \
                                          .join(Seccion.grado) \
                                          .order_by(Seccion.grado_id, Seccion.nombre).all()

        materias = Materia.query.filter_by(colegio_id=colegio.id) \
                                 .join(Materia.nivel) \
                                 .order_by(Materia.nivel_id, Materia.nombre).all()
        por_nivel = {}
        for materia in materias:
            por_nivel.setdefault(materia.nivel, []).append(materia)
        return dict(
            crumb='Profesores',
            items=None,
            pagina=_pagina_profesores(
                colegio, request.args.get('q'),
                request.args.get('materia_id', type=int)),
            filtro=request.args.get('q') or '',
            materia_filtro=(
                db.session.get(Materia, request.args.get('materia_id', type=int))
                if request.args.get('materia_id', type=int) else None
            ),
            materias=materias,
            materias_por_nivel=por_nivel,
            especialidades=Especialidad.query.filter_by(
                colegio_id=colegio.id, activa=True
            ).order_by(Especialidad.nombre).all(),
            especialidades_sel=(set(edit.especialidades) if edit else set()),
            materia_nombres={str(m.id): m.nombre for m in materias},
            secciones_info=[
                {
                    'id': sec.id,
                    'etiqueta': sec.etiqueta,
                    'nivel': sec.grado.nivel.nombre,
                    'especialidad': (
                        (sec.especialidad or sec.grado.especialidad
                         or (sec.plan.especialidad if sec.plan else None)).nombre
                        if (sec.especialidad or sec.grado.especialidad
                            or (sec.plan and sec.plan.especialidad))
                        else ''),
                    'turno': sec.turno.nombre if sec.turno else '',
                }
                for sec in secciones_anio
            ],
            secciones=secciones_anio,
            restricciones=({
                (f.materia_id, f.seccion_id) for f in edit.materia_secciones
            } if edit else set()),
            edit=edit,
            form=form or {},
            errors=errors or [],
            seleccionadas=seleccionadas if seleccionadas is not None else set(),
        )

    def _ctx_disponibilidad(colegio, profesor_id=None, form=None, errors=None):
        profesores = Profesor.query.filter_by(colegio_id=colegio.id) \
                                   .order_by(Profesor.nombre).all()
        selected = None
        if profesor_id:
            selected = db.session.get(Profesor, profesor_id)
            if selected and selected.colegio_id != colegio.id:
                selected = None
        if selected is None and profesores:
            selected = profesores[0]

        por_dia = {dia: [] for dia in DIAS_SEMANA}
        if selected:
            for b in sorted(selected.disponibilidad,
                            key=lambda b: (b.dia_semana, b.hora_desde)):
                por_dia.setdefault(b.dia_semana, []).append(b)

        return dict(
            crumb='Disponibilidad',
            profesores=profesores,
            selected=selected,
            por_dia=por_dia,
            dias=DIAS_SEMANA,
            form=form or {},
            errors=errors or [],
        )

    def _carga_anual(colegio_id, profesor_id, excluir_sm=None):
        anio = anio_activo(colegio_id)
        if not anio:
            return 0
        consulta = SeccionMateria.query.join(Seccion).filter(
            Seccion.anio_lectivo_id == anio.id,
            SeccionMateria.profesor_id == profesor_id,
        )
        if excluir_sm:
            consulta = consulta.filter(SeccionMateria.id != excluir_sm)
        return sum(sm.horas_semanales for sm in consulta.all())

    # ------------------------------------------------------------------
    # PROFESORES
    # ------------------------------------------------------------------
    @app.route('/profesores')
    @login_required
    def profesores():
        colegio = colegio_actual()
        if not colegio:
            flash('Primero creá un colegio para continuar.', 'warning')
            return redirect(url_for('dashboard'))

        edit = None
        edit_id = request.args.get('editar', type=int)
        if edit_id:
            edit = db.session.get(Profesor, edit_id)
            if edit and edit.colegio_id != colegio.id:
                edit = None

        seleccionadas = {str(m.id) for m in edit.materias} if edit else set()
        return render_template('teachers/profesores.html',
                               **_ctx_profesores(colegio, edit=edit,
                                                 seleccionadas=seleccionadas))

    @app.route('/materias/<int:materia_id>/profesores')
    @login_required
    def materia_profesores(materia_id):
        """Docentes que dictan una materia, en una pantalla propia."""
        colegio = colegio_actual()
        if not colegio:
            return redirect(url_for('dashboard'))
        materia = db.session.get(Materia, materia_id)
        if materia is None or materia.colegio_id != colegio.id:
            abort(404)
        items = Profesor.query.filter_by(colegio_id=colegio.id) \
                              .filter(Profesor.materias.any(Materia.id == materia.id)) \
                              .order_by(Profesor.nombre).all()
        return render_template(
            'teachers/materia_profesores.html',
            crumb=f'Profesores · {materia.nombre}',
            materia=materia, items=items,
        )

    @app.route('/profesores/guardar', methods=['POST'])
    @login_required
    def profesor_guardar():
        colegio = colegio_actual()
        if not colegio:
            flash('Primero creá un colegio para continuar.', 'warning')
            return redirect(url_for('dashboard'))

        item_id = request.form.get('id', type=int)
        item = db.session.get(Profesor, item_id) if item_id else None
        if item and item.colegio_id != colegio.id:
            item = None

        nombre = (request.form.get('nombre') or '').strip()
        documento = (request.form.get('documento') or '').strip() or None
        contacto = (request.form.get('contacto') or '').strip() or None
        if documento in ('None', 'none'):
            documento = None
        if contacto in ('None', 'none'):
            contacto = None
        h_max = parse_int(request.form.get('horas_max_semana')) if request.form.get('horas_max_semana') else None
        activo = request.form.get('activo') == 'on'

        especialidades_ids = request.form.getlist('especialidades')
        especialidades = []
        if especialidades_ids:
            especialidades = Especialidad.query.filter(
                Especialidad.id.in_([int(x) for x in especialidades_ids if x.isdigit()]),
                Especialidad.colegio_id == colegio.id,
            ).all()

        anio_actual = anio_activo(colegio.id)

        materias_ids = request.form.getlist('materias')
        materias = []
        if materias_ids:
            materias = Materia.query.filter(
                Materia.id.in_([int(x) for x in materias_ids if x.isdigit()]),
                Materia.colegio_id == colegio.id,
            ).all()

        # Restricción por par (materia, sección): solo si el profesor la tiene marcada.
        secciones_por_materia = {}
        for valor in request.form.getlist('materia_seccion'):
            if '-' not in valor:
                continue
            mid, sid = valor.split('-', 1)
            if mid.isdigit() and sid.isdigit():
                secciones_por_materia.setdefault(int(mid), set()).add(int(sid))
        # Sin filas = puede en todas las secciones. Con filas = solo en esas.
        # Si no marcó ninguna para una materia, no hay restricción.
        errors = []
        if not nombre:
            errors.append('El nombre del profesor es obligatorio.')
        if h_max is not None and h_max < 0:
            errors.append('Las horas semanales no pueden ser negativas.')
        if item is not None and h_max is not None:
            carga_actual = _carga_anual(colegio.id, item.id)
            if carga_actual > h_max:
                errors.append(
                    f'La carga actual del profesor es de {carga_actual} h y '
                    f'no puede bajar su máximo semanal a {h_max} h.'
                )

        if errors:
            return render_template(
                'teachers/profesores.html',
                **_ctx_profesores(colegio, edit=item, form=request.form,
                                  errors=errors,
                                  seleccionadas=set(request.form.getlist('materias'))),
            )

        if item is None:
            item = Profesor(colegio_id=colegio.id)
            db.session.add(item)

        item.nombre = nombre
        item.documento = documento
        item.contacto = contacto
        item.horas_max_semana = h_max
        item.activo = activo
        item.materias = materias
        item.especialidades = especialidades

        # Secciones permitidas por materia (vacío = todas).
        deseadas = {
            (mid, sid) for mid, sids in secciones_por_materia.items()
            for sid in sids
        }
        actuales = {(f.materia_id, f.seccion_id) for f in item.materia_secciones}
        for par in actuales - deseadas:
            fila = ProfesorMateriaSeccion.query.filter_by(
                profesor_id=item.id, materia_id=par[0], seccion_id=par[1]).first()
            if fila is not None:
                db.session.delete(fila)
        for par in deseadas - actuales:
            db.session.add(ProfesorMateriaSeccion(
                profesor_id=item.id, materia_id=par[0], seccion_id=par[1]))

        anio = anio_activo(colegio.id)
        if anio and h_max is not None:
            registro = next(
                (h for h in item.horas_anio if h.anio_lectivo_id == anio.id),
                None,
            )
            if registro is None:
                item.horas_anio.append(ProfesorHorasAnio(
                    anio_lectivo_id=anio.id, horas_max_semana=h_max,
                ))
            else:
                registro.horas_max_semana = h_max

        try:
            db.session.commit()
            flash('Profesor guardado correctamente.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar. Revisá el documento duplicado.', 'error')

        return redirect(url_for('profesores'))

    @app.route('/profesores/<int:item_id>/eliminar', methods=['POST'])
    @login_required
    def profesor_eliminar(item_id):
        item = db.get_or_404(Profesor, item_id)
        try:
            db.session.delete(item)
            db.session.commit()
            flash('Profesor eliminado.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se puede eliminar: el profesor tiene asignaciones en horarios.', 'error')
        return redirect(url_for('profesores'))

    # ------------------------------------------------------------------
    # DISPONIBILIDAD
    # ------------------------------------------------------------------
    @app.route('/disponibilidad')
    @login_required
    def disponibilidad():
        colegio = colegio_actual()
        if not colegio:
            flash('Primero creá un colegio para continuar.', 'warning')
            return redirect(url_for('dashboard'))

        profesor_id = request.args.get('profesor_id', type=int)
        return render_template('teachers/disponibilidad.html',
                               **_ctx_disponibilidad(colegio, profesor_id=profesor_id))

    @app.route('/disponibilidad/guardar', methods=['POST'])
    @login_required
    def disponibilidad_guardar():
        colegio = colegio_actual()
        if not colegio:
            flash('Primero creá un colegio para continuar.', 'warning')
            return redirect(url_for('dashboard'))

        profesor_id = request.form.get('profesor_id', type=int)
        profesor = db.session.get(Profesor, profesor_id) if profesor_id else None
        if not profesor or profesor.colegio_id != colegio.id:
            flash('Seleccioná un profesor válido.', 'error')
            return redirect(url_for('disponibilidad'))

        dia_raw = (request.form.get('dia_semana') or '').strip()
        dias = []
        if '-' in dia_raw:
            partes = dia_raw.split('-', 1)
            if all(p.isdigit() for p in partes):
                desde_dia, hasta_dia = int(partes[0]), int(partes[1])
                dias = list(range(desde_dia, hasta_dia + 1))
        else:
            dia_unico = parse_int(dia_raw)
            if dia_unico:
                dias = [dia_unico]
        dias = [d for d in dias if d in DIAS_SEMANA]

        desde = parse_time(request.form.get('hora_desde'))
        hasta = parse_time(request.form.get('hora_hasta'))
        tipo = request.form.get('tipo') or 'disponible'
        motivo = (request.form.get('motivo') or '').strip() or None

        errors = []
        if not dias:
            errors.append('Seleccioná un día o un rango válido.')
        if not desde or not hasta:
            errors.append('Completá la hora de inicio y de fin.')
        elif hasta <= desde:
            errors.append('La hora de fin debe ser posterior a la de inicio.')
        if tipo not in ('disponible', 'no_disponible'):
            errors.append('El tipo de franja no es válido.')

        if not errors:
            for dia in dias:
                conflicto = ProfesorDisponibilidad.query.filter(
                    ProfesorDisponibilidad.profesor_id == profesor.id,
                    ProfesorDisponibilidad.dia_semana == dia,
                    ProfesorDisponibilidad.hora_desde < hasta,
                    ProfesorDisponibilidad.hora_hasta > desde,
                ).first()
                if conflicto:
                    errors.append(
                        f'{DIAS_SEMANA[dia]} se solapa con otra franja '
                        f'({conflicto.hora_desde.strftime("%H:%M")}–'
                        f'{conflicto.hora_hasta.strftime("%H:%M")}).'
                    )

        if errors:
            return render_template(
                'teachers/disponibilidad.html',
                **_ctx_disponibilidad(colegio, profesor_id=profesor.id,
                                      form=request.form, errors=errors),
            )

        for dia in dias:
            db.session.add(ProfesorDisponibilidad(
                profesor_id=profesor.id,
                dia_semana=dia,
                hora_desde=desde,
                hora_hasta=hasta,
                tipo=tipo,
                motivo=motivo,
            ))
        db.session.commit()
        flash(f'{len(dias)} franja(s) de disponibilidad agregada(s).', 'success')
        return redirect(url_for('disponibilidad', profesor_id=profesor.id))

    @app.route('/disponibilidad/<int:item_id>/eliminar', methods=['POST'])
    @login_required
    def disponibilidad_eliminar(item_id):
        bloque = db.get_or_404(ProfesorDisponibilidad, item_id)
        profesor_id = bloque.profesor_id
        try:
            db.session.delete(bloque)
            db.session.commit()
            flash('Franja eliminada.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo eliminar la franja.', 'error')
        return redirect(url_for('disponibilidad', profesor_id=profesor_id))
