"""Them cache san pham thi co khoi phai chuyen backend pg_dump khong?
Luat chot truoc khi chay: "chi them cache la du" khi ca 4 lan cua x1-cache
(CPUWeight=1, co cache, KHONG chuyen backend) co order p99 < 3 ms. Khong bo lan nao."""
import os, random, subprocess, sys, time

import psycopg

import experiment as E

E.RATE = 600
E.FIELDS = E.FIELDS + ["order_p99", "history_p99",  "cal_ms", "cache"]
E.CSV = E.OUT / "x_cache_600.csv"
E.LOAD_SCRIPT = "load_x.js"

items = []
rng = random.Random(23)
for r in range(1, 5):
    block = [(cfg, cache) for cfg in ("none", "x1", "x1-move") for cache in (0, 1)]
    rng.shuffle(block)
    for cfg, cache in block:
        name = cfg + ("-cache" if cache else "")
        items.append({"id": f"C-{name}-{r}", "part": "C", "config": name,
                      "comp": "" if cfg == "none" else "gzip1",
                      "streams": 0 if cfg == "none" else 2,
                      "weight": "" if cfg == "none" else 1,
                      "rep": r, "move": cfg == "x1-move", "cache": cache})


def cal_ms():
    t = time.time()
    subprocess.run(["taskset", "-c", "0", sys.executable, "-c", "sum(range(20000000))"], check=True)
    return round((time.time() - t) * 1000)


def max_order():
    with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
        return c.execute("select max(id) from orders").fetchone()[0]


for item in items:
    if item["id"] in E.done_ids():
        continue
    try:
        os.environ["SHOP_CACHE"] = str(item["cache"])
        E.ensure_shop(restart=True)          # khoi dong lai cho MOI lan, ke ca khong cache
        log = (E.HOME / "serve.log").read_text()
        if ("cache: 10000" in log) != bool(item["cache"]):
            raise RuntimeError("trang thai cache sai: " + log[-300:])
        E.LOAD_ENV = ["-e", f"MAX_ORDER={max_order()}"]
        E.sh(str(E.HOME / "k6"), "run", "-q", "-e", "RATE=600", "-e", "DURATION=20s",
             *E.LOAD_ENV, str(E.HOME / E.LOAD_SCRIPT), timeout=110)   # lam nong
        time.sleep(15)
        cal = cal_ms()
        cfg = dict(item)
        cfg["config"] = "none" if item["config"].startswith("none") else item["config"]
        row = E.measure(cfg, 60)
        row["config"] = item["config"]
        row["cal_ms"] = cal
        row["cache"] = item["cache"]
        E.append(row)
        E.show(row)
        print(f"   don hang p99={row['order_p99']}  cal={cal}ms", flush=True)
    except Exception as e:
        print(f"LOI {item['id']}: {type(e).__name__}: {e}", flush=True)
print(f"--- XONG {len(E.done_ids())}/{len(items)}")
