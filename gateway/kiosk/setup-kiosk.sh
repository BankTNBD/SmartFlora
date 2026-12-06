#!/usr/bin/env bash
# Show the touchscreen page on the Pi's screen from boot, on Raspberry Pi OS Lite (no desktop): cage + Chromium.
# Run from the copied gateway/kiosk folder as your normal user (it uses sudo where needed). Needs the page turned on in
# gateway.toml ([ui], see gateway/README.md) and the gateway service running.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CONF_DIR=/etc/smartflora

sudo apt-get update
# Thai fonts matter: a Pi OS Lite has none, and the page would show empty boxes
sudo apt-get install -y cage curl fonts-noto-core fonts-thai-tlwg
# the package is "chromium" on current Raspberry Pi OS and "chromium-browser" on older ones
sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser

sudo install -m 755 "$HERE/smartflora-kiosk" /usr/local/bin/smartflora-kiosk
sudo install -d -o "$USER" -g "$USER" -m 700 /var/lib/smartflora-kiosk
if [ ! -f "$CONF_DIR/kiosk.env" ]; then
  printf '%s\n' '# Read by /usr/local/bin/smartflora-kiosk' 'KIOSK_URL=http://localhost:8080' \
    '# quarter turns clockwise (0-3) for a screen mounted sideways' 'KIOSK_ROTATE=0' \
    | sudo tee "$CONF_DIR/kiosk.env" >/dev/null
fi
sudo usermod -aG video,input,render "$USER"

sed "s|@USER@|$USER|g" "$HERE/smartflora-kiosk.service" | sudo tee /etc/systemd/system/smartflora-kiosk.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable smartflora-kiosk
echo "Installed. Start it now with:  sudo systemctl start smartflora-kiosk   (the login prompt on the screen gives way to the page)"
echo "It also starts at every boot. To get the login prompt back:  sudo systemctl disable --now smartflora-kiosk"
