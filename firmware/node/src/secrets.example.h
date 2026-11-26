// Copy to secrets.h (git-ignored) and fill in. Not committed because it holds credentials.
#pragma once

#define WIFI_SSID "your-wifi-name"
#define WIFI_PASSWORD "your-wifi-password"

// Gateway IP address. Use the number rather than "smartflora-gw.local": give the Pi a fixed IP (DHCP reservation on
// the router) and put it here.
#define MQTT_HOST "192.168.1.50"
#define MQTT_USER "smartflora"
#define MQTT_PASSWORD "your-mqtt-password"
