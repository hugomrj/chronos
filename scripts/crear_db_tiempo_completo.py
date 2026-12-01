#!/usr/bin/env python3
"""Recrea una base PostgreSQL de Chronos con horario de tiempo completo.

- Borra y crea la base indicada (por defecto chronos_tc).
- Aplica el esquema actual.
- Crea roles master/admin, colegio y usuarios.
- Deja el colegio con aulas desactivadas.
- Carga el turno y la estructura «Tiempo completo»:
    lunes a viernes, 07:30–16:00, 8 bloques de clase por día.
- NO carga años, niveles, cursos, materias ni divisiones.
- Apunta /srv/chronos/.env a la base nueva.
- Verifica la estructura y reinicia chronos.

Uso:
    python3 crear_db_tiempo_completo.py
    python3 crear_db_tiempo_completo.py --db-name chronos_tc2
    python3 crear_db_tiempo_completo.py --no-restart
"""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path

APP_DIR = Path('/srv/chronos')
ENV_PATH = APP_DIR / '.env'
BACKUP_PATH = APP_DIR / '.env.tiempo_completo.bak'
APP_PY = APP_DIR / 'venv/bin/python'
DEFAULT_DB = 'chronos_tc'
PROTEGIDAS = {'chronos_db'}

NOMBRE_ESTRUCTURA = 'Tiempo completo'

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


def ejecutar(cmd, **kwargs):
    print('>', ' '.join(str(x) for x in cmd))
    return subprocess.run(cmd, check=True, cwd=APP_DIR, **kwargs)


def leer_env():
    if not ENV_PATH.exists():
        raise SystemExit(f'No existe {ENV_PATH}')
    datos = {}
    for linea in ENV_PATH.read_text(encoding='utf-8').splitlines():
        linea = linea.strip()
        if not linea or linea.startswith('#') or '=' not in linea:
            continue
        clave, valor = linea.split('=', 1)
        datos[clave.strip()] = valor.strip().strip('"').strip("'")
    return datos


def escribir_env(actualizaciones):
    """Actualiza claves del .env sin tocar el resto."""
    lineas = ENV_PATH.read_text(encoding='utf-8').splitlines()
    nuevo = []
    encontradas = set()
    for linea in lineas:
        clave = linea.split('=', 1)[0].strip() if '=' in linea else None
        if clave in actualizaciones:
            nuevo.append(f'{clave}={actualizaciones[clave]}')
            encontradas.add(clave)
        else:
            nuevo.append(linea)
    for clave, valor in actualizaciones.items():
        if clave not in encontradas:
            nuevo.append(f'{clave}={valor}')

    contenido = '\n'.join(nuevo) + '\n'

    if os.access(ENV_PATH, os.W_OK):
        ENV_PATH.write_text(contenido, encoding='utf-8')
        return

    tmp = Path(tempfile.mktemp(prefix='chronos_env_'))
    tmp.write_text(contenido, encoding='utf-8')
    st = ENV_PATH.stat()
    ejecutar(['sudo', 'cp', str(tmp), str(ENV_PATH)])
    ejecutar(['sudo', 'chown', f'{st.st_uid}:{st.st_gid}', str(ENV_PATH)])
    tmp.unlink(missing_ok=True)


def crear_base(db_name, db_user):
    ejecutar([
        'sudo', '-u', 'postgres', 'psql', '-d', 'postgres', '-c',
        ("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
         f"WHERE datname = '{db_name}' AND pid <> pg_backend_pid();"),
    ])
    ejecutar(['sudo', '-u', 'postgres', 'dropdb', '--if-exists', db_name])
    ejecutar(['sudo', '-u', 'postgres', 'createdb', '-O', db_user, db_name])
    ejecutar(['sudo', '-u', 'postgres', 'psql', '-d', db_name, '-c',
              'CREATE EXTENSION IF NOT EXISTS btree_gist;'])
    ejecutar(['sudo', '-u', 'postgres', 'psql', '-d', db_name, '-c',
              f'GRANT ALL ON SCHEMA public TO {db_user};'])


CARGAR_ESTRUCTURA = r"""
from datetime import time

from app.extensions import db
from app.factory import create_app
from app.models import Bloque, Colegio, PlantillaHorario, Turno

NOMBRE = 'Tiempo completo'
BLOQUES = __BLOQUES__

app = create_app()
with app.app_context():
    colegio = Colegio.query.first()
    if colegio is None:
        raise SystemExit('No hay colegio creado.')

    turno = Turno.query.filter_by(
        colegio_id=colegio.id, nombre=NOMBRE).first()
    if turno is None:
        turno = Turno(colegio_id=colegio.id, nombre=NOMBRE)
        db.session.add(turno)
        db.session.flush()

    plantilla = PlantillaHorario.query.filter_by(
        colegio_id=colegio.id, nombre=NOMBRE).first()
    if plantilla is None:
        plantilla = PlantillaHorario(
            colegio_id=colegio.id, turno_id=turno.id, nombre=NOMBRE)
        db.session.add(plantilla)
        db.session.flush()
    else:
        plantilla.turno_id = turno.id
        Bloque.query.filter_by(plantilla_id=plantilla.id).delete()
        db.session.flush()

    for dia in range(1, 6):
        for numero, (tipo, inicio, fin) in enumerate(BLOQUES, 1):
            db.session.add(Bloque(
                plantilla_id=plantilla.id,
                dia_semana=dia,
                numero=numero,
                hora_inicio=time.fromisoformat(inicio),
                hora_fin=time.fromisoformat(fin),
                tipo=tipo,
            ))

    db.session.commit()
    print(f'Estructura: {plantilla.nombre}')
    print('  Turno: Tiempo completo')
    print('  Días: lunes a viernes')
    print('  Horario: 07:30 a 16:00')
    print('  Clases por día: 8')
    print('  Bloques por día: 11 (8 clases + 3 recesos)')
"""


VERIFICACION = r"""
from app.factory import create_app
from app.models import (
    AnioLectivo, Bloque, Colegio, Grado, Nivel, PlantillaHorario, Rol,
    Seccion, Turno, Usuario,
)
app = create_app()
with app.app_context():
    colegio = Colegio.query.first()
    print('colegio:', colegio.nombre if colegio else '—')
    print('  usa_aulas:', colegio.usa_aulas if colegio else '—')
    print('roles:')
    for r in Rol.query.order_by(Rol.id).all():
        print(f'  {r.nombre:10} master={r.es_master!s:5} '
              f'bloqueado={r.bloqueado!s:5} pantallas={len(r.items_menu)}')
    print('usuarios:')
    for u in Usuario.query.order_by(Usuario.id).all():
        print(f'  {u.email:24} rol={u.rol.nombre}')

    turno = Turno.query.filter_by(nombre='Tiempo completo').first()
    plantilla = PlantillaHorario.query.filter_by(
        nombre='Tiempo completo').first()
    bloques = Bloque.query.filter_by(
        plantilla_id=plantilla.id).all() if plantilla else []
    clases = [b for b in bloques if b.tipo == 'clase']
    print('estructura:')
    print('  turno:', turno.nombre if turno else '—')
    print('  plantilla:', plantilla.nombre if plantilla else '—')
    print('  bloques totales:', len(bloques))
    print('  bloques de clase:', len(clases))

    print('datos académicos:')
    for etiqueta, modelo in [
        ('años', AnioLectivo), ('niveles', Nivel), ('grados', Grado),
        ('divisiones', Seccion),
    ]:
        print(f'  {etiqueta}: {modelo.query.count()}')

    assert colegio is not None, 'No se creó el colegio'
    assert colegio.usa_aulas is False, 'El colegio debe tener aulas OFF'
    assert turno is not None, 'Falta el turno Tiempo completo'
    assert plantilla is not None, 'Falta la estructura Tiempo completo'
    assert len(bloques) == 55, f'Se esperaban 55 bloques, hay {len(bloques)}'
    assert len(clases) == 40, f'Se esperaban 40 clases semanales, hay {len(clases)}'
    assert AnioLectivo.query.count() == 0, 'La base debe quedar sin años'
    assert Grado.query.count() == 0, 'La base debe quedar sin cursos'
    assert Seccion.query.count() == 0, 'La base debe quedar sin divisiones'

    admin = Rol.query.filter_by(nombre='admin').first()
    assert admin is not None, 'Falta el rol admin'
    assert 'roles' in admin.items_menu, 'El rol admin no tiene «Roles y menú»'
    assert any(r.es_master for r in Rol.query.all()), 'Falta el rol master'

    print()
    print('COLEGIO_ID para el .env:', colegio.id)
"""


def main():
    parser = argparse.ArgumentParser(
        description='Recrear base de Chronos con estructura Tiempo completo.')
    parser.add_argument('--db-name', default=DEFAULT_DB)
    parser.add_argument('--no-restart', action='store_true')
    parser.add_argument('--allow-demo', action='store_true')
    parser.add_argument('--colegio-id', type=int, default=0,
                        help='COLEGIO_ID que se escribe en el .env (0 = el primero)')
    args = parser.parse_args()

    if not args.db_name.replace('_', '').isalnum():
        raise SystemExit('El nombre de la base solo puede tener letras, números y _.')

    if args.db_name in PROTEGIDAS and not args.allow_demo:
        raise SystemExit(
            f'{args.db_name} es la base demo. Usá --allow-demo solo si realmente '
            'querés borrarla.'
        )

    env = leer_env()
    db_actual = env.get('DB_NAME')
    db_user = env.get('DB_USER')
    if not db_user:
        raise SystemExit('Falta DB_USER en /srv/chronos/.env')
    if not APP_PY.exists():
        raise SystemExit(f'No existe el Python del proyecto: {APP_PY}')

    print(f'Base actual:    {db_actual}')
    print(f'Base a recrear: {args.db_name}')
    print(f'Usuario DB:     {db_user}')
    print('Datos:          solo usuario + estructura Tiempo completo')

    if not BACKUP_PATH.exists():
        ejecutar(['sudo', 'cp', '-a', str(ENV_PATH), str(BACKUP_PATH)])
        print(f'Backup: {BACKUP_PATH}')

    crear_base(args.db_name, db_user)
    escribir_env({'DB_NAME': args.db_name})

    print('\nAplicando esquema...')
    ejecutar([str(APP_PY), 'scripts/init_schema.py'])

    print('\nCreando roles, colegio y usuarios...')
    ejecutar([str(APP_PY), 'scripts/seed_data.py'], input='s\n', text=True)

    print('\nCargando estructura Tiempo completo...')
    codigo = CARGAR_ESTRUCTURA.replace(
        '__BLOQUES__', repr(BLOQUES))
    ejecutar([str(APP_PY), '-c', codigo])

    print('\nVerificando...')
    ejecutar([str(APP_PY), '-c', VERIFICACION])

    if not args.colegio_id:
        codigo = (
            'from app.factory import create_app\n'
            'from app.models import Colegio\n'
            'app = create_app()\n'
            'with app.app_context():\n'
            '    print(Colegio.query.order_by(Colegio.id).first().id)\n'
        )
        salida = subprocess.run([str(APP_PY), '-c', codigo], cwd=APP_DIR,
                                check=True, capture_output=True, text=True)
        args.colegio_id = int(salida.stdout.strip().splitlines()[-1])

    escribir_env({'DB_NAME': args.db_name, 'COLEGIO_ID': args.colegio_id})
    print(f'\n.env → DB_NAME={args.db_name}, COLEGIO_ID={args.colegio_id}')

    if not args.no_restart:
        ejecutar(['sudo', 'systemctl', 'restart', 'chronos'])
        ejecutar(['sudo', 'systemctl', 'status', 'chronos', '--no-pager'])

    print('\nListo. Base creada.')
    print('Contenido:')
    print('  Colegio Demo · aulas OFF')
    print('  Usuarios master/admin')
    print('  Estructura Tiempo completo (07:30–16:00, 8 clases por día)')
    print('  Sin años, cursos, materias ni divisiones')
    print()
    print('Credenciales:')
    print('  master@chronos.com / admin123')
    print('  admin@chronos.com  / admin123')
    print()
    print('Para volver al .env anterior:')
    print(f'  sudo cp -a {BACKUP_PATH} {ENV_PATH}')
    print('  sudo systemctl restart chronos')


if __name__ == '__main__':
    main()
