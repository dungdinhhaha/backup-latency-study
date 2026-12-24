"""Tong hop results.csv: trung vi va khoang (min-max) theo cau hinh."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

rows = list(csv.DictReader(open(Path(__file__).parent / "results.csv")))
groups = defaultdict(list)
for r in rows:
    groups[(r["part"], r["config"])].append(r)


def col(rs, k):
    return [float(r[k]) for r in rs if r[k] != ""]


base = median(col(groups[("p1", "none")], "p99"))
print(f"tong {len(rows)} lan; moc p99 = {base:.3f}; nguong 2x = {2 * base:.3f}")
for key, rs in groups.items():
    out = [f"{key[0]} {key[1]:<12} n={len(rs)}"]
    for k in ("p50", "p99", "dropped", "core_busy_pct", "shop_cpu_s", "bk_cpu_s", "dumps_per_min",
              "psi_cpu_pct", "psi_io_pct", "psi_mem_pct", "fail_pct", "rps"):
        v = col(rs, k)
        if v:
            out.append(f"{k}={median(v):.2f}[{min(v):g}-{max(v):g}]")
    out.append(f"vuot_nguong={sum(x >= 2 * base for x in col(rs, 'p99'))}/{len(rs)}")
    print(" ".join(out))
