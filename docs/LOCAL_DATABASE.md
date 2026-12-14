# Optional PostgreSQL health setup

Use this Windows PowerShell guide only for the development health check with PostgreSQL 19. Start in the repository root after the [Python setup](../README.md#quick-start). Activate the environment with `.\.venv\Scripts\Activate.ps1`. The stock query flow and the fixture demo can run without this setup.

These steps create a database and restrict access. Obtain approval for the target and privilege changes first. For business tables and isolated tests see [database setup](DATABASE_SETUP.md).

## Configure PostgreSQL

Obtain explicit approval before database administration or privilege changes. Skip database creation if the required database and application
role have already been configured.

Connect using a PostgreSQL administrator account:

```powershell
psql -h localhost -p 5432 -U postgres -d postgres
```

Execute the following SQL statements individually:

```sql
CREATE DATABASE clarifysql_dev;

CREATE ROLE clarifysql_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
```

Set a strong, unique application password using the following
psql meta-command:

```text
\password clarifysql_app
```

Configure database permissions:

```sql
REVOKE ALL PRIVILEGES ON DATABASE clarifysql_dev FROM PUBLIC;

GRANT CONNECT ON DATABASE clarifysql_dev TO clarifysql_app;
```

Switch to the development database using the psql meta-command:

```text
\c clarifysql_dev
```

Configure schema permissions:

```sql
REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO clarifysql_app;
```

Exit the PostgreSQL shell:

```text
\q
```

## Configure Environment Variables

Create the private environment file:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Do not overwrite an existing configured `.env` file.

Update `DB_PASSWORD` in `.env` with the application role password.

The default development configuration is:

| Variable | Value |
|---|---|
| APP_NAME | ClarifySQL |
| APP_ENV | development |
| APP_DEBUG | false |
| DB_HOST | localhost |
| DB_PORT | 5432 |
| DB_NAME | clarifysql_dev |
| DB_USER | clarifysql_app |
| DB_PASSWORD | Private application password |
| DB_CONNECT_TIMEOUT | 5 |

Operating-system environment variables take precedence over
values in `.env`.

Never commit actual credentials.

## Verify Database Connectivity

```powershell
python -m scripts.check_db
```

Expected output:

```text
[SUCCESS] PostgreSQL connection established.
Database: clarifysql_dev
Connected as: clarifysql_app
Connection test: PASSED
```


Start the [stock server](STREAMLIT.md#stock-offline-workflow). `GET /health` checks application liveness independently. `GET /health/db` runs a fixed `SELECT 1` and returns HTTP 200 when reachable or HTTP 503 on connection or configuration failure. This check does not verify the six analytics tables.
