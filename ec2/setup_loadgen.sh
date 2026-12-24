#!/bin/bash
# May tao khach gia: cai k6 tu kho apt chinh thuc cua Grafana.
set -eu
sudo shutdown -h +360 >/dev/null 2>&1   # tu tat sau 6 gio de khong ton tien
curl -fsSL https://dl.k6.io/key.gpg | sudo gpg --dearmor --yes -o /usr/share/keyrings/k6-archive-keyring.gpg
sudo chmod 644 /usr/share/keyrings/k6-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" | sudo tee /etc/apt/sources.list.d/k6.list >/dev/null
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq k6 >/dev/null
mkdir -p ~/shop
k6 version
