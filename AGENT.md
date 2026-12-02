# AGENT.md — Guía para agentes que trabajan en Chronos

## Qué es este proyecto

Chronos es un sistema Flask para armar horarios escolares. Corre **una instancia por colegio**, contra una base PostgreSQL compartida. El colegio activo se define con `COLEGIO_ID` en el `.env`; no hay selector de colegios en la interfaz.

- Backend: Python 3.12, Flask 3.1, SQLAlchemy 2.x, Flask-SQLAlchemy, Flask-Login.
- Base: PostgreSQL 16 con `btree_gist`.
- Motor: PuLP 4 + HiGHS.
- Frontend: Jinja, CSS propio, JavaScript vanilla. Chart.js autoalojado.
- Sin blueprints: cada módulo de rutas expone `register_*_routes(app)` y se registra en `app/routes/registry.py`.

## Arranque rápido

```bash
cd /home/hugo/dev/python/flask/chronos
source venv/bin/activate
python run.py
```

La URL por defecto está en `.env` (`HOST`, `PORT`). En producción se usa `wsgi.py` con gunicorn.

Usuarios de ejemplo:

```
master@chronos.com / admin123
admin@chronos.com  / admin123
```

## Comandos importantes

```bash
# Tests
./venv/bin/python -m unittest discover -s tests -v

# Compilar
./venv/bin/python -m compileall -q app scripts

# Recrear base desde cero
python scripts/drop_db.py
python scripts/create_db.py
python scripts/init_schema.py
printf 's\n' | python scripts/seed_data.py

# Datos mínimos de Educación Media
python scripts/cargar_media_minimo.py

# Migrar plan_materia de por-curso a por-plan
python scripts/migrar_plan_materias.py          # solo reporte
python scripts/migrar_plan_materias.py --apply  # migra y hace backup

# Regenerar guía HTML
python scripts/generar_manual.py
```

Advertencias:

- `cargar_demo.py` **borra todos los datos académicos** y conserva usuarios/roles/colegios.
- `drop_db.py` borra toda la base, incluidos usuarios.
- No hay migraciones automáticas tipo Alembic. `scripts/schema.sql` es la fuente para instalaciones nuevas; los cambios sobre una base existente se hacen con scripts como `migrar_plan_materias.py`.
- No ejecutar `cargar_demo.py` ni migraciones destructivas en producción sin backup.
- El backup/restore web requiere `pg_dump` y `psql` en el servidor. Se pueden fijar con `PG_DUMP_PATH` y `PSQL_PATH` en `.env`.

## Estructura

```
app/
  factory.py              create_app, CSRF, ProxyFix, contexto
  extensions.py           db, login_manager, bcrypt
  models/                 SQLAlchemy
  routes/
    auth.py               login/logout
    dashboard.py          KPIs y gráficos
    academic.py           años, niveles, grados, turnos, aulas, materias
    plans.py              áreas, especialidades y planes de estudio
    teachers.py           profesores, disponibilidad y materias por sección
    schedule.py           plantillas, bloques, materias del plan, secciones
    rules.py              reglas del motor
    horarios.py           generación, versiones, publicación, celdas
    reports.py            horario general, docentes, distribución, exportación
    users.py              usuarios, perfil, preferencias, configuración
    roles.py              ajustes de instancia, roles, backup/restore
    docs.py               guía y presentación
  services/scheduler/     motor MILP y constraints
  services/reportes.py    cálculos de reportes
  utils/                  helpers, exportar, menú, colegio
  templates/              Jinja
  static/css/             estilos
scripts/
  schema.sql              esquema maestro
  init_schema.py          aplica schema.sql
  migrar_plan_materias.py migración plan_materia por curso -> por plan
  cargar_media_minimo.py  datos mínimos de Educación Media
  cargar_demo.py          demo completa
  seed_data.py            rol admin, colegio y usuario
  drop_db.py / create_db.py
  generar_manual.py
  crear_db_vacia.py       recreación de base para despliegue
docs/
  Guia_Chronos.html
  conceptos.html          conceptos del modelo
  doc.html                presentación para cliente
tests/test_smoke.py
```

## Modelo de datos clave

- `colegio`: `minutos_hora_catedra`, `usa_aulas` (si es `false` el motor no
  asigna ni controla aulas), `aulas_cambiado_en`.
- `nivel` = ciclo educativo.
- `grado`: curso o grado; 1°-3° de Nivel Medio son genéricos y pueden tener
  `especialidad_id`.
- `plan_estudio`: plan de estudios; pertenece a un nivel y puede tener
  `especialidad_id`. Un nivel puede tener varios planes.
- `plan_grado`: cursos que cubre un plan. El plan puede abarcar 7°, 8° y 9°.
- **`plan_materia`: materias del plan, no del curso.**
  - Clave: `(plan_id, materia_id)`.
  - Columnas: `horas_semanales`, `max_bloques_por_dia`,
    `requiere_bloque_doble`.
  - Todos los cursos del plan (`plan_grado`) heredan las mismas materias.
  - La tabla anterior a la migración quedó como `plan_materia_por_curso`.
- `seccion.plan_id`: plan concreto de la sección; `especialidad_id` se deriva
  del plan.
- `seccion_materia`: copia de las materias del plan al crear o sincronizar la
  sección. El motor usa esta tabla.
- `especialidad`: BATIN/BATAN, asociada a Nivel Medio.
- `rol`: `master` (define roles, menú y ajustes de instancia) y `admin`
  (administra el colegio). `rol.bloqueado` impide el login.
- `rol_menu`: pantallas habilitadas por rol; las define el master en
  **Roles y menú**.
- **Una instancia por colegio**: no existe pantalla de Colegios; el alta de
  colegios se hace en el servidor (`scripts/nuevo_colegio.py`).
- `materia`: asignatura; puede tener varias especialidades.
- `profesor`: puede tener varias especialidades.
- `area_conocimiento`: áreas del colegio.
- `materia.area_id`: cada materia pertenece a un área. Si se necesita el mismo
  nombre en otra área, se crea otra materia.
- `seccion`: unidad académica (`7° A`), año, grado, plan, turno y plantilla.
- `horario_version` y `horario_celda`: resultados, publicación y edición manual.
- `profesor_disponibilidad`: ventanas permitidas. Si un docente tiene franjas
  `disponible`, solo puede dictar dentro de ellas. Sin franjas cargadas, el
  motor actual no lo asigna.

Los cambios de esquema deben reflejarse en:

1. `scripts/schema.sql` para instalaciones nuevas.
2. Modelos en `app/models/`.
3. Script de migración para bases existentes (si el cambio no es trivial).
4. Scripts de carga (`cargar_media_minimo.py`, `cargar_basico.py`,
   `seed_estructura.py`, `cargar_demo.py`) si usan el dato.

## Materias del plan

- La pantalla es `/planes/<plan_id>/materias`.
- El listado de planes abre esa pantalla directamente.
- `/grados/<grado_id>/plan` y `/planes/<id>` redirigen a las materias del plan.
- Agregar, editar o eliminar una materia del plan:
  - se aplica a todas las secciones del plan;
  - si una sección ya tiene clases ubicadas, la materia se conserva y se avisa.
- La pantalla de plan de sección todavía permite editar horas y máximo por día.
  Está pendiente decidir si se bloquean para que el plan sea la única fuente.

## Motor

- `app/services/scheduler/engine.py`: MILP con variables `x` (materia/bloque),
  `y` (aula) y `q` (pares).
- `app/services/scheduler/constraints.py`: disponibilidad, bloques,
  solapamientos, aulas.
- El motor no distingue mañana/tarde: usa bloques con hora real.
- La hora cátedra configurada es **informativa**; manda la duración del bloque.
- Si un plan no entra en el esqueleto, la generación falla o la UI avisa.
- La disponibilidad docente es obligatoria: un docente sin franjas no se asigna.

## Backup y restauración

- Solo rol `master`, en **Ajustes de instancia**.
- Descarga: `GET /ajustes/base-datos.sql` con `pg_dump`.
- Restauración: `POST /ajustes/base-datos/restaurar`.
  - Sin “instalación limpia”: restaura sobre la base actual en una transacción.
  - Con “instalación limpia”: respalda la base actual, la borra, la recrea y
    restaura. Si falla, recupera el respaldo previo.
- El backup excluye las sentencias de `btree_gist` y limpia
  `transaction_timeout` / `\restrict` para compatibilidad entre versiones.
- El dump contiene usuarios y hashes de contraseñas: tratarlo como secreto.

## Convenciones

- Responder y escribir código/comentarios en español.
- Mantener el estilo visual existente (Outfit, glass, variables CSS).
- Los POST requieren `_csrf_token`; usar `csrf_token()` en formularios y el meta
  `csrf-token` para JS.
- Usar `colegio_actual()` para el colegio de la instancia.
- No exponer datos de otro colegio.
- No commitear sin pedido explícito del usuario.
- No modificar la base si el usuario pide solo análisis.
- Evitar dependencias nuevas; Chart.js está autoalojado.
- Los reportes usan el esquema existente; no agregar tablas para etiquetas.

## Estado actual

- Base local migrada a `plan_materia` por plan.
- Plan EEB: 13 materias cargadas, 43 h, cubre 7°, 8° y 9°.
- Tabla anterior disponible como `plan_materia_por_curso`.
- 10 secciones existen sin plan, turno ni plantilla asignados.
- El turno `JORNADA EXTENDIDA` tiene 40 bloques de clase; el plan EEB suma 43 h.
- 11 docentes, cada uno con una materia; 7 materias del plan no tienen docente.
- Ningún docente tiene disponibilidad cargada.
- La generación con los datos actuales **no es factible** hasta completar esos
  datos. La documentación no debe asumir que la demo genera.
- Los smoke tests dependen de una base con datos y no cubren el motor.

## Limitaciones conocidas

- No hay roles de solo lectura para docentes.
- No hay migraciones automáticas; se usan scripts SQL/Python.
- El motor no admite bloques triples.
- La carga docente entre turnos/versiones no se controla globalmente.
- La UI de áreas/planes está implementada; el reporte de distribución es por
  plan/grado, no una matriz de todos los grados a la vez.
- La pantalla de plan de sección todavía permite modificar horas.

## Producción

Checklist antes de publicar:

1. Backup de la base.
2. Revisar `.env`: `COLEGIO_ID`, `SECRET_KEY`, `SESSION_COOKIE_SECURE`,
   `USE_PROXY_FIX`, `FLASK_CONFIG`, `PG_DUMP_PATH`/`PSQL_PATH` si hace falta.
3. Parar la app.
4. Ejecutar la migración de `plan_materia` con backup.
5. Desplegar el código/UI que ya no usa `plan_materia.grado_id`.
6. Completar datos: plan, docentes, disponibilidad, plantilla y unidades
   académicas.
7. Generar un horario de prueba y validar 0 choques y horas exactas.
8. UAT con el colegio.
9. Servir con gunicorn (`wsgi.py`) detrás de nginx.
