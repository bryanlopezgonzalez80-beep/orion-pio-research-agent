# Respaldo, restauración y simulacro de recuperación

Objetivo: poder reconstruir Orión desde cero sin perder investigaciones.
Hay dos bases que se respaldan por separado:

| Base | Qué guarda | Cómo se respalda |
|---|---|---|
| PostgreSQL (Render y Actions) | Corpus científico, fuentes, checkpoints | `scripts/backup_postgres.py` o el workflow semanal `postgres-backup.yml` |
| Cloudflare D1 (sitio) | Biblioteca personal, favoritos, colecciones, alertas | Exportar desde el sitio (`/api/hub` con tu sesión) o `wrangler d1 export` si tienes acceso |

## Respaldo manual de PostgreSQL

```bash
read -rs DATABASE_URL && export DATABASE_URL
PYTHONPATH=. .venv/bin/python scripts/backup_postgres.py --output-dir ~/Orion-Respaldos
unset DATABASE_URL
```

El script solo lee, verifica el archivo con `pg_restore --list`, exige la tabla
`papers`, guarda un `.sha256` y deja permisos 600.

## Respaldo semanal automático

`postgres-backup.yml` corre los domingos a las 9:30 UTC (5:30 a. m. en Puerto Rico).
Necesita dos secretos en GitHub (Settings → Secrets and variables → Actions):

- `DATABASE_URL`: ya existe para los radares.
- `BACKUP_PASSPHRASE`: una frase larga que solo tú conoces. Guárdala en tu gestor de contraseñas: sin ella el respaldo no se puede abrir.

El artefacto contiene solo el archivo cifrado (`.dump.gpg`) y su suma. Para descifrarlo:

```bash
gpg --decrypt orion_pio_AAAAMMDDTHHMMSSZ.dump.gpg > orion.dump
```

## Simulacro de recuperación (una vez al mes)

1. Descarga el último respaldo y descífralo.
2. Comprueba la suma: `shasum -a 256 -c orion_pio_*.dump.sha256`.
3. Restaura en una base aislada en tu Mac:
   ```bash
   brew install postgresql@17 && brew services start postgresql@17
   createdb orion_simulacro
   pg_restore --no-owner --dbname orion_simulacro orion.dump
   psql orion_simulacro -c "SELECT count(*) FROM papers;"
   ```
4. Arranca la API contra esa copia y abre `http://127.0.0.1:8000/health`:
   ```bash
   DATABASE_URL=postgresql://localhost/orion_simulacro .venv/bin/python -m uvicorn orion_api.main:app
   ```
5. Anota la fecha y el total de artículos. El simulacro pasa si el total coincide con producción y `/health` dice `"status":"ok"`.

**Detente si** el total no coincide, si `pg_restore` muestra errores o si `/health` no dice `postgres`.

## Reconstruir el servidor en otro proveedor

1. La imagen Docker (`Dockerfile`) corre igual en Render, Fly.io, Railway, un VPS o tu Mac.
2. `render.yaml` documenta el servicio de Render; sirve para crear un Blueprint nuevo.
3. Restaura PostgreSQL con `pg_restore` en el proveedor nuevo y cambia `DATABASE_URL`.
4. Actualiza la URL de la API en el sitio (`API_ORIGIN` en `lib/orion-api.server.ts`).

## Simulacro automático mensual

El workflow **Orion Restore Drill** corre el día 2 de cada mes (9:00 AM en Puerto Rico) y también se puede lanzar a mano. Descarga el último respaldo exitoso, lo descifra con `BACKUP_PASSPHRASE`, verifica su SHA-256, lo restaura en una base PostgreSQL temporal que desaparece al terminar, y comprueba que `papers` tiene datos y que el respaldo tiene como mucho 8 días. Si algo falla, GitHub te avisa por correo. Nunca se conecta a producción.

Probado aquí de punta a punta con PostgreSQL local: respaldo, cifrado, descifrado, restauración y verificación (27 artículos de prueba, 20 tablas).

## Verificación en vivo

**Orion Live Verification** (solo manual) prueba Crossref, ERIC, OpenAIRE y `/health` en producción, y deja una tabla en el resumen del workflow. No escribe nada.

## Minutos de GitHub Actions

**Orion Actions Usage** corre cada lunes y estima los minutos usados este mes en este repositorio. Si pasan el 80 % de 2,000, falla y te llega el correo. Ajustable con las variables `ORION_ACTIONS_MINUTES_LIMIT` y `ORION_ACTIONS_WARN_RATIO`. La cifra oficial está en Settings › Billing.
