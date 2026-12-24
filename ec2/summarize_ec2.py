"""Tong hop so do EC2 trong ec2/ket-qua: trung vi [min-max]."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

D = Path(__file__).parent / "ket-qua"


def load(name):
    return list(csv.DictReader(open(D / name)))


def show(title, rows, keys, cols, limit=None, limit_col="p99", below=False):
    print("==", title, "n =", len(rows))
    g = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    for key, rs in g.items():
        out = [" ".join(key), f"n={len(rs)}"]
        for c in cols:
            v = [float(r[c]) for r in rs if r.get(c, "") != ""]
            if v:
                out.append(f"{c}={median(v):.2f}[{min(v):g}-{max(v):g}]")
        if limit:
            v = [float(r[limit_col]) for r in rs]
            n = sum(x < limit for x in v) if below else sum(x >= limit for x in v)
            out.append(f"{'duoi' if below else 'vuot'}_nguong={n}/{len(v)}")
        print("  ".join(out))


r = load("results.csv")
base = median(float(x["p99"]) for x in r if x["part"] == "p1" and x["config"] == "none")
print(f"moc p99 khong sao luu = {base:.3f}  nguong = 3 ms")
show("80 lan", r, ["part", "config"],
     ["p50", "p99", "dumps_per_min", "core_busy_pct", "psi_cpu_pct", "psi_io_pct", "psi_mem_pct", "fail_pct", "rps", "dropped"],
     limit=3)
show("tim x", load("x_A_600.csv"), ["config"],
     ["order_p99", "history_p99", "p99", "dumps_per_min", "psi_cpu_pct", "psi_io_pct", "fail_pct", "dropped", "cal_ms"],
     limit=3, limit_col="order_p99", below=True)
m = load("ram.csv")
show("RAM", m, ["part", "config"],
     ["order_p99", "p99", "dumps_per_min", "psi_io_pct", "psi_mem_pct", "disk_read_mb", "disk_write_mb", "cap_hits", "fail_pct"])
