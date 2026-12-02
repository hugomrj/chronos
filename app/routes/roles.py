import glob
import os
import shutil
import subprocess
from datetime import datetime, timezone
from io import BytesIO

import psycopg2
from psycopg2 import sql as pgsql
from flask import (
    abort, current_app, flash, redirect, render_template, request, send_file,
    url_for,
)
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Rol, RolMenu, Usuario
from app.utils.colegio import colegio_actual
from app.utils.decorators import master_required
from app.utils.menu import ITEMS_POR_DEFECTO, MENU_KEYS, items_por_grupo


def _binario_postgres(nombre):
    """Busca pg_dump/psql en PATH, configuración y rutas típicas."""
    configurado = current_app.config.get(f'{nombre.upper()}_PATH') or ''
    candidatos = [configurado, shutil.which(nombre)]
    candidatos.extend(sorted(
        glob.glob(f'/usr/lib/postgresql/*/bin/{nombre}'), reverse=True))
    candidatos.extend(sorted(
        glob.glob(f'/usr/local/opt/postgresql*/bin/{nombre}'), reverse=True))
    candidatos.extend([
        f'/usr/bin/{nombre}',
        f'/usr/local/bin/{nombre}',
        f'/opt/homebrew/bin/{nombre}',
    ])
    for ruta in candidatos:
        if ruta and os.path.isfile(ruta) and os.access(ruta, os.X_OK):
            return ruta
    return None


def _limpiar_dump(datos):
    """Quita sentencias que rompen la restauración entre versiones.

    * ``btree_gist`` se asegura aparte en la base destino.
    * ``transaction_timeout`` existe desde PostgreSQL 17; si el dump viene
      de un servidor más nuevo y se restaura en uno más viejo, falla.
    * ``\\restrict``/``\\unrestrict`` son meta-comandos de psql nuevos.
    """
    texto = datos.decode('utf-8', 'replace')
    lineas = []
    for linea in texto.splitlines():
        limpia = linea.strip()
        if 'EXTENSION' in linea and 'btree_gist' in linea:
            continue
        if limpia.startswith('SET transaction_timeout'):
            continue
        if limpia.startswith('\\restrict') or limpia.startswith('\\unrestrict'):
            continue
        lineas.append(linea)
    return ('\n'.join(lineas) + '\n').encode('utf-8')


def register_roles_routes(app):
    """Roles y menú. Los define el master; admin es un rol más."""

    def _roles():
        return Rol.query.order_by(Rol.es_master.desc(), Rol.nombre).all()

    def _ctx(edit=None, form=None, errors=None, nuevo=False):
        return dict(
            crumb='Roles y menú',
            items=_roles(),
            grupos=items_por_grupo(),
            edit=edit,
            form=form or {},
            errors=errors or [],
            nuevo=nuevo,
        )

    # ------------------------------------------------------------------
    # AJUSTES DE INSTANCIA (solo master)
    # ------------------------------------------------------------------
    @app.route('/ajustes')
    @login_required
    @master_required
    def ajustes():
        colegio = colegio_actual()
        if not colegio:
            flash('Esta instalación no tiene un colegio asociado.', 'error')
            return redirect(url_for('dashboard'))
        return render_template('users/ajustes.html', crumb='Ajustes de instancia',
                               colegio=colegio, errors=[])

    @app.route('/ajustes/base-datos.sql')
    @login_required
    @master_required
    def ajustes_base_datos():
        """Descarga un dump SQL completo de la base (solo master)."""
        pg_dump = _binario_postgres('pg_dump')
        if not pg_dump:
            flash('No se encontró pg_dump. Instalá postgresql-client en el '
                  'servidor o configurá PG_DUMP_PATH en el .env.', 'error')
            return redirect(url_for('ajustes'))

        cfg = current_app.config
        comando = [
            pg_dump,
            '--format=plain',
            '--no-owner',
            '--no-privileges',
            '--no-password',
            '--clean',
            '--if-exists',
            '--encoding=UTF8',
            f"--host={cfg['DB_HOST']}",
            f"--port={cfg['DB_PORT']}",
            f"--username={cfg['DB_USER']}",
            f"--dbname={cfg['DB_NAME']}",
        ]
        entorno = os.environ.copy()
        entorno['PGPASSWORD'] = cfg['DB_PASS'] or ''

        try:
            resultado = subprocess.run(
                comando, env=entorno, capture_output=True, timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired:
            current_app.logger.error('pg_dump excedió el tiempo límite')
            flash('La exportación tardó demasiado. Intentá de nuevo.', 'error')
            return redirect(url_for('ajustes'))

        if resultado.returncode != 0:
            current_app.logger.error(
                'pg_dump falló: %s',
                resultado.stderr.decode('utf-8', 'replace')[:1000],
            )
            flash('No se pudo generar el SQL. Revisá el log del servidor.', 'error')
            return redirect(url_for('ajustes'))

        nombre = (f"chronos_{cfg['DB_NAME']}_"
                  f"{datetime.now().strftime('%Y%m%d_%H%M')}.sql")
        # pg_dump 16 no permite excluir una extensión; quitamos sus sentencias
        # para que la restauración use la que ya crea la ruta de restauración.
        dump = _limpiar_dump(resultado.stdout)
        respuesta = send_file(
            BytesIO(dump),
            mimetype='application/sql',
            as_attachment=True,
            download_name=nombre,
            max_age=0,
        )
        respuesta.headers['Cache-Control'] = 'no-store'
        return respuesta

    @app.route('/ajustes/base-datos/restaurar', methods=['POST'])
    @login_required
    @master_required
    def ajustes_base_datos_restaurar():
        """Restaura un dump SQL. Con ``limpiar`` recrea la base desde cero."""
        cfg = current_app.config
        archivo = request.files.get('archivo')
        confirmacion = (request.form.get('confirmacion') or '').strip().upper()
        limpiar = request.form.get('limpiar') == 'on'

        if confirmacion != 'RESTAURAR':
            flash('Escribí RESTAURAR para confirmar la restauración.', 'error')
            return redirect(url_for('ajustes'))
        if not archivo or not archivo.filename:
            flash('Seleccioná un archivo .sql.', 'error')
            return redirect(url_for('ajustes'))
        if not archivo.filename.lower().endswith('.sql'):
            flash('El archivo debe tener extensión .sql.', 'error')
            return redirect(url_for('ajustes'))
        if request.content_length and request.content_length > 100 * 1024 * 1024:
            flash('El archivo supera el límite de 100 MB.', 'error')
            return redirect(url_for('ajustes'))

        contenido = _limpiar_dump(archivo.read())
        if not contenido.strip():
            flash('El archivo está vacío.', 'error')
            return redirect(url_for('ajustes'))

        psql = _binario_postgres('psql')
        if not psql:
            flash('No se encontró psql. Instalá postgresql-client en el '
                  'servidor o configurá PSQL_PATH en el .env.', 'error')
            return redirect(url_for('ajustes'))

        pg_dump = _binario_postgres('pg_dump') if limpiar else None
        if limpiar and not pg_dump:
            flash('No se encontró pg_dump para respaldar la base actual. '
                  'Instalá postgresql-client o configurá PG_DUMP_PATH.',
                  'error')
            return redirect(url_for('ajustes'))

        dbname = cfg['DB_NAME']
        dbuser = cfg['DB_USER']
        dbpass = cfg['DB_PASS'] or ''
        host = cfg['DB_HOST']
        port = cfg['DB_PORT']
        entorno = os.environ.copy()
        entorno['PGPASSWORD'] = dbpass

        def _conectar(nombre_db):
            return psycopg2.connect(
                dbname=nombre_db, user=dbuser, password=dbpass,
                host=host, port=port,
            )

        comando = [
            psql, '--no-password', '--single-transaction',
            '--set=ON_ERROR_STOP=1',
            f'--host={host}', f'--port={port}',
            f'--username={dbuser}', f'--dbname={dbname}',
        ]

        # Antes de borrar la base, guardar un dump de la actual para poder
        # recuperarla si la restauración falla.
        respaldo_previo = None
        if limpiar:
            comando_respaldo = [
                pg_dump, '--format=plain', '--no-owner', '--no-privileges',
                '--no-password', '--encoding=UTF8',
                f'--host={host}', f'--port={port}',
                f'--username={dbuser}', f'--dbname={dbname}',
            ]
            try:
                previo = subprocess.run(
                    comando_respaldo, env=entorno,
                    capture_output=True, timeout=120,
                )
            except subprocess.TimeoutExpired:
                flash('No se pudo respaldar la base actual a tiempo; '
                      'no se borró nada.', 'error')
                return redirect(url_for('ajustes'))
            if previo.returncode != 0:
                current_app.logger.error(
                    'No se pudo respaldar la base antes de restaurar: %s',
                    previo.stderr.decode('utf-8', 'replace')[:1000],
                )
                flash('No se pudo respaldar la base actual; no se borró nada.',
                      'error')
                return redirect(url_for('ajustes'))
            respaldo_previo = previo.stdout

        try:
            # Cerrar las conexiones del pool antes de tocar la base.
            db.session.remove()
            db.engine.dispose()

            if limpiar:
                admin = _conectar('postgres')
                admin.autocommit = True
                try:
                    with admin.cursor() as cur:
                        cur.execute(
                            pgsql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)')
                            .format(pgsql.Identifier(dbname)))
                        cur.execute(
                            pgsql.SQL(
                                'CREATE DATABASE {} OWNER {} ENCODING {} '
                                'TEMPLATE template0')
                            .format(pgsql.Identifier(dbname),
                                    pgsql.Identifier(dbuser),
                                    pgsql.Literal('UTF8')))
                finally:
                    admin.close()

            # El dump excluye btree_gist; se asegura en la base destino.
            destino = _conectar(dbname)
            destino.autocommit = True
            try:
                with destino.cursor() as cur:
                    cur.execute('CREATE EXTENSION IF NOT EXISTS btree_gist')
            finally:
                destino.close()

            comando = [
                psql, '--no-password', '--single-transaction',
                '--set=ON_ERROR_STOP=1',
                f'--host={host}', f'--port={port}',
                f'--username={dbuser}', f'--dbname={dbname}',
            ]
            resultado = subprocess.run(
                comando, input=contenido, env=entorno,
                capture_output=True, timeout=300,
            )
        except subprocess.TimeoutExpired:
            current_app.logger.error('psql excedió el tiempo límite al restaurar')
            flash('La restauración tardó más de 5 minutos. '
                  'Revisá el estado de la base antes de continuar.', 'error')
            return redirect(url_for('ajustes'))
        except (psycopg2.Error, OSError) as exc:
            current_app.logger.error('Error preparando restauración: %s', exc)
            flash('No se pudo preparar la base para restaurar. '
                  'Revisá el log del servidor.', 'error')
            return redirect(url_for('ajustes'))
        finally:
            db.session.remove()
            db.engine.dispose()

        if resultado.returncode != 0:
            current_app.logger.error(
                'psql falló al restaurar: %s',
                resultado.stderr.decode('utf-8', 'replace')[:2000],
            )
            if limpiar and respaldo_previo:
                try:
                    recuperar = subprocess.run(
                        comando, input=_limpiar_dump(respaldo_previo),
                        env=entorno, capture_output=True, timeout=300,
                    )
                except subprocess.TimeoutExpired:
                    recuperar = None
                if recuperar is not None and recuperar.returncode == 0:
                    flash('La restauración falló; se recuperó la base anterior.',
                          'error')
                else:
                    flash('La restauración falló y no se pudo recuperar la base '
                          'anterior. Revisá el log del servidor.', 'error')
            elif limpiar:
                flash('La restauración falló. La base fue recreada pero quedó '
                      'sin datos; revisá el archivo y el log del servidor.', 'error')
            else:
                flash('La restauración falló y se revirtió. '
                      'Revisá el archivo y el log del servidor.', 'error')
            return redirect(url_for('ajustes'))

        flash('Base de datos restaurada correctamente. '
              'Si corresponde, volvé a iniciar sesión.', 'success')
        return redirect(url_for('ajustes'))

    @app.route('/ajustes/guardar', methods=['POST'])
    @login_required
    @master_required
    def ajustes_guardar():
        colegio = colegio_actual()
        if not colegio:
            flash('Esta instalación no tiene un colegio asociado.', 'error')
            return redirect(url_for('dashboard'))

        nuevo_valor = request.form.get('usa_aulas') == 'on'
        if nuevo_valor != colegio.usa_aulas:
            colegio.usa_aulas = nuevo_valor
            colegio.aulas_cambiado_en = datetime.now(timezone.utc)
            db.session.commit()
            if nuevo_valor:
                flash('El colegio ahora usa aulas. Regenerá los horarios para '
                      'que tengan aula asignada.', 'warning')
            else:
                flash('El colegio ya no usa aulas. Regenerá los horarios para '
                      'quitarlas.', 'warning')
        else:
            flash('Sin cambios.', 'success')
        return redirect(url_for('ajustes'))

    @app.route('/roles')
    @login_required
    @master_required
    def roles():
        edit = None
        edit_id = request.args.get('editar', type=int)
        if edit_id:
            edit = db.session.get(Rol, edit_id)
        nuevo = request.args.get('nuevo') == '1' or 'nuevo' in request.args
        return render_template('users/roles.html', **_ctx(edit=edit, nuevo=nuevo))

    @app.route('/roles/<int:rol_id>/menu')
    @login_required
    @master_required
    def rol_menu(rol_id):
        rol = db.get_or_404(Rol, rol_id)
        return render_template('users/rol_menu.html', crumb='Roles y menú',
                               rol=rol, grupos=items_por_grupo(),
                               seleccionados=rol.items_menu, errors=[])

    @app.route('/roles/<int:rol_id>/menu/guardar', methods=['POST'])
    @login_required
    @master_required
    def rol_menu_guardar(rol_id):
        rol = db.get_or_404(Rol, rol_id)
        if rol.es_master:
            flash('El rol master siempre ve todas las pantallas.', 'warning')
            return redirect(url_for('roles'))

        elegidos = [i for i in request.form.getlist('items') if i in MENU_KEYS]
        rol.menu_items = [RolMenu(item=item) for item in elegidos]
        db.session.commit()
        flash(f'Menú actualizado para el rol {rol.nombre}.', 'success')
        return redirect(url_for('roles'))

    @app.route('/roles/guardar', methods=['POST'])
    @login_required
    @master_required
    def rol_guardar():
        item_id = request.form.get('id', type=int)
        item = db.session.get(Rol, item_id) if item_id else None
        nombre = (request.form.get('nombre') or '').strip().lower()

        errors = []
        if not nombre:
            errors.append('El nombre del rol es obligatorio.')
        if ' ' in nombre:
            errors.append('El nombre del rol no puede tener espacios.')
        existente = Rol.query.filter_by(nombre=nombre).first()
        if existente and (item is None or existente.id != item.id):
            errors.append('Ya existe un rol con ese nombre.')
        if item is not None and item.es_master and nombre != item.nombre:
            errors.append('El rol master no se puede renombrar.')

        if errors:
            return render_template('users/roles.html',
                                   **_ctx(edit=item, form=request.form,
                                         errors=errors, nuevo=item is None))

        creado = item is None
        if creado:
            item = Rol(nombre=nombre, es_master=False)
            db.session.add(item)
            db.session.flush()
            for clave in ITEMS_POR_DEFECTO:
                db.session.add(RolMenu(rol_id=item.id, item=clave))
        else:
            item.nombre = nombre

        try:
            db.session.commit()
            flash('Rol guardado.', 'success')
        except IntegrityError:
            db.session.rollback()
            flash('No se pudo guardar el rol.', 'error')
        return redirect(url_for('roles'))

    @app.route('/roles/<int:rol_id>/bloqueo', methods=['POST'])
    @login_required
    @master_required
    def rol_bloqueo(rol_id):
        rol = db.get_or_404(Rol, rol_id)
        if rol.es_master:
            flash('El rol master no se puede bloquear.', 'error')
            return redirect(url_for('roles'))
        rol.bloqueado = not rol.bloqueado
        db.session.commit()
        estado = 'bloqueado' if rol.bloqueado else 'habilitado'
        flash(f'Rol {rol.nombre} {estado}.', 'success')
        return redirect(url_for('roles'))

    @app.route('/roles/<int:rol_id>/eliminar', methods=['POST'])
    @login_required
    @master_required
    def rol_eliminar(rol_id):
        rol = db.get_or_404(Rol, rol_id)
        if rol.es_master:
            flash('El rol master no se puede eliminar.', 'error')
            return redirect(url_for('roles'))
        if Usuario.query.filter_by(rol_id=rol.id).first():
            flash('No se puede eliminar: hay usuarios con ese rol.', 'error')
            return redirect(url_for('roles'))
        try:
            db.session.delete(rol)
            db.session.commit()
            flash('Rol eliminado.', 'success')
        except IntegrityError:
            db.session.rollback()
            abort(400)
        return redirect(url_for('roles'))
