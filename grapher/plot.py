"""Reads the collected metrics from PostgreSQL and renders CPU and memory
time-series graphs as PNG files."""

import os
import sys

import matplotlib

matplotlib.use("Agg")  # headless backend
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import psycopg2


def env(name, default):
    return os.environ.get(name, default)


DB_CONFIG = {
    "host": env("DB_HOST", "localhost"),
    "port": int(env("DB_PORT", "5432")),
    "dbname": env("DB_NAME", "metrics"),
    "user": env("DB_USER", "metrics"),
    "password": env("DB_PASSWORD", "metrics"),
}

OUTPUT_DIR = env("OUTPUT_DIR", "/output")


def fetch_metrics():
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ts, cpu_percent, memory_mb FROM metrics ORDER BY ts ASC")
            return cur.fetchall()
    finally:
        conn.close()


def print_summary(times, cpu, mem):
    print("\n==== Özet İstatistikler ====")
    print(f"Toplam kayıt        : {len(times)}")
    print(f"İlk / son kayıt     : {times[0]}  ->  {times[-1]}")
    print(f"CPU  (ort / maks)   : {sum(cpu) / len(cpu):.2f}% / {max(cpu):.2f}%")
    print(f"Bellek (ort / maks) : {sum(mem) / len(mem):.1f} MB / {max(mem):.1f} MB")
    print("============================\n")


def plot_series(times, values, title, ylabel, color, path):
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(times, values, color=color, linewidth=1.5, marker="o", markersize=3)
    ax.fill_between(times, values, color=color, alpha=0.15)
    ax.set_title(title, fontsize=14, fontweight="bold")
    ax.set_xlabel("Zaman")
    ax.set_ylabel(ylabel)
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    print(f"[grapher] Kaydedildi: {path}")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    rows = fetch_metrics()
    if not rows:
        print("[grapher] Veritabanında kayıt yok. Önce sistemi bir süre çalıştırın.")
        sys.exit(1)

    times = [r[0] for r in rows]
    cpu = [float(r[1]) for r in rows]
    mem = [float(r[2]) for r in rows]

    print_summary(times, cpu, mem)
    plot_series(times, cpu, "CPU Kullanımı - Zaman Grafiği", "CPU Kullanımı (%)",
                "#d62728", os.path.join(OUTPUT_DIR, "cpu_usage.png"))
    plot_series(times, mem, "Bellek Kullanımı - Zaman Grafiği", "Bellek Kullanımı (MB)",
                "#1f77b4", os.path.join(OUTPUT_DIR, "memory_usage.png"))


if __name__ == "__main__":
    main()
