#!/usr/bin/env bash
# Install and configure Mosquitto on the gateway Pi (Raspberry Pi OS / Debian).
# Usage: ./setup-mosquitto.sh [mqtt-username] [--tls] [--tls-only]
#   default user: smartflora; prompts for the password
#   --tls         also generate self-signed CA + broker certs (if missing) and enable TLS on port 8883
#   --tls-only    implies --tls and disables plaintext listener 1883 (only after ESP32 nodes use TLS)
set -euo pipefail

MQTT_USER="smartflora"
ENABLE_TLS=0
TLS_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --tls) ENABLE_TLS=1 ;;
    --tls-only) ENABLE_TLS=1; TLS_ONLY=1 ;;
    -h|--help)
      sed -n '2,6p' "$0"
      exit 0
      ;;
    *) MQTT_USER="$arg" ;;
  esac
done

HERE="$(cd "$(dirname "$0")" && pwd)"
PASSWD_FILE=/etc/mosquitto/passwd
ACL_FILE=/etc/mosquitto/acl
CERT_DIR=/etc/mosquitto/certs

sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients

sudo install -m 640 -o mosquitto -g mosquitto "$HERE/mosquitto/acl" "$ACL_FILE"
if [ "$TLS_ONLY" -eq 1 ]; then
  sudo rm -f /etc/mosquitto/conf.d/smartflora.conf
else
  sudo install -m 644 "$HERE/mosquitto/smartflora.conf" /etc/mosquitto/conf.d/smartflora.conf
fi

if [ "$ENABLE_TLS" -eq 1 ]; then
  sudo apt-get install -y openssl
  sudo install -d -m 755 -o mosquitto -g mosquitto "$CERT_DIR"
  if [ ! -f "$CERT_DIR/ca.crt" ] || [ ! -f "$CERT_DIR/server.crt" ] || [ ! -f "$CERT_DIR/server.key" ]; then
    HOST_SHORT="$(hostname -s || echo smartflora)"
    SAN="DNS:${HOST_SHORT},DNS:${HOST_SHORT}.local,DNS:localhost,IP:127.0.0.1"
    for ip in $(hostname -I 2>/dev/null || true); do
      case "$ip" in *.*) SAN="${SAN},IP:${ip}" ;; esac
    done
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    printf 'subjectAltName=%s\n' "$SAN" > "$TMP_DIR/ext.cnf"
    sudo openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
      -subj "/CN=SmartFlora MQTT CA" \
      -keyout "$CERT_DIR/ca.key" -out "$CERT_DIR/ca.crt"
    sudo openssl req -newkey rsa:2048 -nodes \
      -subj "/CN=${HOST_SHORT}.local" \
      -keyout "$CERT_DIR/server.key" -out "$TMP_DIR/server.csr"
    sudo openssl x509 -req -in "$TMP_DIR/server.csr" -CA "$CERT_DIR/ca.crt" -CAkey "$CERT_DIR/ca.key" \
      -CAcreateserial -out "$CERT_DIR/server.crt" -days 825 -extfile "$TMP_DIR/ext.cnf"
    sudo chown mosquitto:mosquitto "$CERT_DIR"/*
    sudo chmod 600 "$CERT_DIR/ca.key" "$CERT_DIR/server.key"
    sudo chmod 644 "$CERT_DIR/ca.crt" "$CERT_DIR/server.crt"
  fi
  sudo install -m 644 "$HERE/mosquitto/smartflora-tls.conf" /etc/mosquitto/conf.d/smartflora-tls.conf
fi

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
