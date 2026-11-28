// Pot camera: an AI-Thinker ESP32-CAM that publishes a small JPEG of one pot to the gateway's Mosquitto:
//   smartflora/v1/{POT_NODE_ID}/image   QoS 0, not retained, every IMAGE_MS, payload = the JPEG bytes
// It is a separate device from the pot's sensor node but publishes under that node's id (secrets.h), so the
// picture belongs to the pot. The gateway keeps only the newest picture (contracts/README.md, "Pot pictures").
// The camera has its own MQTT client id and no Last Will: the pot's online/offline status stays the node's.
// New firmware can be pushed over Wi-Fi (ota.h).
// The task watchdog restarts the board if loop() hangs.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <espMqttClient.h>

#include "esp_camera.h"
#include "ota.h"
#include "secrets.h"  // copy secrets.example.h

constexpr char FW_VERSION[] = "0.3.0";  // raise on every release: printed at boot and announced over mDNS
constexpr uint32_t IMAGE_MS = 60000;  // keep in step with image_interval_s in the gateway config
constexpr uint32_t RECONNECT_MS = 5000;
constexpr uint32_t WATCHDOG_S = 30;  // a loop() that stops coming round for this long restarts the camera
constexpr size_t MAX_JPEG = 60000;  // far below the gateway's 600,000-byte limit; larger means something is wrong

// AI-Thinker ESP32-CAM pinout
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

// espMqttClient keeps pointers to these, so they must outlive it.
char clientId[17];  // "cam-" + 12 hex digits
char topicImage[48];

// The client runs on a FreeRTOS task of its own, so loop() must not call mqtt.loop(): two tasks would then drive one
// connection. The task ranks above loop() (priority 1) on the same core, so loop() cannot call connect() between the
// task seeing "disconnected" and suspending itself, which would lose the wake-up.
espMqttClient mqtt(/*priority=*/2, /*core=*/1);
bool camReady = false;
uint32_t lastShotMs = 0;
uint32_t lastConnectMs = 0;

bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;
  c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM;
  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;
  c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM;
  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.grab_mode = CAMERA_GRAB_LATEST;
  c.frame_size = FRAMESIZE_QVGA;  // 320x240, about 10-20 KB: small enough for one Firestore document
  c.jpeg_quality = 12;            // 0-63, lower is better quality and bigger
  c.fb_count = 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;

  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("camera init failed: 0x%x (check the ribbon cable)\n", err);
    return false;
  }
  return true;
}

// The driver captures in the background, so it is shut down while an update writes the flash.
void stopCamera() {
  if (!camReady) return;
  camReady = false;
  esp_camera_deinit();
}

// After a failed update the old firmware keeps running, so bring the camera back.
void restartCamera() {
  if (!camReady) camReady = initCamera();
}

void takeAndPublish() {
  // The first frames after init or a long pause are badly exposed; take the second.
  camera_fb_t* fb = esp_camera_fb_get();
  if (fb) esp_camera_fb_return(fb);
  fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("capture failed");
    return;
  }
  size_t len = fb->len;
  if (len > MAX_JPEG) {
    Serial.printf("picture too large (%u bytes), skipped\n", (unsigned)len);
  } else if (!mqtt.connected()) {
    Serial.println("not connected, picture dropped");  // an old picture is of no use later
  } else if (ESP.getFreeHeap() < len + 30000) {
    Serial.printf("low memory (%u free), picture skipped\n", (unsigned)ESP.getFreeHeap());
  } else if (mqtt.publish(topicImage, 0, false, fb->buf, len) == 0) {  // the client copies the payload
    Serial.println("publish queue full, picture dropped");
  } else {
    Serial.printf("picture sent: %ux%u, %u bytes\n", fb->width, fb->height, (unsigned)len);
  }
  esp_camera_fb_return(fb);
}

void setup() {
  Serial.begin(115200);
  delay(300);
  camReady = initCamera();

  WiFi.mode(WIFI_STA);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(clientId, sizeof(clientId), "cam-%02x%02x%02x%02x%02x%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  snprintf(topicImage, sizeof(topicImage), "smartflora/v1/%s/image", POT_NODE_ID);
  Serial.printf("%s -> %s, firmware %s\n", clientId, topicImage, FW_VERSION);

  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setClientId(clientId);
  mqtt.setCredentials(MQTT_USER, MQTT_PASSWORD);
  ota::begin(clientId, FW_VERSION, stopCamera, restartCamera);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);  // the core reconnects on its own after a drop
  lastShotMs = millis() - IMAGE_MS + 8000;  // first picture 8 s after boot, once Wi-Fi and MQTT are up
  lastConnectMs = millis() - RECONNECT_MS;

  // The new timeout also applies to the core 0 idle task, which the system already watches.
  esp_task_wdt_init(WATCHDOG_S, /*panic=*/true);  // panic: restart
  enableLoopWDT();                                // the core feeds it before every loop()
}

void loop() {
  ota::handle();
  uint32_t now = millis();
  if (WiFi.status() == WL_CONNECTED && mqtt.disconnected() && now - lastConnectMs >= RECONNECT_MS) {
    lastConnectMs = now;
    mqtt.connect();
  }
  if (camReady && now - lastShotMs >= IMAGE_MS) {
    lastShotMs = now;
    takeAndPublish();
  }
  delay(10);  // let the other tasks and the idle task run
}
