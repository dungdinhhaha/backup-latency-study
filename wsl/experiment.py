"""Thi nghiem shop vs sao luu, chay tung dot, tiep tuc duoc sau khi loi.

  experiment.py gate <so_luong> [giay]   mot lan do thu, xem 2 nhan co day khong
  experiment.py run [ngan_sach_giay]     chay cac lan con thieu trong ngan sach thoi gian
  experiment.py status
"""
import csv
import json
import os
import random
import subprocess
import os
import sys
import threading
import time
from pathlib import Path

import psycopg

HOME = Path.home() / "shop"
OUT = Path("/mnt/d/DevOps/project-shop-backup/auto")
CSV = OUT / "results.csv"
STATE = OUT / "state.json"
PGBIN = "/usr/lib/postgresql/18/bin"
SERVER_CORES = "0,1"
LOAD_CORES = os.environ.get("LOAD_CORES", "4-7")
RATE = int(os.environ.get("RATE", "800"))
DUR = int(os.environ.get("DUR", "60"))
FIELDS = ["id", "part", "config", "comp", "streams", "weight", "rep", "time", "rate", "dur",
          "rps", "p50", "p95", "p99", "fail_pct", "dropped", "core_busy_pct",
          "shop_cpu_s", "bk_cpu_s", "dumps_per_min",
          "psi_cpu_pct", "psi_io_pct", "psi_mem_pct", "bk_psi_cpu_pct"]


LOAD_SCRIPT = "load.js"
LOAD_ENV = []
SLICE_ARGS = []  # vd ["--slice=lab.slice"] de shop va sao luu chung mot tran RAM


def sh(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


def cgroup_of(unit):
    path = sh("systemctl", "--user", "show", "-p", "ControlGroup", "--value", unit).stdout.strip()
    if not path or path == "/":
        raise RuntimeError(f"khong tim thay cgroup cua {unit}")
    return Path("/sys/fs/cgroup" + path)


def cpu_usec(cg):
    for line in (cg / "cpu.stat").read_text().splitlines():
        if line.startswith("usage_usec"):
            return int(line.split()[1])
    raise RuntimeError("cpu.stat khong co usage_usec")


def psi_total(cg, res):
    f = cg / f"{res}.pressure"
    if not f.exists():
        return None
    return int(f.read_text().split("\n")[0].split("total=")[1])


def core_ticks():
    busy = total = 0
    for line in Path("/proc/stat").read_text().splitlines():
        p = line.split()
        if p[0] in ("cpu0", "cpu1"):
            v = [int(x) for x in p[1:9]]
            total += sum(v)
            busy += sum(v) - v[3] - v[4]
    return busy, total


def healthy():
    return sh("curl", "-sf", "-m", "3", "http://127.0.0.1:8080/healthz").returncode == 0


def ensure_shop(restart=False):
    if not restart and healthy():
        return
    sh("systemctl", "--user", "stop", "shop.scope")
    sh("systemctl", "--user", "reset-failed")
    time.sleep(3)
    log = open(HOME / "serve.log", "w")
    subprocess.Popen(["systemd-run", "--user", "--scope", *SLICE_ARGS, "--unit=shop", "taskset", "-c", SERVER_CORES,
                      "bash", str(HOME / "shop_stack.sh"), "serve"],
                     stdout=log, stderr=log, start_new_session=True)
    for _ in range(60):
        time.sleep(1)
        if healthy():
            return
    raise RuntimeError("shop khong len: " + (HOME / "serve.log").read_text()[-800:])


BACKUP_LOOP = r"""#!/bin/bash
# $1 = so luong song song, $2 = cach nen, $3 = file dem so ban sao luu xong
N=$1; COMP=$2; COUNT=$3
case "$COMP" in
  gzip) C="gzip -c" ;;
  gzip1) C="gzip -1 -c" ;;
  none) C="cat" ;;
esac
for i in $(seq 1 "$N"); do
  ( set -o pipefail
    while true; do
      if /usr/lib/postgresql/18/bin/pg_dump -h /tmp -p 5433 -U postgres postgres | $C >/dev/null; then
        echo x >> "$COUNT"
      else
        echo e >> "$COUNT.err"; sleep 1
      fi
    done ) &
done
wait
"""


def start_backup(unit, weight, streams, comp):
    loop = HOME / "backup_loop.sh"
    loop.write_text(BACKUP_LOOP)
    count = HOME / "bk" / f"{unit}.count"
    count.parent.mkdir(exist_ok=True)
    for f in (count, Path(str(count) + ".err")):
        f.unlink(missing_ok=True)
    count.touch()
    proc = subprocess.Popen(["systemd-run", "--user", "--scope", *SLICE_ARGS, f"--unit={unit}", "-p", f"CPUWeight={weight}",
                             "taskset", "-c", SERVER_CORES, "bash", str(loop), str(streams), comp, str(count)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(3)
    cg = cgroup_of(unit + ".scope")
    real = (cg / "cpu.weight").read_text().strip()
    if real != str(weight):
        raise RuntimeError(f"cpu.weight = {real}, muon {weight}")
    return proc, cg, count


def stop_backup(unit, proc):
    sh("systemctl", "--user", "stop", unit + ".scope")
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


def measure(item, dur):
    ensure_shop()
    shop = cgroup_of("shop.scope")
    unit = f"bk-{item['id']}-{int(time.time())}"
    proc = bk = count = mover = None
    summary = HOME / "res" / "auto.json"
    summary.parent.mkdir(exist_ok=True)
    summary.unlink(missing_ok=True)
    try:
        t_bk = time.time()
        if item["config"] != "none":
            proc, bk, count = start_backup(unit, item["weight"], item["streams"], item["comp"])
            if item.get("move"):
                mover = Mover(bk)
                mover.start()
                time.sleep(3)
        else:
            time.sleep(3)
        psi0 = {r: psi_total(shop, r) for r in ("cpu", "io", "memory")}
        bpsi0 = psi_total(bk, "cpu") if bk else None
        s0, b0 = cpu_usec(shop), (cpu_usec(bk) if bk else 0)
        busy0, tot0 = core_ticks()
        done0 = len(count.read_text().split()) if count else 0
        t0 = time.time()
        k6 = sh("taskset", "-c", LOAD_CORES, str(HOME / "k6"), "run", "-q",
                "-e", f"RATE={RATE}", "-e", f"DURATION={dur}s",
                *LOAD_ENV, "--summary-export", str(summary), str(HOME / LOAD_SCRIPT), timeout=dur + 90)
        wall = time.time() - t0
        busy1, tot1 = core_ticks()
        s1, b1 = cpu_usec(shop), (cpu_usec(bk) if bk else 0)
        psi1 = {r: psi_total(shop, r) for r in ("cpu", "io", "memory")}
        bpsi1 = psi_total(bk, "cpu") if bk else None
        done1 = len(count.read_text().split()) if count else 0
        if count and Path(str(count) + ".err").exists():
            raise RuntimeError("pg_dump bi loi trong lan do")
        if not summary.exists():
            raise RuntimeError("k6 khong xuat ket qua: " + k6.stderr[-500:])
        m = json.loads(summary.read_text())["metrics"]
        if mover:
            if mover.error or not mover.moved:
                raise RuntimeError(f"khong chuyen duoc backend: {mover.error}")
            print(f"   da chuyen {len(mover.moved)} backend pg_dump sang nhom sao luu", flush=True)
    finally:
        if mover:
            mover.halt.set()
        if proc:
            stop_backup(unit, proc)
    d = m["http_req_duration"]

    def pct(a, b):
        return "" if a is None or b is None else round((b - a) / (wall * 1e6) * 100, 2)

    item = {k: v for k, v in item.items() if k != "move"}
    extra = {}
    for name in ("order", "history"):
        if name + "_p99" in FIELDS:
            extra[name + "_p99"] = round(m.get("http_req_duration{name:%s}" % name, {}).get("p(99)", -1), 2)
    return dict(item, **extra, time=time.strftime("%H:%M:%S"), rate=RATE, dur=dur,
                rps=round(m["http_reqs"]["rate"], 1), p50=round(d["med"], 2),
                p95=round(d["p(95)"], 2), p99=round(d["p(99)"], 2),
                fail_pct=round(m["http_req_failed"].get("value", 0) * 100, 3),
                dropped=m.get("dropped_iterations", {}).get("count", 0),
                core_busy_pct=round((busy1 - busy0) / max(tot1 - tot0, 1) * 100, 1),
                shop_cpu_s=round((s1 - s0) / 1e6, 2), bk_cpu_s=round((b1 - b0) / 1e6, 2),
                dumps_per_min=round((done1 - done0) / wall * 60, 1) if count else "",
                psi_cpu_pct=pct(psi0["cpu"], psi1["cpu"]), psi_io_pct=pct(psi0["io"], psi1["io"]),
                psi_mem_pct=pct(psi0["memory"], psi1["memory"]), bk_psi_cpu_pct=pct(bpsi0, bpsi1))


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {"streams": 2, "failures": {}}


def plan(streams):
    rng = random.Random(20261223)
    items = []

    def add(part, config, weight, comp, rep):
        items.append({"id": f"{part}-{config}-{rep}", "part": part, "config": config, "comp": comp,
                      "streams": 0 if config == "none" else streams, "weight": weight, "rep": rep})

    for rep in range(1, 11):
        block = [("none", ""), ("w100", 100), ("w50", 50), ("w10", 10), ("w1", 1)]
        rng.shuffle(block)
        for config, weight in block:
            add("p1", config, weight, "" if config == "none" else "gzip", rep)
    for rep in range(1, 6):
        block = ["none", "gzip", "gzip1"]
        rng.shuffle(block)
        for comp in block:
            add("p2", "nen-" + comp, 100, comp, rep)
    # p3 (them sau khi xem p2): gzip -1 la truong hop xau nhat. So CPUWeight va viec
    # chuyen backend PostgreSQL cua pg_dump sang nhom sao luu.
    for rep in range(1, 6):
        block = [("g1-w100", 100, False), ("g1-w1", 1, False), ("g1-w1-move", 1, True)]
        rng.shuffle(block)
        for config, weight, move in block:
            add("p3", config, weight, "gzip1", rep)
            items[-1]["move"] = move
    return items


class Mover(threading.Thread):
    """Chuyen moi backend PostgreSQL cua pg_dump sang cgroup sao luu."""

    def __init__(self, cg):
        super().__init__(daemon=True)
        self.cg, self.moved, self.error, self.halt = cg, set(), None, threading.Event()

    def run(self):
        try:
            with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
                while not self.halt.is_set():
                    for (pid,) in c.execute("select pid from pg_stat_activity where application_name='pg_dump'"):
                        if pid not in self.moved:
                            try:
                                (self.cg / "cgroup.procs").write_text(str(pid))
                                self.moved.add(pid)
                            except ProcessLookupError:
                                pass
                    self.halt.wait(0.2)
        except Exception as e:
            self.error = e


def done_ids():
    if not CSV.exists():
        return set()
    with open(CSV) as f:
        return {r["id"] for r in csv.DictReader(f)}


def append(row):
    new = not CSV.exists()
    with open(CSV, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def show(r):
    print(f"{r['time']} {r['id']:<18} p50={r['p50']} p99={r['p99']} drop={r['dropped']} busy={r['core_busy_pct']}% "
          f"shop={r['shop_cpu_s']}s bk={r['bk_cpu_s']}s dumps/min={r['dumps_per_min']} "
          f"psi cpu/io/mem={r['psi_cpu_pct']}/{r['psi_io_pct']}/{r['psi_mem_pct']}", flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    state = load_state()
    if cmd == "gate":
        streams = int(sys.argv[2])
        dur = int(sys.argv[3]) if len(sys.argv) > 3 else 30
        ensure_shop(restart=True)
        for item in ({"id": "gate-none", "config": "none", "comp": "", "streams": 0, "weight": "", "rep": 0, "part": "gate"},
                     {"id": "gate-w100", "config": "w100", "comp": "gzip", "streams": streams, "weight": 100, "rep": 0, "part": "gate"}):
            show(measure(item, dur))
        return
    if cmd == "status":
        print(f"xong {len(done_ids())}/{len(plan(state['streams']))}, streams={state['streams']}, loi={state['failures']}")
        return
    budget = int(sys.argv[2]) if len(sys.argv) > 2 else 500
    start = time.time()
    ensure_shop()
    for item in plan(state["streams"]):
        if item["id"] in done_ids() or state["failures"].get(item["id"], 0) >= 3:
            continue
        if time.time() - start > budget - (DUR + 20):
            break
        try:
            row = measure(item, DUR)
            append(row)
            show(row)
        except Exception as e:  # ghi lai, khoi dong lai shop, lan sau thu lai
            state["failures"][item["id"]] = state["failures"].get(item["id"], 0) + 1
            STATE.write_text(json.dumps(state))
            print(f"LOI {item['id']}: {type(e).__name__}: {e}", flush=True)
            ensure_shop(restart=True)
        time.sleep(3)
    print(f"--- xong {len(done_ids())}/{len(plan(state['streams']))}")


if __name__ == "__main__":
    main()
