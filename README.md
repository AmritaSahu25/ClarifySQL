
# ClarifySQL

### Text-to-SQL with a Clarification Engine

ClarifySQL is an AI-assisted database querying system designed to
detect ambiguity in natural-language questions and request
clarification before generating and executing SQL queries.

**Version:** 0.1.0

**Development status:** Phase 1 - Backend foundation

## Problem Statement

Traditional Text-to-SQL systems may generate syntactically valid
SQL queries that do not accurately represent the user's intent.

For example:

> Show me the best-selling products.

This question is ambiguous because "best-selling" could mean:

- Highest number of units sold
- Highest total revenue
- Highest number of orders

The proposed clarification engine will identify such ambiguity
and request additional information before executing a query.

## Project Objectives

- Convert natural-language questions into SQL.
- Detect ambiguous user intent.
- Ask meaningful clarification questions.
- Generate schema-aware SQL queries.
- Validate queries before execution.
- Restrict database access using least-privilege permissions.
- Measure query accuracy with and without clarification.

## Current Features

- FastAPI backend with interactive API documentation.
- Centralized configuration using Pydantic Settings.
- PostgreSQL connectivity through Psycopg 3.
- Restricted PostgreSQL application role.
- Environment-based credential management.
- Application and database health endpoints.
- Automatic database connection cleanup.
- Sanitized database connection exceptions.
- Database connectivity diagnostic script.
- Automated unit, integration and API tests.

The LLM integration, SQL generation and clarification engine
are planned features and are not implemented yet.

## Technology Stack

### Current Stack

| Technology | Purpose |
|---|---|
| Python 3.14.4 | Backend programming |
| PostgreSQL 19.0 | Relational database |
| FastAPI | REST API framework |
| Uvicorn | ASGI application server |
| Pydantic | Data validation |
| Pydantic Settings | Configuration management |
| Psycopg 3 | PostgreSQL connectivity |
| python-dotenv | Environment file support |
| Pytest | Automated testing |
| HTTPX2 | API testing support |
| Git | Version control |
| VS Code | Development environment |

Exact Python dependency versions are recorded in
`requirements.txt`.

### Planned Technologies

- Google Gemini - LLM integration
- SQLGlot - SQL parsing and validation
- Faker - Synthetic data generation
- Pandas - Data analysis and result processing
- Streamlit - User interface
- GitHub - Remote repository hosting

## Current Architecture

```mermaid
flowchart TD
    A[Browser or API Client] --> B[FastAPI]
    B --> C[Database Connection Module]
    C --> D[PostgreSQL]
    C --> E[Pydantic Settings]
    E --> F[Private Environment File]
    G[Pytest] --> B
    G --> C
    G --> E
```

The application uses a modular architecture that separates
configuration, database connectivity, API endpoints and tests.

## Proposed Query Workflow

```mermaid
flowchart TD
    A[Natural Language Question] --> B[Intent Analysis]
    B --> C{Ambiguous?}
    C -->|Yes| D[Ask Clarification]
    D --> B
    C -->|No| E[Generate SQL]
    E --> F[Validate SQL]
    F --> G{Safe and Valid?}
    G -->|Yes| H[Execute Query]
    G -->|No| I[Reject or Revise Query]
    H --> J[Display Results]
```

This workflow represents the planned system architecture,
not the currently implemented functionality.

## Project Structure

```text
ClarifySQL/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── core/
│   │   ├── __init__.py
│   │   └── config.py
│   └── db/
│       ├── __init__.py
│       └── connection.py
├── scripts/
│   └── check_db.py
├── tests/
│   ├── test_api.py
│   ├── test_config.py
│   └── test_connection.py
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

The private `.env` file and local `.venv` directory are excluded
from version control.

## Local Development Setup

### Prerequisites

- Python 3.14.4
- PostgreSQL 19.0
- Git
- PowerShell or a compatible terminal

The current environment has been tested on Windows 11.

### 1. Create a Virtual Environment

From the project root directory:

```powershell
python -m venv .venv
```

Activate the virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies

```powershell
python -m pip install -r requirements.txt
```

Verify dependency integrity:

```powershell
python -m pip check
```

### 3. Configure PostgreSQL

Skip database creation if the required database and application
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

### 4. Configure Environment Variables

Create the private environment file:

```powershell
Copy-Item .env.example .env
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

### 5. Verify Database Connectivity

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

### 6. Start the Backend Server

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The API is available locally at:

http://127.0.0.1:8000

Interactive API documentation:

http://127.0.0.1:8000/docs

Press Ctrl+C to stop the development server.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Application information |
| GET | `/health` | Application liveness |
| GET | `/health/db` | Database connectivity |
| GET | `/docs` | Swagger UI |
| GET | `/redoc` | ReDoc documentation |
| GET | `/openapi.json` | OpenAPI specification |

### Application Health

Request:

```http
GET /health
```

Successful response - HTTP 200:

```json
{
  "status": "ok"
}
```

### Database Health

Request:

```http
GET /health/db
```

Successful response - HTTP 200:

```json
{
  "status": "ok",
  "database": "reachable"
}
```

Database connection failure - HTTP 503:

```json
{
  "detail": "Database service unavailable."
}
```

Application liveness is independent of database availability.

## Automated Testing

Run the complete test suite:

```powershell
python -m pytest -v
```

Run individual test suites:

```powershell
python -m pytest tests/test_config.py -v
python -m pytest tests/test_connection.py -v
python -m pytest tests/test_api.py -v
```

### Verified Individual Test Results

| Test Category | Test Cases | Passed |
|---|---:|---:|
| Configuration unit tests | 15 | 15 |
| Database integration tests | 4 | 4 |
| API endpoint tests | 7 | 7 |
| Total | 26 | 26 |

The database integration tests and successful database health
test require a running PostgreSQL development database.

The Uvicorn server is not required for automated API testing.

These counts describe verified individual test suites.
They do not represent a measured code coverage percentage.

## Security Measures

- Dedicated non-superuser application role.
- Restricted database and schema privileges.
- Private credentials stored outside version control.
- Sensitive configuration masked using Pydantic SecretStr.
- Sanitized database connection exceptions.
- Controlled API error responses.
- Automatic database connection cleanup.
- Parameterized SQL support through Psycopg.
- Git exclusions for private environment files and caches.

SecretStr provides masking rather than encryption.
The private environment file contains plaintext credentials.

## Development Roadmap

| Phase | Description | Status |
|---|---|---|
| 0 | Project planning and architecture | Completed |
| 1 | Development and backend foundation | Final verification |
| 2 | Database schema and synthetic data | Planned |
| 3 | Baseline Text-to-SQL with LLM | Planned |
| 4 | Ambiguity detection and clarification | Planned |
| 5 | SQL validation and execution security | Planned |
| 6 | API integration and session management | Planned |
| 7 | Frontend development | Planned |
| 8 | Benchmarking and performance evaluation | Planned |
| 9 | Comprehensive testing and edge cases | Planned |
| 10 | Documentation, deployment and portfolio | Planned |

## Planned Evaluation Metrics

The completed project will compare baseline Text-to-SQL
against clarification-assisted Text-to-SQL using:

- Query execution accuracy
- Intent resolution accuracy
- Ambiguity detection precision and recall
- Clarification frequency
- Successful query execution rate
- Response latency

No benchmark results have been collected yet.

## Known Limitations

- The clarification engine is not implemented yet.
- Business database tables and synthetic data are pending.
- LLM integration and SQL generation are pending.
- Comprehensive SQL execution restrictions are pending.
- Table-level read-only permissions are pending.
- API authentication and connection pooling are not implemented.
- Deployment and frontend development are pending.

This version is intended for local development rather than
production use.

## Project Purpose

ClarifySQL is a software engineering portfolio project focused
on backend development, relational databases, AI-assisted query
generation, application security and measurable evaluation.
