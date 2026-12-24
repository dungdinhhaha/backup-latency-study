#!/bin/bash
# Chay ca ba phan tren may chu, khong can may tinh ca nhan.
export LOAD_CORES=0,1
export XDG_RUNTIME_DIR=/run/user/$(id -u)
cd /mnt/d/DevOps/project-shop-backup/auto || exit 1
PY=$HOME/shop/venv/bin/python
echo "== phan 1: co lam khach cham khong $(date -u +%T)"
$PY -B -u experiment.py run 100000
echo "== phan 2: tim x $(date -u +%T)"
$PY -B -u xsearch.py A 100000
echo "== phan 3: RAM va dia $(date -u +%T)"
$PY -B -u ram.py
echo "== XONG HET $(date -u +%T)"
