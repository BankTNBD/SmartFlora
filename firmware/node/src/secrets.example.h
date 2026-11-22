// Copy to secrets.h (git-ignored) and fill in. Not committed because it holds credentials.
#pragma once

#define WIFI_SSID "your-wifi-name"
#define WIFI_PASSWORD "your-wifi-password"

// Gateway IP address. A "smartflora-gw.local" name does not resolve on the ESP8266, so give the Pi a fixed IP
// (DHCP reservation on the router) and use it here.
#define MQTT_HOST "192.168.1.50"
#define MQTT_USER "smartflora"
#define MQTT_PASSWORD "your-mqtt-password"
