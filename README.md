# Container CPU & Memory Monitoring

A small stack that monitors the **CPU** and **memory** usage of a Docker container
in real time with **cAdvisor**, stores the metrics in **PostgreSQL**, and renders
time-series **graphs**.

## Architecture

Metrics flow in one direction:

```
app  ->  cAdvisor  ->  collector  ->  PostgreSQL
```

- **app** generates CPU and memory load
- **cAdvisor** exposes that container's metrics on port 8080
- **collector** samples them every few seconds and writes a row to PostgreSQL

The **grapher** runs on demand: it reads the stored rows and renders the
`cpu_usage.png` and `memory_usage.png` charts.

## Components

| Folder / Service | Description |
|---|---|
| `app/` | Workload that produces fluctuating CPU and memory load (busy/idle phases) |
| `cadvisor` (service) | Official cAdvisor image; collects per-container metrics |
| `db/` | PostgreSQL database + `init.sql` schema |
| `collector/` | Python service that periodically reads cAdvisor and writes to the database |
| `grapher/` | Python tool that reads the database and renders the CPU/memory graphs |
| `output/` | Generated graph PNGs are written here |

## Requirements

- Docker Engine + Docker Compose v2 (a Linux host or VM)

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker $USER   # then log out and back in
```

## Usage

### 1) Start the stack (app + cAdvisor + db + collector)

```bash
docker compose up -d --build
```

### 2) Verify it is running

```bash
docker compose ps                 # all services should be "running"
docker compose logs -f app        # shows BUSY / IDLE phases
docker compose logs -f collector  # shows CPU= ... MEM= ... lines
```

- cAdvisor UI: `http://localhost:8080`
- Rows in the database:
  ```bash
  docker compose exec db psql -U metrics -d metrics -c "SELECT count(*) FROM metrics;"
  docker compose exec db psql -U metrics -d metrics -c "SELECT * FROM metrics ORDER BY ts DESC LIMIT 5;"
  ```

### 3) Generate the graphs

After a few minutes of data (2–3 cycles, ~3–5 min recommended):

```bash
docker compose run --rm grapher
```

Writes `output/cpu_usage.png` and `output/memory_usage.png`, and prints summary
statistics (average / maximum CPU and memory). Re-running regenerates them from
all data collected so far.

### 4) Stop / clean up

```bash
docker compose down          # stop containers (data kept)
docker compose down -v       # also drop the database volume
```

## Database schema

`metrics` table — one row per sample:

| Column | Type | Description |
|---|---|---|
| `id` | BIGSERIAL | primary key |
| `ts` | TIMESTAMPTZ | timestamp |
| `container_name` | TEXT | container name / id |
| `cpu_percent` | DOUBLE | CPU usage (%, relative to one core) |
| `memory_bytes` | BIGINT | memory usage (bytes) |
| `memory_mb` | DOUBLE | memory usage (MB, generated) |

## Configuration

Environment variables in `docker-compose.yml`:

**app** (load pattern):
- `BUSY_SECONDS` (default 30): busy phase length
- `IDLE_SECONDS` (default 30): idle phase length
- `MEM_CHUNK_MB` (default 20): memory allocated per step
- `MEM_MAX_MB` (default 300): maximum memory allocated

**collector**:
- `INTERVAL` (default 5): seconds between samples

## How it works

- **app** — during the busy phase it runs CPU-bound math and gradually allocates
  memory; during the idle phase it frees the memory and sleeps. This produces a
  sawtooth pattern instead of a flat line.
- **collector** — resolves the target container's full ID via the Docker socket,
  then reads `container_cpu_usage_seconds_total` (cumulative CPU) and
  `container_memory_working_set_bytes` (memory) for that ID from cAdvisor's
  `/metrics` endpoint. CPU percent is the change in CPU seconds divided by the
  elapsed time.
- **grapher** — reads the table ordered by time and renders two line charts with
  matplotlib.

On cgroup v2 + systemd hosts, cAdvisor does not attach docker `name`/`image`
labels to its metrics — only the cgroup id (`.../docker-<id>.scope`). That is why
the collector matches by container ID (read from the Docker socket) rather than by
name. CPU percent can exceed 100% when the container uses more than one core
(100% = one fully used core), matching how `docker stats` reports it.
