"""RAM du (768 MB) so voi RAM thieu (256 MB), sao luu ghi ra dia that.

Luat chot truoc khi do:
- Khoi = 1 muc RAM x {khong sao luu, x=1, x=100}. Moi muc 3 khoi.
- Khoi bi coi la NHIEU khi lan khong sao luu co p99 don hang > 50 ms. Do lai khoi do 1 lan.
- Khong xoa so nao: khoi nhieu van ghi vao ram.csv voi cot khoi_sach=0.
"""
import csv, os, random, shutil, subprocess, time
from pathlib import Path

import psycopg

import experiment as E

DSN = "host=/tmp port=5433 user=postgres dbname=postgres"
E.RATE = 600
E.FIELDS = E.FIELDS + ["order_p99", "history_p99", "mem_mb", "disk_read_mb", "disk_write_mb", "cap_hits", "khoi_sach"]
E.CSV = E.OUT / "ram.csv"
E.LOAD_SCRIPT = "load_x.js"
E.SLICE_ARGS = ["--slice=lab.slice"]
old = "| $C >/dev/null; then"
assert old in E.BACKUP_LOOP
E.BACKUP_LOOP = E.BACKUP_LOOP.replace(old, '| $C | dd of="$HOME/shop/bk/dump.$i.gz" bs=1M conv=fdatasync status=none; then')
shutil.copy("/mnt/d/DevOps/project-shop-backup/auto/load_x.js", E.HOME / "load_x.js")

ROOT_DEV = os.stat("/").st_dev
DEV = (os.major(ROOT_DEV), os.minor(ROOT_DEV))


def disk_mb():
    for line in Path("/proc/diskstats").read_text().splitlines():
        p = line.split()
        if (int(p[0]), int(p[1])) == DEV:
            return int(p[5]) * 512 / 2**20, int(p[9]) * 512 / 2**20
    raise RuntimeError("khong thay o dia goc trong diskstats")


def cap_hits():
    ev = (E.cgroup_of("lab.slice") / "memory.events").read_text().split()
    d = dict(zip(ev[::2], map(int, ev[1::2])))
    return d["max"], d["oom_kill"]


def check_space():
    free = shutil.disk_usage("/mnt/c").free / 2**30
    if free < 1.2:
        raise SystemExit(f"DUNG: o C: chi con {free:.1f} GB")


def pg(sql):
    with psycopg.connect(DSN, autocommit=True) as c:
        cur = c.execute(sql)
        return cur.fetchone() if cur.description else None


def fresh_stack(mem):
    """Khoi dong lai PostgreSQL + shop trong tran RAM, cache file du lieu bi bo."""
    E.sh("systemctl", "--user", "set-property", "--runtime", "lab.slice", f"MemoryMax={mem}M", "MemorySwapMax=0")
    E.sh("systemctl", "--user", "stop", "shop.scope")
    subprocess.run(["/usr/lib/postgresql/18/bin/pg_ctl", "-D", str(PGDATA), "-m", "fast", "stop"], capture_output=True)
    os.sync()
    for f in PGDATA.rglob("*"):
        if f.is_file():
            fd = os.open(f, os.O_RDONLY)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(fd)
    E.ensure_shop(restart=True)
    pid = int((PGDATA / "postmaster.pid").read_text().split()[0])
    assert "lab.slice" in Path(f"/proc/{pid}/cgroup").read_text(), "PostgreSQL khong nam trong lab.slice"
    assert pg("show shared_buffers")[0] == "32MB"


def warmup():
    E.sh("taskset", "-c", E.LOAD_CORES, str(E.HOME / "k6"), "run", "-q", "-e", "RATE=600", "-e", "DURATION=30s",
         *E.LOAD_ENV, str(E.HOME / "load_x.js"), timeout=120)


def run_block(mem, rep, attempt, order):
    check_space()
    fresh_stack(mem)
    warmup()
    rows = []
    for config, w in order:
        item = {"id": f"m{mem}-{config}-{rep}-t{attempt}", "part": f"ram{mem}", "config": config,
                "comp": "" if config == "none" else "gzip1", "streams": 0 if config == "none" else 2,
                "weight": w, "rep": rep}
        time.sleep(10)
        os.sync()
        r0, w0 = disk_mb()
        h0, k0 = cap_hits()
        row = E.measure(item, 60)
        r1, w1 = disk_mb()
        h1, k1 = cap_hits()
        if k1 > k0:
            raise RuntimeError("tien trinh bi giet vi het RAM")
        row.update(mem_mb=mem, disk_read_mb=round(r1 - r0), disk_write_mb=round(w1 - w0), cap_hits=h1 - h0)
        rows.append(row)
        print(f"{item['id']:<20} don hang p99={row['order_p99']:<8} dumps/min={row['dumps_per_min']!s:<5} "
              f"psi cpu/io/mem={row['psi_cpu_pct']}/{row['psi_io_pct']}/{row['psi_mem_pct']} "
              f"doc={row['disk_read_mb']}MB ghi={row['disk_write_mb']}MB cham_tran={row['cap_hits']} loi={row['fail_pct']}%", flush=True)
    clean = int(all(r["order_p99"] <= 50 for r in rows if r["config"] == "none"))
    for r in rows:
        r["khoi_sach"] = clean
        E.append(r)
    print(f"--- khoi RAM={mem} rep={rep} lan {attempt}: {'SACH' if clean else 'NHIEU'}", flush=True)
    return clean


assert not E.CSV.exists(), "ram.csv da co, khong ghi de"
E.ensure_shop(restart=True)
PGDATA = Path(pg("show data_directory")[0])
max_id = pg("select max(id) from orders where id < 19000000")[0]
E.LOAD_ENV = ["-e", f"MAX_ORDER={max_id}"]
pg("alter system set shared_buffers = '32MB'")
print(f"max order id {max_id}; DB {pg('select pg_size_pretty(pg_database_size(current_database()))')[0]}", flush=True)
try:
    rng = random.Random(99)
    for rep in (1, 2, 3):
        levels = [768, 256]
        rng.shuffle(levels)
        for mem in levels:
            order = [("none", ""), ("x1", 1), ("x100", 100)]
            rng.shuffle(order)
            for attempt in (1, 2):
                try:
                    if run_block(mem, rep, attempt, order):
                        break
                except Exception as e:
                    print(f"LOI RAM={mem} rep={rep} lan {attempt}: {type(e).__name__}: {e}", flush=True)
finally:
    # tra cau hinh ve nhu cu
    E.sh("systemctl", "--user", "set-property", "--runtime", "lab.slice", "MemoryMax=infinity")
    E.ensure_shop()
    pg("alter system reset shared_buffers")
    E.sh("systemctl", "--user", "stop", "shop.scope")
    for f in (E.HOME / "bk").glob("dump.*.gz"):
        f.unlink()
    print("XONG", flush=True)
