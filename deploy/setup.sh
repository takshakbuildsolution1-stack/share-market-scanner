#!/usr/bin/env bash
# One-time setup on an Ubuntu 22.04/24.04 server. Run from the repo folder:
#     bash deploy/setup.sh
# Installs Python deps and two always-on services that restart on crash/reboot:
#   scanner-worker     background breakout scan every 5 minutes (market hours)
#   scanner-dashboard  the Streamlit dashboard on port 8501
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUN_AS="$(whoami)"

if [ ! -f "$REPO/.env" ]; then
    echo "Missing $REPO/.env — copy .env.example to .env and fill it in first." >&2
    exit 1
fi
if ! grep -q '^DASHBOARD_PASSWORD=.\+' "$REPO/.env"; then
    echo "Set DASHBOARD_PASSWORD in .env first — the dashboard will be public." >&2
    exit 1
fi

# Small (1 GB) servers: add 2 GB swap so loading the instrument list in both
# programs at once can't run the machine out of memory.
if [ "$(swapon --show | wc -l)" -eq 0 ]; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip

python3 -m venv "$REPO/.venv"
"$REPO/.venv/bin/pip" install --upgrade pip
"$REPO/.venv/bin/pip" install -r "$REPO/requirements.txt"

write_service() {  # name, description, command
    sudo tee "/etc/systemd/system/$1.service" >/dev/null <<EOF
[Unit]
Description=$2
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_AS
WorkingDirectory=$REPO
ExecStart=$3
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
EOF
}

write_service scanner-worker "Breakout alert worker" \
    "$REPO/.venv/bin/python -m stock_scanner.worker"
write_service scanner-dashboard "Stock scanner dashboard" \
    "$REPO/.venv/bin/streamlit run $REPO/streamlit_app.py --server.port 8501 --server.headless true"

# Oracle Cloud's Ubuntu images block every inbound port but SSH inside the
# server itself (iptables REJECT rule). Open the dashboard port and keep it
# open across reboots. A no-op on providers without that rule.
if sudo iptables -C INPUT -j REJECT --reject-with icmp-host-prohibited 2>/dev/null \
        && ! sudo iptables -C INPUT -p tcp --dport 8501 -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 1 -p tcp --dport 8501 -j ACCEPT
    if command -v netfilter-persistent >/dev/null; then
        sudo netfilter-persistent save
    fi
fi

sudo systemctl daemon-reload
sudo systemctl enable --now scanner-worker scanner-dashboard

echo
echo "Done. Dashboard: http://<this-server's-public-IP>:8501"
echo "(Open port 8501 in your cloud provider's firewall / security group.)"
echo "Worker log:  journalctl -u scanner-worker -f"
