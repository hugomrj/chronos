#!/usr/bin/env python3
"""Carga materias de prueba en los planes BATAN y BATIN.

No cambia el esquema. Solo agrega filas faltantes en plan_materia.

Uso:
    python scripts/cargar_planes_prueba.py --dry-run
    python scripts/cargar_planes_prueba.py
    python scripts/cargar_planes_prueba.py --horas 1 --sync
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.extensions import db
from app.factory import create_app
from app.models import Colegio, Materia, PlanEstudio, PlanMateria, Seccion, SeccionMateria


def main():
    parser = argparse.ArgumentParser(
        description='Carga materias de prueba en planes BATAN/BATIN.')
    parser.add_argument('--horas', type=int, default=1,
                        help='Horas semanales por defecto (default: 1).')
    parser.add_argument('--sync', action='store_true',
                        help='Copiar las materias del plan a sus secciones.')
    parser.add_argument('--dry-run', action='store_true',
                        help='Mostrar qué haría sin guardar.')
    args = parser.parse_args()

    if args.horas < 1:
        raise SystemExit('--horas debe ser mayor a cero.')

    app = create_app()
    with app.app_context():
        colegio = Colegio.query.first()
        if colegio is None:
            raise SystemExit('No hay colegio creado.')

        planes = PlanEstudio.query.filter(
            PlanEstudio.colegio_id == colegio.id,
            PlanEstudio.nombre.in_(['BATAN', 'BATIN']),
        ).order_by(PlanEstudio.nombre).all()
        if not planes:
            raise SystemExit('No existen los planes BATAN ni BATIN.')

        total_nuevas = 0
        for plan in planes:
            existentes = {
                pm.materia_id for pm in PlanMateria.query.filter_by(
                    plan_id=plan.id).all()
            }
            materias = Materia.query.filter_by(
                colegio_id=colegio.id, nivel_id=plan.nivel_id
            ).order_by(Materia.nombre).all()
            disponibles = [
                m for m in materias
                if m.id not in existentes
                and (plan.especialidad is None
                     or not m.especialidades
                     or plan.especialidad in m.especialidades)
            ]
            print(f'\nPlan {plan.nombre} ({plan.nivel.nombre})')
            print(f'  materias actuales: {len(existentes)}')
            print(f'  materias a agregar: {len(disponibles)}')
            for materia in disponibles:
                print(f'    + {materia.nombre} ({args.horas} h)')
                if not args.dry_run:
                    db.session.add(PlanMateria(
                        plan_id=plan.id,
                        materia_id=materia.id,
                        horas_por_curso={
                            str(g.id): args.horas for g in plan.grados
                        },
                        max_bloques_por_dia=2,
                        requiere_bloque_doble=False,
                    ))
            total_nuevas += len(disponibles)

            if args.sync:
                for seccion in Seccion.query.filter_by(plan_id=plan.id).all():
                    actuales = {sm.materia_id for sm in seccion.materias}
                    for materia in disponibles:
                        if materia.id in actuales:
                            continue
                        if not args.dry_run:
                            db.session.add(SeccionMateria(
                                seccion_id=seccion.id,
                                materia_id=materia.id,
                                horas_semanales=args.horas,
                                max_bloques_por_dia=2,
                                requiere_bloque_doble=False,
                            ))
                    print(f'    sección {seccion.etiqueta}: sincronizada')

        if not args.dry_run:
            db.session.commit()
        print(f'\nTotal de materias nuevas: {total_nuevas}')
        print('Listo.' if not args.dry_run else 'Dry run: no se guardó nada.')


if __name__ == '__main__':
    main()
