# Backup impact on latency

Does a running `pg_dump` backup slow down the customers of an online shop, and can Linux cgroups fix it?

## Setup
- Server: AWS EC2 `c7g.large` (2 vCPU, 4 GB) running a small Python shop, PostgreSQL 18 with about 3 million orders, and the backup.
- Load: a second `c7g.large` running k6 at 800 requests/second.
- Each run is 60 seconds; 158 runs in total.

## Result (p99 latency, `gzip -1`, median of 5 runs)

| Configuration | p99 |
|---|---|
| No backup | 1.9 ms |
| Backup, `CPUWeight=100` | 6.6 ms |
| Backup, `CPUWeight=1` | 3.0 ms |
| `CPUWeight=1` and the PostgreSQL backend serving `pg_dump` moved to the backup cgroup | 2.1 ms |

`CPUWeight` alone does not reach the backup's reading work, because the PostgreSQL backend that does it
lives in the shop's cgroup.

## Files
| Path | Content |
|---|---|
| `REPORT.vi.md` | full report in Vietnamese: method, all tables, limitations |
| `shop.py`, `load.js` | the shop and the k6 load |
| `ec2/` | instance setup, experiment scripts, raw results (`ket-qua/*.csv`) |
| `wsl/` | the earlier trial on WSL |

Recompute the tables: `python ec2/summarize_ec2.py`.

## Limitations
One instance type, one data size, two backup streams. The 3 ms threshold was chosen after data had been
collected. The move-backend step was designed after seeing the WSL results. At 600 requests/second it
made the backup about 6% slower.
