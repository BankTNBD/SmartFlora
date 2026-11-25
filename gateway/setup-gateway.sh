#!/usr/bin/env bash
# Install the gateway service on the Pi: venv + dependencies, config skeleton, systemd unit.
# Run from the copied gateway/ folder as your normal user (it uses sudo where needed).
# The service is enabled but not started: put gateway.toml and the Firebase key in /etc/smartflora first.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CONF_DIR=/etc/smartflora

sudo apt-get install -y python3-venv python3-lgpio
# --system-site-packages: the venv uses the system's lgpio, the GPIO backend of gpiozero
python3 -m venv --system-site-packages "$HERE/.venv"
"$HERE/.venv/bin/pip" install -q -r "$HERE/requirements.txt"

sudo install -d -o "$USER" -g "$USER" -m 700 "$CONF_DIR"
if [ ! -f "$CONF_DIR/gateway.toml" ]; then
  install -m 600 "$HERE/config.example.toml" "$CONF_DIR/gateway.toml"
  # gateway_id = "gw-" + the MAC address of this Pi (wired interface first)
  MAC="$(cat /sys/class/net/eth0/address 2>/dev/null || cat /sys/class/net/wlan0/address)"
  sed -i "s/gw-000000000000/gw-${MAC//:/}/" "$CONF_DIR/gateway.toml"
fi

sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$HERE|g" "$HERE/smartflora-gateway.service" |
  sudo tee /etc/systemd/system/smartflora-gateway.service >/dev/null
# I2C for the ADS1115, and access to the GPIO and I2C devices
if command -v raspi-config >/dev/null; then sudo raspi-config nonint do_i2c 0; fi
sudo usermod -aG gpio,i2c "$USER"
sudo systemctl daemon-reload
sudo systemctl enable smartflora-gateway
echo "Edit $CONF_DIR/gateway.toml, put firebase-key.json in $CONF_DIR, then: sudo systemctl start smartflora-gateway"
