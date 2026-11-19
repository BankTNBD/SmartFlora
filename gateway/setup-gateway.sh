#!/usr/bin/env bash
# Install the gateway service on the Pi: venv + dependencies, config skeleton, systemd unit.
# Run from the copied gateway/ folder as your normal user (it uses sudo where needed).
# The service is enabled but not started: put gateway.toml and the Firebase key in /etc/smartflora first.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CONF_DIR=/etc/smartflora

sudo apt-get install -y python3-venv
python3 -m venv "$HERE/.venv"
"$HERE/.venv/bin/pip" install -q -r "$HERE/requirements.txt"

sudo install -d -o "$USER" -g "$USER" -m 700 "$CONF_DIR"
if [ ! -f "$CONF_DIR/gateway.toml" ]; then
  install -m 600 "$HERE/config.example.toml" "$CONF_DIR/gateway.toml"
fi

sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$HERE|g" "$HERE/smartflora-gateway.service" |
  sudo tee /etc/systemd/system/smartflora-gateway.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable smartflora-gateway
echo "Edit $CONF_DIR/gateway.toml, put firebase-key.json in $CONF_DIR, then: sudo systemctl start smartflora-gateway"
