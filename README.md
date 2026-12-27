# da3Dalus CAD Modelling Service

## Introduction

### Purpose

The **da3Dalus CAD Modelling Service** is a RESTful API service that provides parametric CAD modelling and aerodynamic analysis capabilities for aircraft design. It combines CAD generation using CadQuery with aerodynamic simulation using Aerosandbox, enabling automated aircraft design workflows.

### What It Provides

- **Parametric Aircraft Modelling**: Create and manage aircraft configurations including wings, fuselages, and complete assemblies
- **CAD Generation**: Generate 3D CAD models (STEP files) from parametric definitions
- **Aerodynamic Analysis**: Perform vortex lattice method (VLM) analysis, stability analysis, and parameter sweeps
- **Operating Point Analysis**: Calculate aerodynamic performance at specific flight conditions
- **3D Visualization**: Generate streamline plots and three-view diagrams
- **Model Context Protocol (MCP) Server**: Exposes all API endpoints as MCP tools for AI agent integration

### Technology Stack

- **FastAPI**: Modern web framework for building APIs
- **CadQuery**: Parametric CAD scripting in Python
- **Aerosandbox**: Aerodynamic analysis toolkit
- **SQLAlchemy**: Database ORM for persistence
- **FastMCP 3.0**: Model Context Protocol server integration

---

## Launching the Application

### Option 1: Using Poetry (Local Development)

Poetry is the recommended way for local development with hot-reload capabilities.

#### Prerequisites

- Python 3.14
- Poetry installed (`curl -sSL https://install.python-poetry.org | python3 -`)

#### Steps

1. **Install dependencies:**
   ```bash
   poetry install
   ```

2. **Activate the virtual environment:**
   ```bash
   poetry shell
   ```

3. **Run the application:**
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

4. **Alternative: Using VS Code debugger:**
   - Open the project in VS Code
   - Press `F5` or select "FastAPI: app.main" from the Run and Debug panel
   - The application will start with debugging enabled

#### Fresh Local Database

The backend uses `SQLALCHEMY_DATABASE_URL` for both the application and
Alembic. If the variable is unset, it defaults to the local SQLite database
`sqlite:///./db/test.db`.

1. **Create a local environment file:**
   ```bash
   cp -f .env.example .env
   ```

2. **Create the database directory if it does not exist:**
   ```bash
   mkdir -p db
   ```

3. **Optional: reset the local SQLite database:**
   ```bash
   rm -f db/test.db
   ```

4. **Apply all database migrations:**
   ```bash
   poetry run alembic upgrade head
   ```

5. **Start the backend:**
   ```bash
   poetry run uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
   ```

On startup, the app also runs an idempotent seed step for the default component
types, so a migrated fresh database is ready to use immediately.

To use another database, set `SQLALCHEMY_DATABASE_URL` in `.env` or in your
shell before running Alembic and the app, for example:

```bash
export SQLALCHEMY_DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/da3dalus
poetry run alembic upgrade head
poetry run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend (Next.js)

The frontend is a Next.js application located in `frontend/`.

#### Prerequisites

- Node.js 18+ and npm

#### Steps

1. **Install dependencies:**
   ```bash
   cd frontend && npm install
   ```

2. **Start the development server:**
   ```bash
   npm run dev
   ```

   The frontend will be available at `http://localhost:3000`.

3. **Backend connection:**
   The frontend connects to the backend at `http://localhost:8001` by default.
   To use a different backend URL, set the environment variable:
   ```bash
   NEXT_PUBLIC_API_URL=http://localhost:9000 npm run dev
   ```

### Optional: OpenVSP `.vsp3` Importer

The OpenVSP importer (epic gh-637) lets users seed an aircraft model
from an OpenVSP `.vsp3` file. It depends on the `openvsp` Python
package, which is **not** installed by `poetry install` because the
official wheel does not match our Python version at the time of
writing.

If you need the importer, see
[`docs/md/openvsp-import-setup.md`](docs/md/openvsp-import-setup.md)
for the three supported install paths (PyPI wheel when available,
build from source, Docker microservice). Without it, the application
runs normally; the import endpoint reports an actionable install
hint when called.

### Option 2: Using Docker Compose (Production)

Docker Compose provides a containerized environment with all dependencies pre-installed.

#### Prerequisites

- Docker and Docker Compose installed

#### Steps

1. **Build the image:**
   ```bash
   docker compose build
   ```

2. **Start the service:**
   ```bash
   docker compose up -d
   ```

3. **View logs:**
   ```bash
   docker compose logs -f aero-cad-service
   ```

4. **Stop the service:**
   ```bash
   docker compose down
   ```

The service will be available at `http://localhost:8086` (mapped to internal port 8000).

---

## Testing and Documentation

### API Documentation

Once the application is running, you can access the interactive API documentation:

- **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
  - Interactive API documentation with "Try it out" functionality
  - Complete endpoint descriptions and request/response schemas

- **ReDoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)
  - Alternative, more detailed API documentation

- **OpenAPI Schema**: [http://localhost:8000/openapi.json](http://localhost:8000/openapi.json)
  - Machine-readable API specification

### Testing MCP with MCP Inspector

The application exposes a Model Context Protocol (MCP) server that can be tested using the MCP Inspector.

#### Install MCP Inspector

```bash
npm install -g @modelcontextprotocol/inspector
```

#### Launch MCP Inspector

1. **Start the application** (using Poetry or Docker)

2. **Run MCP Inspector:**
   ```bash
   mcp-inspector http://localhost:8000/mcp
   ```

3. **Access the Inspector UI:**
   - Open your browser to the URL shown in the terminal (typically `http://localhost:5173`)
   - The inspector will connect to your MCP server via Streamable HTTP

4. **Test MCP Tools:**
   - Browse available tools (all API endpoints are exposed as MCP tools)
   - Test tool invocations with different parameters
   - View responses and schemas

#### MCP Endpoints

- **Streamable HTTP**: `http://localhost:8000/mcp`
- MCP is mounted into the same FastAPI app as the REST API, so both run on one host/port.

#### MCP Client Configuration Example

For Claude Desktop or other MCP clients:

```json
{
  "mcpServers": {
    "da3dalus-cad": {
      "type":"streamable-http",
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

---

## Architecture

### API Versioning

The service uses API versioning with both v1 and v2 endpoints:

- **v2** (current): Main API with full MCP support
  - `/aeroplanes/` - Aircraft management
  - `/operating_points/` - Flight condition definitions
  - `/aeroplanes/{id}/wings/` - Wing analysis
  - CAD generation and aerodynamic analysis endpoints

### Key API Endpoints

- **Health Check**: `GET /health`
- **Aeroplane CRUD**: `POST|GET|PUT|DELETE /aeroplanes/`
- **Wing Analysis**: `POST /aeroplanes/{id}/wings/{name}/{analysis_tool}`
- **Operating Point Analysis**: `POST /aeroplanes/{id}/operating_point/{tool}`
- **Stability Analysis**: `GET /aeroplanes/{id}/stability_summary`
- **CAD Export**: Various endpoints for STEP file generation

---

## Development

### Running Tests

```bash
poetry run pytest
```

Or use the included shell script:

```bash
./run_all_tests.sh
```

### Airfoil release states (gh-1583)

Airfoils live in the `airfoils` table. Each has a `content_hash` (of its contour) and a
`release_state`: `in_work` (changeable) or `closed` (closed for change, never reopened).

| REST | MCP tool | What it does |
|---|---|---|
| `GET /airfoils` | | every airfoil: `airfoil_name`, `content_hash`, `release_state` |
| `GET /airfoils/{name}/known` | `is_airfoil_known` | `airfoil_name`, `known`, `content_hash`, `release_state` |
| `POST /airfoils/datfile?overwrite=&closed=` | `upload_airfoil_datfile` | creates an airfoil in work, or closed with `closed=true`; the same name and contour is a no-op; `overwrite` replaces only an airfoil in work (its stored low-Re data is dropped and recomputed, the aircraft that use it are flagged for recomputation) |
| `POST /airfoils/{name}/close` | `close_airfoil` | in work to closed; idempotent; 404 if unknown |
| `GET /airfoils/{name}/datfile` | | a download URL of the `.dat` rendered from the table |

A version (`POST /aeroplanes/{id}/snapshot`, and the automatic snapshot before a spar insert)
needs every airfoil of the aircraft closed; otherwise it is refused with 409 and writes nothing.

### Airfoil low-Re suitability backfill (gh-821)

The low-Re airfoil suitability feature (endpoint `GET /airfoils/db/suitability`,
surfaced in the workbench airfoil preview) reads **precomputed** NeuralFoil
metrics from the `airfoil_geometry` and `airfoil_low_re_polar` tables. New
airfoils imported via `POST /airfoils/import` are scored automatically by a
background job, but the **existing** airfoil library must be backfilled once:

```bash
# 1. apply the migration (creates the two low-Re tables)
poetry run alembic upgrade head

# 2. score every airfoil in the DB across the absolute Re grid
poetry run python scripts/backfill_airfoil_low_re.py
```

The backfill is **idempotent** — re-running it skips airfoils already scored
with the current NeuralFoil model size (pass `--force` to recompute all). It
uses `model_size="xxxlarge"` and the 13-point Re grid (40k–750k) from
`app/settings.py` (`low_re_*`). Until the backfill has run, the suitability
endpoint returns empty results for existing airfoils and the UI shows a
"no low-Re data" placeholder.

> **Note:** restart the API after the migration — `uvicorn --reload` does not
> re-register the import-hook / background-job wiring.

### Project Structure

```
app/
├── api/           # API endpoints (v1 and v2)
├── converters/    # Data converters between formats
├── core/          # Core business logic
├── db/            # Database configuration
├── models/        # SQLAlchemy models
├── schemas/       # Pydantic schemas
└── services/      # Business logic services

cad_designer/      # CAD generation modules
components/        # Reusable aircraft components
Avl/              # AVL analysis integration
docs/             # Documentation (asciidoctor)
```

### Building Documentation

The project documentation is written in AsciiDoctor format:

```bash
make doc
```

Generated documentation will be available in the `docs/html/` directory.

### Environment Variables

- `BROWSER_PATH`: Path to Chromium browser for rendering (default: `/usr/bin/chromium-browser`)
- `QT_QPA_PLATFORM`: Set to `offscreen` for headless rendering

---

## Platform Support

The application supports multiple platforms with conditional dependencies:

- **macOS (arm64/x86_64)**: Full support including CadQuery, Aerosandbox, and visualization
- **Linux (amd64)**: Full support
- **Linux (aarch64)**: Full support in Docker (CadQuery and visualization tools excluded in poetry.toml due to availability)

Platform-specific dependencies are handled via environment markers in [pyproject.toml](pyproject.toml).

---

## License

[Your License Here]

## Contributors

Marc Szymanski (marc.szymanski@mac.com)
