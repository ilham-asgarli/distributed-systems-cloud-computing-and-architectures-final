"""Reads the monitored container's CPU and memory metrics from cAdvisor's
Prometheus endpoint and writes them to PostgreSQL at a fixed interval.

On cgroup v2 / systemd hosts cAdvisor does not attach docker name/image labels
to its metrics, only the cgroup id. The target container's full ID is therefore
resolved through the Docker socket and matched against the cgroup id (which
appears as .../docker-<id>.scope) in the /metrics output."""

import http.client
import json
import os
import socket
import sys
import time

import psycopg2
import requests


def env(name, default):
    return os.environ.get(name, default)


CADVISOR_URL = env("CADVISOR_URL", "http://cadvisor:8080").rstrip("/")
APP_CONTAINER = env("APP_CONTAINER", "workload_app")
DOCKER_SOCK = env("DOCKER_SOCK", "/var/run/docker.sock")
INTERVAL = int(env("INTERVAL", "5"))

DB_CONFIG = {
    "host": env("DB_HOST", "db"),
    "port": int(env("DB_PORT", "5432")),
    "dbname": env("DB_NAME", "metrics"),
    "user": env("DB_USER", "metrics"),
    "password": env("DB_PASSWORD", "metrics"),
}


class _UnixHTTPConnection(http.client.HTTPConnection):
    """HTTP over a Unix socket, used to talk to the Docker API."""

    def __init__(self, path):
        super().__init__("localhost")
        self._path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(10)
        sock.connect(self._path)
        self.sock = sock


def resolve_container_id():
    """Return the target container's full ID, waiting until it is available."""
    while True:
        try:
            conn = _UnixHTTPConnection(DOCKER_SOCK)
            conn.request("GET", f"/containers/{APP_CONTAINER}/json")
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
            if resp.status == 200:
                cid = json.loads(body)["Id"]
                print(f"[collector] Hedef konteyner: {APP_CONTAINER} (id={cid[:12]})", flush=True)
                return cid
            print(f"[collector] Konteyner bekleniyor... (HTTP {resp.status})", flush=True)
        except (OSError, ValueError, KeyError) as exc:
            print(f"[collector] Docker soketi bekleniyor... ({exc})", flush=True)
        time.sleep(2)


def connect_db():
    while True:
        try:
            conn = psycopg2.connect(**DB_CONFIG)
            conn.autocommit = True
            print("[collector] Veritabanına bağlanıldı.", flush=True)
            return conn
        except psycopg2.OperationalError as exc:
            print(f"[collector] DB bekleniyor... ({exc})", flush=True)
            time.sleep(2)


def _metric_value(line):
    """Value of a Prometheus sample, skipping a trailing timestamp if present."""
    idx = line.rfind("}")
    rest = (line[idx + 1:] if idx != -1 else line).split()
    return float(rest[0])


def fetch_stats(container_id):
    """Cumulative CPU seconds and memory bytes for the container, or None."""
    resp = requests.get(f"{CADVISOR_URL}/metrics", timeout=10)
    resp.raise_for_status()

    cpu_total = cpu_nolabel = cpu_percpu_sum = None
    mem_working = mem_usage = None

    for line in resp.text.splitlines():
        if line.startswith("#") or container_id not in line:
            continue
        if line.startswith("container_cpu_usage_seconds_total"):
            value = _metric_value(line)
            if 'cpu="total"' in line:
                cpu_total = value
            elif "cpu=" not in line:
                cpu_nolabel = value
            else:
                cpu_percpu_sum = (cpu_percpu_sum or 0.0) + value
        elif line.startswith("container_memory_working_set_bytes"):
            mem_working = _metric_value(line)
        elif line.startswith("container_memory_usage_bytes"):
            mem_usage = _metric_value(line)

    cpu_seconds = next((v for v in (cpu_total, cpu_nolabel, cpu_percpu_sum) if v is not None), None)
    mem_bytes = mem_working if mem_working is not None else mem_usage
    if cpu_seconds is None or mem_bytes is None:
        return None
    return {"cpu_seconds": cpu_seconds, "mem_bytes": int(mem_bytes)}


def wait_for_cadvisor(container_id):
    while True:
        try:
            if fetch_stats(container_id) is not None:
                print("[collector] cAdvisor hazır, metrikler okunuyor.", flush=True)
                return
            print("[collector] cAdvisor yanıt verdi ama henüz istatistik yok...", flush=True)
        except requests.RequestException as exc:
            print(f"[collector] cAdvisor bekleniyor... ({exc})", flush=True)
        time.sleep(2)


def main():
    print("[collector] Başlatılıyor.", flush=True)
    print(f"[collector] cAdvisor : {CADVISOR_URL}", flush=True)
    print(f"[collector] Konteyner: {APP_CONTAINER}", flush=True)
    print(f"[collector] Aralık   : {INTERVAL}s", flush=True)

    conn = connect_db()
    container_id = resolve_container_id()
    wait_for_cadvisor(container_id)

    insert_sql = (
        "INSERT INTO metrics (container_name, cpu_percent, memory_bytes) "
        "VALUES (%s, %s, %s)"
    )

    prev_cpu_seconds = None
    prev_time = None

    while True:
        loop_start = time.monotonic()
        try:
            stats = fetch_stats(container_id)
            if stats is None:
                print("[collector] İstatistik alınamadı, atlanıyor.", flush=True)
            elif prev_cpu_seconds is None:
                # first sample is only a reference point for the rate calculation
                prev_cpu_seconds = stats["cpu_seconds"]
                prev_time = time.monotonic()
                print("[collector] İlk ölçüm alındı (referans).", flush=True)
            else:
                now = time.monotonic()
                dt = now - prev_time
                dcpu = stats["cpu_seconds"] - prev_cpu_seconds
                cpu_percent = (dcpu / dt) * 100.0 if dt > 0 and dcpu >= 0 else 0.0
                prev_cpu_seconds = stats["cpu_seconds"]
                prev_time = now

                with conn.cursor() as cur:
                    cur.execute(insert_sql, (APP_CONTAINER, round(cpu_percent, 2), stats["mem_bytes"]))
                print(
                    f"[collector] {APP_CONTAINER}  "
                    f"CPU={cpu_percent:6.2f}%  "
                    f"MEM={stats['mem_bytes'] / 1048576:7.1f} MB",
                    flush=True,
                )
        except requests.RequestException as exc:
            print(f"[collector] cAdvisor hatası: {exc}", flush=True)
        except psycopg2.Error as exc:
            print(f"[collector] DB hatası: {exc}, yeniden bağlanılıyor...", flush=True)
            try:
                conn.close()
            except Exception:
                pass
            conn = connect_db()

        time.sleep(max(0.0, INTERVAL - (time.monotonic() - loop_start)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[collector] Durduruldu.", flush=True)
        sys.exit(0)
