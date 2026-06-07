"""Workload generator: alternates between CPU-intensive bursts and idle periods,
allocating then releasing memory so that CPU and memory usage form a visible
sawtooth pattern rather than a flat line."""

import math
import os
import random
import time


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


BUSY_SECONDS = env_int("BUSY_SECONDS", 30)
IDLE_SECONDS = env_int("IDLE_SECONDS", 30)
MEM_CHUNK_MB = env_int("MEM_CHUNK_MB", 20)
MEM_MAX_MB = env_int("MEM_MAX_MB", 300)


def cpu_burn(seconds):
    result = 0.0
    end = time.time() + seconds
    while time.time() < end:
        for _ in range(50_000):
            result += math.sqrt(random.random()) * math.sin(random.random())
    return result


def busy_phase():
    print(f"[BUSY ] {BUSY_SECONDS}s yoğun çalışma...", flush=True)
    blocks = []
    allocated_mb = 0
    end = time.time() + BUSY_SECONDS
    while time.time() < end:
        cpu_burn(0.5)
        if allocated_mb < MEM_MAX_MB:
            block = bytearray(MEM_CHUNK_MB * 1024 * 1024)
            # touch one byte per page so the memory is actually resident
            for i in range(0, len(block), 4096):
                block[i] = 1
            blocks.append(block)
            allocated_mb += MEM_CHUNK_MB
    print(f"[BUSY ] ~{allocated_mb} MB ayrıldı.", flush=True)
    blocks.clear()


def idle_phase():
    print(f"[IDLE ] {IDLE_SECONDS}s bekleme (bellek serbest bırakıldı).", flush=True)
    time.sleep(IDLE_SECONDS)


def main():
    print("Uygulama konteyneri başladı.", flush=True)
    print(
        f"BUSY={BUSY_SECONDS}s IDLE={IDLE_SECONDS}s "
        f"CHUNK={MEM_CHUNK_MB}MB MAX={MEM_MAX_MB}MB",
        flush=True,
    )
    cycle = 0
    while True:
        cycle += 1
        print(f"==== Döngü #{cycle} ====", flush=True)
        busy_phase()
        idle_phase()


if __name__ == "__main__":
    main()
