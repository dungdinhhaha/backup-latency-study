#!/bin/bash
# May chu: PostgreSQL 18 (kho chinh thuc PGDG, cung phien ban voi WSL), shop, va k6 goi qua may kia.
# $1 = IP noi bo may tao khach, $2 = IP noi bo may chu
set -eu
LOADGEN=$1; ME=$2
sudo shutdown -h +360 >/dev/null 2>&1
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-common >/dev/null
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y >/dev/null
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-18 python3-venv python3-psycopg python3-psycopg-pool >/dev/null
sudo systemctl disable --now postgresql >/dev/null 2>&1 || true
sudo loginctl enable-linger ubuntu

mkdir -p ~/shop/bk ~/shop/res
python3 -m venv --system-site-packages ~/shop/venv
# cung cau truc thu muc voi WSL de khong phai sua script
sudo mkdir -p /mnt/c /mnt/d/DevOps/project-shop-backup/auto
sudo chown -R ubuntu:ubuntu /mnt/d
cp /tmp/up/shop.py /tmp/up/shop_stack.sh /tmp/up/load.js /tmp/up/load_x.js ~/shop/
cp /tmp/up/shop.py /mnt/d/DevOps/project-shop-backup/
cp /tmp/up/experiment.py /tmp/up/xsearch.py /tmp/up/ram.py /tmp/up/load_x.js /tmp/up/summarize.py /mnt/d/DevOps/project-shop-backup/auto/
sed -i 's/\r$//' ~/shop/shop_stack.sh
chmod +x ~/shop/shop_stack.sh

test -f ~/.ssh/to_loadgen || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/to_loadgen
cat > ~/shop/k6 <<EOF
#!/bin/bash
# chay k6 tren may tao khach ($LOADGEN), tra file tong ket ve may nay
S="ssh -i \$HOME/.ssh/to_loadgen -o StrictHostKeyChecking=accept-new ubuntu@$LOADGEN"
args=(); out=""; script=""
while [ \$# -gt 0 ]; do
  case "\$1" in
    --summary-export) out=\$2; args+=("\$1" /home/ubuntu/shop/summary.json); shift 2 ;;
    *.js) script=\$(basename "\$1"); args+=("/home/ubuntu/shop/\$script"); shift ;;
    *) args+=("\$1"); shift ;;
  esac
done
\$S "rm -f /home/ubuntu/shop/summary.json; k6 \${args[*]} -e BASE=http://$ME:8080" ; rc=\$?
if [ -n "\$out" ]; then \$S cat /home/ubuntu/shop/summary.json > "\$out" || rm -f "\$out"; fi
exit \$rc
EOF
chmod +x ~/shop/k6
psql --version
