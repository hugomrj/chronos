from app.extensions import db
from app.models.base import BaseModel


class Seccion(BaseModel):
    __tablename__ = 'seccion'
    __table_args__ = (
        db.CheckConstraint("nombre IS NULL OR btrim(nombre) <> ''",
                           name='ck_seccion_nombre'),
        db.Index('uq_seccion_unica', 'anio_lectivo_id', 'grado_id',
                 unique=True, postgresql_where=db.text('nombre IS NULL')),
        db.Index('uq_seccion_nombre', 'anio_lectivo_id', 'grado_id', 'nombre',
                 unique=True, postgresql_where=db.text('nombre IS NOT NULL')),
    )

    anio_lectivo_id = db.Column(db.Integer, db.ForeignKey('anio_lectivo.id'), nullable=False)
    grado_id = db.Column(db.Integer, db.ForeignKey('grado.id'), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey('plan_estudio.id'))
    especialidad_id = db.Column(db.Integer, db.ForeignKey('especialidad.id'))
    turno_id = db.Column(db.Integer, db.ForeignKey('turno.id'))
    nombre = db.Column(db.Text)
    aula_base_id = db.Column(db.Integer, db.ForeignKey('aula.id'))
    plantilla_id = db.Column(db.Integer, db.ForeignKey('plantilla_horario.id'))

    anio_lectivo = db.relationship('AnioLectivo', back_populates='secciones')
    grado = db.relationship('Grado', backref='secciones')
    plan = db.relationship('PlanEstudio', backref='secciones')
    especialidad = db.relationship('Especialidad', backref='secciones')
    turno = db.relationship('Turno', backref='secciones')
    aula_base = db.relationship('Aula', foreign_keys=[aula_base_id], backref='secciones_base')
    plantilla = db.relationship('PlantillaHorario', backref='secciones')
    materias = db.relationship(
        'SeccionMateria', back_populates='seccion',
        cascade='all, delete-orphan'
    )

    @property
    def etiqueta(self):
        """Curso cuando no tiene división, o curso + división."""
        if not self.nombre:
            return self.grado.nombre
        return f'{self.grado.nombre} · {self.nombre}'

    def __repr__(self):
        return f'<Seccion {self.nombre}>'


class PlanMateria(db.Model):
    __tablename__ = 'plan_materia'

    plan_id = db.Column(db.Integer,
                        db.ForeignKey('plan_estudio.id', ondelete='CASCADE'),
                        primary_key=True)
    grado_id = db.Column(db.Integer, db.ForeignKey('grado.id'), primary_key=True)
    materia_id = db.Column(db.Integer, db.ForeignKey('materia.id'), primary_key=True)
    horas_semanales = db.Column(db.Integer, nullable=False)
    max_bloques_por_dia = db.Column(db.Integer, nullable=False, default=2,
                                    server_default='2')
    requiere_bloque_doble = db.Column(db.Boolean, nullable=False, default=False,
                                      server_default='false')
    tipo_plan = db.Column(db.Text, nullable=False, default='comun',
                          server_default='comun')

    plan = db.relationship('PlanEstudio', backref='materias_plan')
    grado = db.relationship('Grado', back_populates='plan_materias')
    materia = db.relationship('Materia', backref='plan_materias')

    __table_args__ = (
        db.CheckConstraint("tipo_plan IN ('comun','especifico','optativo')",
                           name='ck_plan_materia_tipo_plan'),
    )


class SeccionMateria(BaseModel):
    __tablename__ = 'seccion_materia'
    __table_args__ = (
        db.UniqueConstraint('seccion_id', 'materia_id', name='uq_seccion_materia'),
        db.CheckConstraint('horas_semanales > 0', name='ck_seccion_materia_horas'),
        db.CheckConstraint('max_bloques_por_dia > 0',
                           name='ck_seccion_materia_max_dia'),
        db.CheckConstraint('NOT profesor_fijado OR profesor_id IS NOT NULL',
                           name='ck_seccion_materia_profesor_fijado'),
    )

    seccion_id = db.Column(db.Integer, db.ForeignKey('seccion.id', ondelete='CASCADE'),
                           nullable=False)
    materia_id = db.Column(db.Integer, db.ForeignKey('materia.id'), nullable=False)
    horas_semanales = db.Column(db.Integer, nullable=False)
    max_bloques_por_dia = db.Column(db.Integer, nullable=False, default=2,
                                    server_default='2')
    requiere_bloque_doble = db.Column(db.Boolean, nullable=False, default=False,
                                      server_default='false')
    profesor_id = db.Column(db.Integer, db.ForeignKey('profesor.id'))
    profesor_fijado = db.Column(db.Boolean, nullable=False, default=False,
                                server_default='false')
    aula_requerida_id = db.Column(db.Integer, db.ForeignKey('aula.id'))

    seccion = db.relationship('Seccion', back_populates='materias')
    materia = db.relationship('Materia', backref='seccion_materias')
    profesor = db.relationship('Profesor', foreign_keys=[profesor_id],
                               backref='seccion_materias')
    aula_requerida = db.relationship('Aula', foreign_keys=[aula_requerida_id])
