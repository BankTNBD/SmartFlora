#!/usr/bin/env bash
# Install and configure Mosquitto on the gateway Pi (Raspberry Pi OS / Debian).
# Usage: ./setup-mosquitto.sh [mqtt-username]   (default: smartflora; prompts for the password)
set -euo pipefail

MQTT_USER="${1:-smartflora}"
HERE="$(cd "$(dirname "$0")" && pwd)"
PASSWD_FILE=/etc/mosquitto/passwd

sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients

sudo install -m 644 "$HERE/mosquitto/smartflora.conf" /etc/mosquitto/conf.d/smartflora.conf

# -c creates (and truncates) the file, so use it only the first time.
if [ -f "$PASSWD_FILE" ]; then
  sudo mosquitto_passwd "$PASSWD_FILE" "$MQTT_USER"
else
  sudo mosquitto_passwd -c "$PASSWD_FILE" "$MQTT_USER"
fi
sudo chown mosquitto:mosquitto "$PASSWD_FILE"
sudo chmod 640 "$PASSWD_FILE"

sudo systemctl enable mosquitto
sudo systemctl restart mosquitto
systemctl is-active mosquitto
