# CONTEXT.md — Contexto funcional de Chronos

## Producto

Chronos genera y administra horarios escolares. El objetivo es que un colegio
pueda cargar su estructura, planes de estudio, docentes y disponibilidad, y
obtener un horario sin choques de profesores, aulas o secciones.

El cliente trabaja con:

- **Ciclos educativos**: E.E.B. (7°, 8°, 9°) y Nivel Medio (1°, 2°, 3°).
- **Planes**: por ejemplo EEB / Tercer Ciclo, BATIN y BATAN.
- **Doble escolaridad**: un mismo curso puede tener clases en la mañana y en la
  tarde. No se modela como dos turnos separados: se usa un turno “Doble
  escolaridad” y una plantilla de día completo.
- **Hora cátedra**: nominalmente 40 minutos, configurable por institución. En la
  práctica hay bloques de 30, 35 y 40 minutos; manda la hora real del bloque.

## Decisiones de modelado

1. **Un colegio por instancia**
   Cada instancia tiene `COLEGIO_ID` en el `.env`. No hay selector de colegios.
   La base PostgreSQL puede ser compartida, pero cada instancia ve solo su
   colegio.

2. **Ciclo = `nivel`**
   No se agregó una tabla nueva de ciclos: `nivel` cumple ese rol.

3. **Planes**
   - `plan_estudio` pertenece a un nivel y puede tener una especialidad.
   - Un nivel puede tener varios planes.
   - Un plan cubre uno o varios cursos mediante `plan_grado`.
   - La sección elige un plan con `seccion.plan_id`.
   - Un plan es el **currículo**: define las materias y las horas.

4. **Materias del plan**
   - `plan_materia` tiene clave `(plan_id, materia_id)`.
   - **No tiene `grado_id`**: las materias no se definen por curso.
   - Todos los cursos del plan heredan las mismas materias y horas.
   - Si en el futuro un curso necesitara horas distintas, se puede agregar una
     excepción por curso; hoy no existe.

5. **Áreas**
   - `area_conocimiento` es por colegio.
   - `materia.area_id` es la relación directa: cada materia pertenece a un área.
   - Si se necesita la misma materia en otra área, se crea otro registro.
   - El área se hereda de la materia; no se define por curso.

6. **Horas**
   - `plan_materia.horas_semanales` define las horas de la materia en el plan.
   - Al crear o sincronizar una sección, `seccion_materia` copia las materias y
     horas del plan.
   - `max_bloques_por_dia` limita cuántas veces puede aparecer una materia en un
     día.
   - El plan es la fuente de verdad. La pantalla de la sección todavía permite
     editar horas; está pendiente bloquearlo.

7. **Plantillas**
   - `plantilla_horario` pertenece a un turno.
   - `bloque` tiene día, número, inicio, fin y tipo (`clase`/`receso`).
   - Cada día puede tener una cantidad distinta de bloques.
   - No se guarda una “salida” aparte: la salida es el fin del último bloque.

## Flujo de uso

1. **Estructura**: años, niveles, grados, turnos, aulas y materias.
2. **Áreas y planes**: crear áreas, crear planes y asignarles cursos.
3. **Materias del plan**: cargar una sola vez las materias y horas del plan.
4. **Profesores**: materias habilitadas, carga máxima y disponibilidad.
5. **Plantillas**: esqueleto de cada ciclo, con días y bloques distintos.
6. **Unidades académicas / Secciones**: año, curso, plan, turno, plantilla y
   aula base. Al crearlas, copian las materias del plan.
7. **Plan de la sección**: profesor por materia y aula requerida. Las horas
   deberían venir del plan.
8. **Reglas**: restricciones pedagógicas.
9. **Horarios**: generar, revisar, fijar celdas y publicar.
10. **Reportes**: horario general, docentes y distribución de materias.

## Rutas principales

| Pantalla | Ruta |
|---|---|
| Dashboard | `/dashboard` |
| Áreas | `/areas` |
| Planes | `/planes` |
| Materias del plan | `/planes/<id>/materias` |
| Grados | `/grados` |
| Plan por curso (compatibilidad) | `/grados/<id>/plan` → redirige al plan |
| Profesores | `/profesores` |
| Disponibilidad | `/disponibilidad` |
| Plantillas | `/plantillas` |
| Especialidades | `/especialidades` |
| Unidades académicas / Secciones | `/secciones` |
| Horarios | `/horarios` |
| Horarios docentes | `/horarios/docentes` |
| Reportes | `/reportes` |
| Distribución | `/reportes/distribucion` |
| Ajustes de instancia | `/ajustes` |
| Descargar SQL | `/ajustes/base-datos.sql` |
| Restaurar SQL | `POST /ajustes/base-datos/restaurar` |
| Roles y menú | `/roles` |
| Configuración | `/configuracion` |

## Migración de materias por curso a por plan

La base anterior guardaba `plan_materia(plan_id, grado_id, materia_id)`.
La base actual guarda `plan_materia(plan_id, materia_id)`.

- Script: `scripts/migrar_plan_materias.py`.
- Sin `--apply` solo reporta.
- Con `--apply`:
  - valida conflictos de horas/máx/doble entre cursos;
  - genera un dump en `backups/`;
  - migra las materias a nivel de plan;
  - sincroniza `seccion_materia` de las secciones con plan;
  - conserva `plan_materia_por_curso` para rollback.
- Después de migrar, el código/UI debe dejar de usar `plan_materia.grado_id`.

## Backup y restauración

- Solo `master`, desde **Ajustes de instancia**.
- Descarga un dump SQL completo con `pg_dump`.
- La restauración puede ser:
  - sobre la base actual, en una transacción;
  - con “instalación limpia”, que respalda, borra y recrea la base.
- Si la restauración falla después de borrar, intenta recuperar el respaldo
  previo.
- El dump contiene hashes de contraseñas: es información sensible.
- Requiere `pg_dump` y `psql` en el servidor.

## Seguridad

- CSRF en todos los POST (`_csrf_token`).
- Cookies `HttpOnly`, `SameSite=Lax`, `Secure` en producción.
- Login limitado al colegio de la instancia.
- `/ajustes`, `/roles` y backup/restore: solo rol master.
- `/colegios` bloqueada: cada instancia sirve un colegio.
- Contraseñas con bcrypt.
- Sin recuperación de contraseña por email.

## Estado actual de la base local

La base local fue migrada a materias por plan. Estado:

```
Plan:          EEB (Tercer Ciclo)
Cursos:        7°, 8°, 9°
Materias:      13 en el plan
Horas:         43 h (la matriz del colegio muestra 47 h)
Secciones:     10, sin plan/turno/plantilla asignados
Docentes:      11, una materia cada uno
Disponibilidad: 0 franjas cargadas
Plantilla:     JORNADA EXTENDIDA, 40 bloques de clase
```

Con estos datos **no se puede generar** todavía:

- el plan de 43 h no entra en 40 bloques;
- 7 materias no tienen docente;
- ningún docente tiene disponibilidad;
- las secciones no están planificadas.

## Pendientes / decisiones abiertas

1. Corregir la diferencia de horas del plan EEB: 43 h en la base vs 47 h en la
   matriz.
2. Crear o ajustar la plantilla para que tenga capacidad para las 47 h.
3. Asignar docentes a las materias que faltan y cargar disponibilidad.
4. Planificar las 10 secciones con plan, turno y plantilla.
5. Decidir si la pantalla de plan de sección deja de permitir editar horas.
6. Roles de solo lectura para docentes.
7. UAT con el colegio.
8. Deploy con gunicorn/systemd/HTTPS y backups probados.
9. Carga docente entre turnos/versiones: el motor genera por versión y no
   controla la suma global de un docente en dos turnos.

## Glosario

- **Ciclo**: nivel educativo; agrupa cursos.
- **Curso / grado**: 7°, 8°, 9°, 1°, etc.
- **Plan**: currículo de uno o más cursos; define materias y horas.
- **Materia del plan**: fila de `plan_materia`; se comparte entre los cursos del
  plan.
- **Sección / unidad académica**: curso concreto de un año, por ejemplo 7° A.
- **Área**: agrupación de materias.
- **Plantilla**: esqueleto de bloques de un ciclo.
- **Bloque**: clase o receso con hora de inicio y fin.
- **Hora cátedra**: duración nominal configurable; no reemplaza la hora real del
  bloque.
