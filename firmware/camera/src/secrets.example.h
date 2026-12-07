// Copy to secrets.h (git-ignored) and fill in. Not committed because it holds credentials.
#pragma once

#define WIFI_SSID "your-wifi-name"
#define WIFI_PASSWORD "your-wifi-password"

// More networks to try when the one above is not there, each as {"name", "password"}, with a comma after each. 2.4 GHz.
// #define WIFI_MORE_NETWORKS {"phone-hotspot", "password"}, {"other-wifi", "password"},

// The gateway is looked up as <MQTT_HOSTNAME>.local on whatever network the board joins ("smartflora-gw" unless set
// here). MQTT_HOST, its IP address, is used when the name gets no answer.
// #define MQTT_HOSTNAME "smartflora-gw"
#define MQTT_HOST "192.168.1.50"
// In production use the user "smartflora-cam": the broker's ACL lets it publish pictures only (gateway/README.md).
#define MQTT_USER "smartflora"
#define MQTT_PASSWORD "your-mqtt-password"

// The pot this camera watches: the node id of that pot's sensor node ("node-" + 12 hex digits, printed on the
// node's serial output and shown in the dashboard's pot id). Pictures are published under this id.
#define POT_NODE_ID "node-000000000000"

// Password for over-the-air updates. Left empty, OTA is off. Letters, digits, - and _ only; put the same one in
// platformio.local.ini (--auth).
#define OTA_PASSWORD ""
