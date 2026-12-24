"""Tim x (CPUWeight sao luu) lon nhat ma p99 don hang < 300 ms.  xsearch.py <A|B> [ngan_sach_giay]
A: chi tranh CPU.  B: shop + sao luu chung tran RAM (MEM), du lieu lon hon tran."""
import csv, os, random, shutil, subprocess, sys, time
from pathlib import Path
import experiment as E

phase = sys.argv[1]
budget = int(sys.argv[2]) if len(sys.argv) > 2 else 570
MEM = "384M"
E.RATE = int(os.environ.get("XRATE", "600"))
E.FIELDS = E.FIELDS + ["order_p99", "history_p99", "cal_ms"]
E.CSV = E.OUT / f"x_{phase}_{E.RATE}.csv"


def cal_ms():
    """Thoi gian mot vong lap co dinh tren nhan 0: may cham thi so nay tang."""
    t = time.time()
    subprocess.run(["taskset", "-c", "0", sys.executable, "-c", "sum(range(20000000))"], check=True)
    return round((time.time() - t) * 1000)
E.LOAD_SCRIPT = "load_x.js"
shutil.copy("/mnt/d/DevOps/project-shop-backup/auto/load_x.js", E.HOME / "load_x.js")

import psycopg
if phase == "B":
    E.SLICE_ARGS = ["--slice=lab.slice"]
    E.sh("systemctl", "--user", "set-property", "--runtime", "lab.slice", f"MemoryMax={MEM}", "MemorySwapMax=0")

items = []
rng = random.Random(7)
for r in range(1, 5 if phase == "A" else 4):
    block = [("none", ""), ("x1", 1), ("x10", 10), ("x100", 100), ("x1000", 1000), ("x10000", 10000)]
    if phase == "B":
        block = [("none", ""), ("x1", 1), ("x100", 100), ("x10000", 10000)]
    rng.shuffle(block)
    for config, w in block:
        items.append({"id": f"{phase}-{config}-{r}", "part": phase, "config": config,
                      "comp": "" if config == "none" else "gzip1",
                      "streams": 0 if config == "none" else 2, "weight": w, "rep": r})

shutil.copy("/mnt/d/DevOps/project-shop-backup/shop.py", E.HOME / "shop.py")
E.ensure_shop(restart=True)
with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
    max_id, size = c.execute("select max(id), pg_size_pretty(pg_database_size('postgres')) from orders").fetchone()
if phase == "B":
    # khong nap them du lieu (o C: gan day): ha tran RAM xuong duoi muc du lieu can
    with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
        pgdata = c.execute("show data_directory").fetchone()[0]
    # khoi dong lai PostgreSQL trong tran RAM va bo cache cu cua file du lieu
    E.sh("systemctl", "--user", "stop", "shop.scope")
    subprocess.run(["/usr/lib/postgresql/18/bin/pg_ctl", "-D", pgdata, "-m", "fast", "stop"], capture_output=True)
    os.sync()
    for f in Path(pgdata).rglob("*"):
        if f.is_file():
            fd = os.open(f, os.O_RDONLY)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(fd)
    E.ensure_shop(restart=True)
    pid = int(Path(pgdata, "postmaster.pid").read_text().split()[0])
    cgline = Path(f"/proc/{pid}/cgroup").read_text().strip()
    assert "lab.slice" in cgline, f"PostgreSQL khong nam trong lab.slice: {cgline}"
    lab = E.cgroup_of("lab.slice")
    print(f"PostgreSQL o {cgline}; tran RAM {int((lab / 'memory.max').read_text()) >> 20} MB", flush=True)
if max_id > 19_000_000:  # lan nap bi loi da chiem ma don toi ~19 trieu; cac ma do khong ton tai
    with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
        max_id = c.execute("select max(id) from orders where id < 19000000").fetchone()[0]
E.LOAD_ENV = ["-e", f"MAX_ORDER={max_id}"]
print(f"giai doan {phase}: max order id {max_id}, DB {size}", flush=True)
start, fails = time.time(), {}
for item in items:
    if item["id"] in E.done_ids():
        continue
    if time.time() - start > budget - 110:
        break
    try:
        time.sleep(20)
        cal = cal_ms()
        row = E.measure(item, 60)
        row["cal_ms"] = cal
        E.append(row)
        E.show(row)
        print(f"   don hang p99={row['order_p99']}  don cu p99={row['history_p99']}  cal={cal}ms", flush=True)
    except Exception as e:
        print(f"LOI {item['id']}: {type(e).__name__}: {e}", flush=True)
        E.ensure_shop(restart=True)
print(f"--- xong {len(E.done_ids())}/{len(items)}")
if phase == "B":
    lab = E.cgroup_of("lab.slice")
    print("memory.events:", (lab / "memory.events").read_text().replace(chr(10), "; "))
