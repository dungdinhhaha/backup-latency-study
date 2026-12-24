"""Don hang p99 co xuong duoi 3 ms khi chuyen backend pg_dump sang nhom sao luu?
Luat chot truoc khi chay: dat = ca 4 lan order p99 < 3 ms. Khong bo lan nao."""
import os, random, shutil, subprocess, sys, time

import experiment as E

E.RATE = 600
E.FIELDS = E.FIELDS + ["order_p99", "history_p99", "cal_ms"]
E.CSV = E.OUT / "x_move_600.csv"
E.LOAD_SCRIPT = "load_x.js"
shutil.copy("/mnt/d/DevOps/project-shop-backup/auto/load_x.js", E.HOME / "load_x.js")

import psycopg


def cal_ms():
    t = time.time()
    subprocess.run(["taskset", "-c", "0", sys.executable, "-c", "sum(range(20000000))"], check=True)
    return round((time.time() - t) * 1000)


items = []
rng = random.Random(11)
for r in range(1, 5):
    block = [("none", "", False), ("x1", 1, False), ("x1-move", 1, True)]
    rng.shuffle(block)
    for config, w, move in block:
        items.append({"id": f"M-{config}-{r}", "part": "M", "config": config,
                      "comp": "" if config == "none" else "gzip1",
                      "streams": 0 if config == "none" else 2, "weight": w, "rep": r, "move": move})

E.ensure_shop(restart=True)
with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
    max_id = c.execute("select max(id) from orders").fetchone()[0]
E.LOAD_ENV = ["-e", f"MAX_ORDER={max_id}"]
print(f"max order id {max_id}", flush=True)
for item in items:
    if item["id"] in E.done_ids():
        continue
    try:
        time.sleep(20)
        cal = cal_ms()
        row = E.measure(item, 60)
        row["cal_ms"] = cal
        E.append(row)
        E.show(row)
        print(f"   don hang p99={row['order_p99']}  cal={cal}ms", flush=True)
    except Exception as e:
        print(f"LOI {item['id']}: {type(e).__name__}: {e}", flush=True)
        E.ensure_shop(restart=True)
print(f"--- XONG {len(E.done_ids())}/{len(items)}")
