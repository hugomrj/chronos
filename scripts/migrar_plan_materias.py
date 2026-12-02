#!/usr/bin/env python3
"""Migra ``plan_materia`` de "materias por curso" a "materias por plan".

Antes:
    plan_materia(plan_id, grado_id, materia_id, horas_semanales, ...)

Después:
    plan_materia(plan_id, materia_id, horas_semanales, ...)

Reglas:
  * El plan define las materias y horas.
  * Todos los cursos del plan (plan_grado) las heredan.
  * Si una misma materia aparece en varios cursos con horas/máx/doble
    distintos, el script aborta y muestra el conflicto.
  * La tabla anterior queda como ``plan_materia_por_curso`` para rollback.
  * Las secciones con plan asignado se sincronizan desde el plan.

Uso:
    python scripts/migrar_plan_materias.py                 # solo reporte
    python scripts/migrar_plan_materias.py --apply         # migra
    python scripts/migrar_plan_materias.py --apply --db-name otra_base

Opciones:
    --apply               Ejecuta la migración (sin esto solo reporta).
    --db-name NOMBRE      Base destino (por defecto DB_NAME del .env).
    --sin-backup          No genera dump previo (no recomendado).
    --sin-sync-secciones  No toca seccion_materia.

Antes de ejecutar en producción:
  1. Parar la aplicación o ponerla en mantenimiento.
  2. Hacer backup.
  3. Ejecutar este script.
  4. Desplegar el código/UI que ya no usa plan_materia.grado_id.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / '.env'
BACKUPS_DIR = BASE_DIR / 'backups'


def cargar_config():
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return {
        'user': os.getenv('DB_USER', 'postgres'),
        'password': os.getenv('DB_PASS', ''),
        'host': os.getenv('DB_HOST', 'localhost'),
        'port': os.getenv('DB_PORT', '5432'),
        'name': os.getenv('DB_NAME', 'chronos_db'),
    }


def conectar(cfg, dbname):
    return psycopg2.connect(
        dbname=dbname,
        user=cfg['user'],
        password=cfg['password'],
        host=cfg['host'],
        port=cfg['port'],
    )


def columnas(cur, tabla):
    cur.execute(
        """SELECT column_name
           FROM information_schema.columns
           WHERE table_schema = 'public' AND table_name = %s""",
        (tabla,),
    )
    return {fila[0] for fila in cur.fetchall()}


def tabla_existe(cur, tabla):
    cur.execute(
        """SELECT 1 FROM information_schema.tables
           WHERE table_schema = 'public' AND table_name = %s""",
        (tabla,),
    )
    return cur.fetchone() is not None


def leer_filas(cur):
    cur.execute(
        """SELECT pm.plan_id, p.nombre AS plan_nombre,
                  pm.grado_id, g.nombre AS grado_nombre,
                  pm.materia_id, m.nombre AS materia_nombre,
                  pm.horas_semanales, pm.max_bloques_por_dia,
                  pm.requiere_bloque_doble
           FROM plan_materia pm
           JOIN plan_estudio p ON p.id = pm.plan_id
           JOIN grado g ON g.id = pm.grado_id
           JOIN materia m ON m.id = pm.materia_id
           ORDER BY pm.plan_id, pm.materia_id, pm.grado_id"""
    )
    return cur.fetchall()


def analizar(cur):
    filas = leer_filas(cur)
    por_plan_materia = defaultdict(dict)
    por_plan = defaultdict(lambda: defaultdict(int))
    por_grado = defaultdict(lambda: defaultdict(int))
    nombres = {}

    for (plan_id, plan_nombre, grado_id, grado_nombre, materia_id,
         materia_nombre, horas, max_dia, doble) in filas:
        clave = (plan_id, materia_id)
        por_plan_materia[clave][grado_id] = (horas, max_dia, doble)
        por_plan[plan_id][materia_id] = (materia_nombre, horas, max_dia, doble)
        por_grado[plan_id][grado_id] = grado_nombre
        nombres[(plan_id, materia_id)] = materia_nombre

    conflictos = []
    for (plan_id, materia_id), valores_por_grado in por_plan_materia.items():
        valores = set(valores_por_grado.values())
        if len(valores) > 1:
            detalle = ', '.join(
                f'{por_grado[plan_id].get(gid, gid)}: '
                f'{v[0]} h / máx {v[1]} / doble={v[2]}'
                for gid, v in sorted(valores_por_grado.items())
            )
            conflictos.append(
                f'Plan {plan_id} · {nombres[(plan_id, materia_id)]}: {detalle}'
            )

    # Cursos del plan y cuántos tienen materias cargadas.
    cur.execute(
        """SELECT p.id, p.nombre, g.id, g.nombre,
                  count(pm.materia_id) AS materias
           FROM plan_estudio p
           JOIN plan_grado pg ON pg.plan_id = p.id
           JOIN grado g ON g.id = pg.grado_id
           LEFT JOIN plan_materia pm
                  ON pm.plan_id = p.id AND pm.grado_id = g.id
           GROUP BY p.id, p.nombre, g.id, g.nombre
           ORDER BY p.id, g.id"""
    )
    planes = cur.fetchall()

    cur.execute("SELECT count(*) FROM seccion WHERE plan_id IS NOT NULL")
    secciones_con_plan = cur.fetchone()[0]

    return {
        'filas': filas,
        'por_plan_materia': por_plan_materia,
        'por_plan': por_plan,
        'planes': planes,
        'conflictos': conflictos,
        'secciones_con_plan': secciones_con_plan,
    }


def imprimir_reporte(datos):
    print('\n=== REPORTE PLAN_MATERIA ===')
    if not datos['filas']:
        print('No hay filas en plan_materia.')
        return

    planes = {}
    for (plan_id, plan_nombre, grado_id, grado_nombre, materia_id,
         materia_nombre, horas, max_dia, doble) in datos['filas']:
        planes.setdefault(plan_id, {'nombre': plan_nombre, 'grados': {}})
        planes[plan_id]['grados'].setdefault(
            grado_id, {'nombre': grado_nombre, 'materias': 0, 'horas': 0})
        planes[plan_id]['grados'][grado_id]['materias'] += 1
        planes[plan_id]['grados'][grado_id]['horas'] += horas

    for plan_id, info in planes.items():
        print(f"\nPlan {plan_id}: {info['nombre']}")
        for grado_id, g in sorted(info['grados'].items()):
            print(f"  - {g['nombre']}: {g['materias']} materia(s), "
                  f"{g['horas']} h")
        # Cursos del plan que no tienen ninguna materia cargada.
        cursos_plan = {gid: gnombre for (pid, pnombre, gid, gnombre, materias)
                       in datos['planes'] if pid == plan_id}
        vacios = [gnombre for gid, gnombre in cursos_plan.items()
                  if gid not in info['grados']]
        if vacios:
            print(f"  ↳ Sin materias: {', '.join(vacios)} "
                  f"(las heredarán del plan)")

    if datos['conflictos']:
        print('\n⚠ Conflictos de horas/máx/doble entre cursos del mismo plan:')
        for conflicto in datos['conflictos']:
            print('  -', conflicto)
        print('  La migración se aborta hasta resolverlos.')
    else:
        print('\nSin conflictos entre cursos del mismo plan.')

    print(f"\nSecciones con plan asignado: {datos['secciones_con_plan']}")
    print('La tabla actual se guardará como plan_materia_por_curso.')


def hacer_backup(cfg, dbname):
    pg_dump = shutil.which('pg_dump')
    if not pg_dump:
        raise RuntimeError(
            'No se encontró pg_dump. Instalá postgresql-client o usá '
            '--sin-backup (no recomendado).'
        )

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    destino = BACKUPS_DIR / (
        f'{dbname}_antes_plan_materia_'
        f'{datetime.now().strftime("%Y%m%d_%H%M%S")}.sql'
    )
    entorno = os.environ.copy()
    entorno['PGPASSWORD'] = cfg['password'] or ''
    comando = [
        pg_dump, '--format=plain', '--no-owner', '--no-privileges',
        '--no-password', '--encoding=UTF8',
        f"--host={cfg['host']}", f"--port={cfg['port']}",
        f"--username={cfg['user']}", f'--dbname={dbname}',
    ]
    resultado = subprocess.run(
        comando, env=entorno, capture_output=True, timeout=180
    )
    if resultado.returncode != 0:
        raise RuntimeError(
            'pg_dump falló: ' + resultado.stderr.decode('utf-8', 'replace')[:1000]
        )
    destino.write_bytes(resultado.stdout)
    destino.chmod(0o600)
    return destino


def migrar(conn, cfg, datos, sincronizar_secciones=True):
    cur = conn.cursor()

    if tabla_existe(cur, 'plan_materia_nueva'):
        raise RuntimeError('Ya existe plan_materia_nueva. Revisá la base.')
    if tabla_existe(cur, 'plan_materia_por_curso'):
        raise RuntimeError(
            'Ya existe plan_materia_por_curso. Parece una migración previa.'
        )

    cur.execute(
        """CREATE TABLE plan_materia_nueva (
               plan_id integer NOT NULL
                   REFERENCES plan_estudio(id) ON DELETE CASCADE,
               materia_id integer NOT NULL
                   REFERENCES materia(id),
               horas_semanales integer NOT NULL
                   CHECK (horas_semanales > 0),
               max_bloques_por_dia integer NOT NULL DEFAULT 2
                   CHECK (max_bloques_por_dia > 0),
               requiere_bloque_doble boolean NOT NULL DEFAULT false,
               PRIMARY KEY (plan_id, materia_id)
           )"""
    )

    cur.execute(
        """INSERT INTO plan_materia_nueva
               (plan_id, materia_id, horas_semanales,
                max_bloques_por_dia, requiere_bloque_doble)
           SELECT DISTINCT plan_id, materia_id, horas_semanales,
                  max_bloques_por_dia, requiere_bloque_doble
           FROM plan_materia"""
    )
    migradas = cur.rowcount

    cur.execute('ALTER TABLE plan_materia RENAME TO plan_materia_por_curso')
    cur.execute('ALTER TABLE plan_materia_nueva RENAME TO plan_materia')

    secciones_actualizadas = 0
    secciones_con_extra = []
    if sincronizar_secciones:
        cur.execute(
            """SELECT id, plan_id FROM seccion
               WHERE plan_id IS NOT NULL ORDER BY id"""
        )
        secciones = cur.fetchall()
        for seccion_id, plan_id in secciones:
            cur.execute(
                """SELECT materia_id, horas_semanales, max_bloques_por_dia,
                          requiere_bloque_doble
                   FROM plan_materia WHERE plan_id = %s""",
                (plan_id,),
            )
            plan_materias = {
                fila[0]: (fila[1], fila[2], fila[3]) for fila in cur.fetchall()
            }
            cur.execute(
                'SELECT materia_id FROM seccion_materia WHERE seccion_id = %s',
                (seccion_id,),
            )
            existentes = {fila[0] for fila in cur.fetchall()}

            for materia_id, (horas, max_dia, doble) in plan_materias.items():
                if materia_id in existentes:
                    cur.execute(
                        """UPDATE seccion_materia
                           SET horas_semanales = %s,
                               max_bloques_por_dia = %s,
                               requiere_bloque_doble = %s
                           WHERE seccion_id = %s AND materia_id = %s""",
                        (horas, max_dia, doble, seccion_id, materia_id),
                    )
                else:
                    cur.execute(
                        """INSERT INTO seccion_materia
                               (seccion_id, materia_id, horas_semanales,
                                max_bloques_por_dia, requiere_bloque_doble)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (seccion_id, materia_id, horas, max_dia, doble),
                    )
                secciones_actualizadas += 1

            extra = existentes - set(plan_materias)
            if extra:
                secciones_con_extra.append((seccion_id, sorted(extra)))

    cur.execute('SELECT count(*) FROM plan_materia')
    total_nuevo = cur.fetchone()[0]
    if total_nuevo != migradas:
        raise RuntimeError(
            f'Validación falló: se esperaban {migradas} filas y hay '
            f'{total_nuevo}.'
        )

    conn.commit()
    return {
        'migradas': migradas,
        'secciones_actualizadas': secciones_actualizadas,
        'secciones_con_extra': secciones_con_extra,
    }


def main():
    parser = argparse.ArgumentParser(
        description='Migra plan_materia de por-curso a por-plan.'
    )
    parser.add_argument('--apply', action='store_true',
                        help='Ejecuta la migración (sin esto solo reporta)')
    parser.add_argument('--db-name', default=None,
                        help='Base destino (por defecto DB_NAME del .env)')
    parser.add_argument('--sin-backup', action='store_true',
                        help='No genera dump previo')
    parser.add_argument('--sin-sync-secciones', action='store_true',
                        help='No sincroniza seccion_materia')
    args = parser.parse_args()

    cfg = cargar_config()
    dbname = args.db_name or cfg['name']

    print('=' * 64)
    print('MIGRACIÓN PLAN_MATERIA: DE POR CURSO A POR PLAN')
    print(f'Base: {dbname}')
    print(f'Modo: {"APLICAR" if args.apply else "SOLO REPORTE"}')
    print('=' * 64)

    conn = None
    try:
        conn = conectar(cfg, dbname)
        cur = conn.cursor()
        cols = columnas(cur, 'plan_materia')
        if 'grado_id' not in cols:
            print('\nLa tabla plan_materia ya no tiene grado_id.')
            print('La migración ya está aplicada (o el esquema es nuevo).')
            return 0
        if 'horas_semanales' not in cols:
            raise RuntimeError('plan_materia no tiene la columna horas_semanales.')

        datos = analizar(cur)
        imprimir_reporte(datos)

        if datos['conflictos']:
            print('\nNo se hicieron cambios.')
            return 2

        if not args.apply:
            print('\nModo reporte: no se modificó nada.')
            print('Para migrar: python scripts/migrar_plan_materias.py --apply')
            return 0

        if not args.sin_backup:
            print('\nGenerando backup previo...')
            backup = hacer_backup(cfg, dbname)
            print(f'Backup: {backup}')
        else:
            print('\n⚠ Sin backup previo (--sin-backup).')

        print('\nAplicando migración...')
        resultado = migrar(
            conn, cfg, datos,
            sincronizar_secciones=not args.sin_sync_secciones,
        )
        print('\n✅ Migración aplicada.')
        print(f'  Materias migradas al plan: {resultado["migradas"]}')
        print(f'  Filas de seccion_materia sincronizadas: '
              f'{resultado["secciones_actualizadas"]}')
        if resultado['secciones_con_extra']:
            print('  ⚠ Secciones con materias que no están en el plan:')
            for seccion_id, materias in resultado['secciones_con_extra']:
                print(f'    - Sección {seccion_id}: materias {materias}')
        print('\nTabla anterior conservada: plan_materia_por_curso')
        print('\nRollback manual:')
        print('  BEGIN;')
        print('  ALTER TABLE plan_materia RENAME TO plan_materia_nueva;')
        print('  ALTER TABLE plan_materia_por_curso RENAME TO plan_materia;')
        print('  DROP TABLE plan_materia_nueva;')
        print('  COMMIT;')
        print('\nIMPORTANTE: el código/UI actual todavía consulta '
              'plan_materia.grado_id.')
        print('Actualizá el código antes de volver a levantar la app.')
        return 0
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        print(f'\n❌ Error: {exc}')
        return 1
    finally:
        if conn is not None:
            conn.close()


if __name__ == '__main__':
    sys.exit(main())
