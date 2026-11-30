#!/usr/bin/env python3
"""Recrea una base PostgreSQL para Chronos (producción).

- Borra y crea la base indicada (por defecto chronos_db_limpio).
- Aplica el esquema actual.
- Crea roles master/admin, colegio y usuarios.
- Carga datos de prueba básicos de Educación Media (1° A–D).
- Apunta /srv/chronos/.env a la base nueva.
- Verifica roles, menú, especialidades y ajustes del colegio.
- Reinicia chronos al finalizar.

Uso:
    python3 crear_db_vacia.py
    python3 crear_db_vacia.py --sin-datos     # base realmente vacía
    python3 crear_db_vacia.py --db-name chronos_vacio2
    python3 crear_db_vacia.py --no-restart
"""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path

APP_DIR = Path('/srv/chronos')
ENV_PATH = APP_DIR / '.env'
BACKUP_PATH = APP_DIR / '.env.demo.bak'
APP_PY = APP_DIR / 'venv/bin/python'
DATOS_BASICOS = APP_DIR / 'scripts/cargar_media_minimo.py'
DEFAULT_DB = 'chronos_db_limpio'
PROTEGIDAS = {'chronos_db'}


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


VERIFICACION = """
from app.factory import create_app
from app.models import (
    AnioLectivo, Colegio, Especialidad, Grado, HorarioVersion, Materia,
    Nivel, PlanEstudio, Profesor, Rol, Seccion, Usuario,
)
app = create_app()
with app.app_context():
    colegio = Colegio.query.first()
    print('colegio:', colegio.nombre if colegio else '—')
    print('  id:', colegio.id if colegio else '—')
    print('  usa_aulas:', colegio.usa_aulas if colegio else '—')
    print('  minutos_hora_catedra:', colegio.minutos_hora_catedra if colegio else '—')
    print('roles:')
    for r in Rol.query.order_by(Rol.id).all():
        print(f'  {r.nombre:10} master={r.es_master!s:5} '
              f'bloqueado={r.bloqueado!s:5} pantallas={len(r.items_menu)}')
    print('usuarios:')
    for u in Usuario.query.order_by(Usuario.id).all():
        print(f'  {u.email:24} rol={u.rol.nombre}')
    print('datos académicos:')
    for etiqueta, modelo in [
        ('años', AnioLectivo), ('niveles', Nivel), ('grados', Grado),
        ('especialidades', Especialidad), ('planes', PlanEstudio),
        ('materias', Materia), ('profesores', Profesor),
        ('secciones', Seccion), ('versiones', HorarioVersion),
    ]:
        print(f'  {etiqueta}: {modelo.query.count()}')

    admin = Rol.query.filter_by(nombre='admin').first()
    assert admin is not None, 'Falta el rol admin'
    assert 'roles' in admin.items_menu, 'El rol admin no tiene «Roles y menú»'
    assert any(r.es_master for r in Rol.query.all()), 'Falta el rol master'
    assert colegio is not None, 'No se creó el colegio'

    print()
    print('COLEGIO_ID para el .env:', colegio.id)
"""


def main():
    parser = argparse.ArgumentParser(description='Recrear base de Chronos.')
    parser.add_argument('--db-name', default=DEFAULT_DB)
    parser.add_argument('--no-restart', action='store_true')
    parser.add_argument('--allow-demo', action='store_true')
    parser.add_argument(
        '--sin-datos', action='store_true',
        help='No cargar los datos de prueba de Educación Media (base vacía).')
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

    if not args.sin_datos and not DATOS_BASICOS.exists():
        raise SystemExit(f'No existe el cargador de datos: {DATOS_BASICOS}')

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
    print(f'Datos básicos:  {"NO" if args.sin_datos else "SÍ"}')

    if not BACKUP_PATH.exists():
        ejecutar(['sudo', 'cp', '-a', str(ENV_PATH), str(BACKUP_PATH)])
        print(f'Backup: {BACKUP_PATH}')

    crear_base(args.db_name, db_user)
    escribir_env({'DB_NAME': args.db_name})

    print('\nAplicando esquema...')
    ejecutar([str(APP_PY), 'scripts/init_schema.py'])

    print('\nCreando roles, colegio y usuarios...')
    ejecutar([str(APP_PY), 'scripts/seed_data.py'], input='s\n', text=True)

    if not args.sin_datos:
        print('\nCargando datos de prueba (Educación Media 1° A–D)...')
        ejecutar([str(APP_PY), str(DATOS_BASICOS)])

    print('\nVerificando...')
    ejecutar([str(APP_PY), '-c', VERIFICACION])

    # La instancia debe apuntar a un colegio concreto (COLEGIO_ID obligatorio).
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

    print('\nListo. Base recreada.')
    if args.sin_datos:
        print('La base quedó vacía (solo roles, colegio y usuarios).')
    else:
        print('La base quedó con datos de prueba de Educación Media (A–D).')
        print('Entrá a Horarios → Doble escolaridad → Generar horario.')
    print()
    print('Para volver a la demo:')
    print(f'  sudo cp -a {BACKUP_PATH} {ENV_PATH}')
    print('  sudo systemctl restart chronos')


if __name__ == '__main__':
    main()
