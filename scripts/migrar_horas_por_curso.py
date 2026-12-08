#!/usr/bin/env python3
"""Migra plan_materia.horas_semanales a horas_por_curso (JSONB).

Antes:
    plan_materia(plan_id, materia_id, horas_semanales, ...)

Después:
    plan_materia(plan_id, materia_id, horas_por_curso, ...)
    horas_por_curso = {"<grado_id>": horas, ...}

Cada hora actual se copia a todos los cursos asociados al plan.
El campo horas_semanales se elimina al final.

Uso:
    python scripts/migrar_horas_por_curso.py            # solo reporte
    python scripts/migrar_horas_por_curso.py --apply    # migrar
"""
import argparse
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env', override=True)


def conectar(dbname):
    return psycopg2.connect(
        dbname=dbname,
        user=os.getenv('DB_USER', 'postgres'),
        password=os.getenv('DB_PASS', ''),
        host=os.getenv('DB_HOST', 'localhost'),
        port=os.getenv('DB_PORT', '5432'),
    )


def columnas(cur, tabla):
    cur.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema = 'public' AND table_name = %s""",
        (tabla,),
    )
    return {f[0] for f in cur.fetchall()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--db-name', default=os.getenv('DB_NAME', 'chronos_db'))
    args = parser.parse_args()

    conn = conectar(args.db_name)
    conn.autocommit = False
    cur = conn.cursor()
    cols = columnas(cur, 'plan_materia')

    print(f'Base: {args.db_name}')
    print(f'Columnas actuales: {sorted(cols)}')

    if 'horas_semanales' not in cols:
        print('No existe horas_semanales. Migración ya aplicada.')
        return 0
    if 'horas_por_curso' not in cols:
        cur.execute(
            "ALTER TABLE plan_materia "
            "ADD COLUMN horas_por_curso jsonb NOT NULL DEFAULT '{}'::jsonb")
        print('+ Columna horas_por_curso agregada.')

    cur.execute("SELECT count(*) FROM plan_materia")
    total = cur.fetchone()[0]

    if not args.apply:
        print(f'Filas a migrar: {total}')
        print('Modo reporte. Usá --apply para ejecutar.')
        conn.rollback()
        return 0

    cur.execute(
        """UPDATE plan_materia pm
           SET horas_por_curso = COALESCE((
               SELECT jsonb_object_agg(pg.grado_id::text, pm.horas_semanales)
               FROM plan_grado pg
               WHERE pg.plan_id = pm.plan_id
           ), '{}'::jsonb)""")
    print(f'Filas actualizadas: {cur.rowcount}')

    cur.execute('ALTER TABLE plan_materia DROP COLUMN horas_semanales')
    print('- Columna horas_semanales eliminada.')

    cur.execute("SELECT count(*) FROM plan_materia")
    if cur.fetchone()[0] != total:
        conn.rollback()
        raise SystemExit('Validación falló: cambió la cantidad de filas.')

    conn.commit()
    print('Migración completada.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
