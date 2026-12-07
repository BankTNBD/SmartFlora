# SmartFlora

ระบบอัจฉริยะแบบมอดูลาร์สำหรับดูแลและวิเคราะห์การเจริญเติบโตของพืช — กลุ่ม **Minion Split**

```mermaid
flowchart LR
    %% ===== SmartFlora =====
    subgraph Module["Module"]
        direction LR
        DS18B20["DS18B20<br/>Soil/Water temperature sensor"]
        SOIL["Resistive Soil Moisture Sensor"]
        DHT22["AM2301 (DHT21)<br/>Air temperature/humidity sensor"]
        BH1750["BH1750<br/>Light intensity sensor"]
        CAM["ESP32-CAM<br/>Camera"]
        NODE["Sensor node (ESP32)"]
    end

    TANK["Tank level + TDS<br/>Wired sensors"]
    GW["Gateway (Raspberry Pi 4)<br/>Control logic + MQTT"]
    ACT["Pump + Fan<br/>Actuators"]
    CLOUD["Cloud (Firebase)<br/>Data Process and Storage"]
    AI["AI (Cloud API)<br/>Gemini decision model"]

    subgraph UI["User Interface"]
        DASH["Dashboard<br/>Website, real-time"]
        DISCORD["Discord bot<br/>Alerts"]
    end

    DS18B20 -- GPIO --> NODE
    SOIL -- GPIO --> NODE
    DHT22 -- GPIO --> NODE
    BH1750 -- GPIO --> NODE

    NODE -- "MQTT: JSON" --> GW
    CAM -- "MQTT: JPEG" --> GW
    TANK --> GW
    GW --> ACT

    GW <-- "Firestore SDK (TLS)" --> CLOUD
    GW <-- "HTTPS: readings / advice" --> AI
    CLOUD <-- "HTTPS: real-time" --> DASH
    GW -- "HTTPS" --> DISCORD
```

- ระบบดีไซน์ dashboard: [docs/design/DESIGN.md](docs/design/DESIGN.md)

## Repo structure

| Folder | Content | Owner |
|---|---|---|
| [`firmware`](firmware) | **PlatformIO:** ESP32 sensor node + ESP32-CAM | Nadeef |
| [`gateway`](gateway) | **Raspberry Pi:** Mosquitto config, gateway service (control loop, outbox, bridge ขึ้น cloud) | Nadeef |
| [`cloud`](cloud) | **Firebase + AI** | Nadeef / Thanabadee |
| [`dashboard`](dashboard) | **Dashboard** | Patsakorn |
| [`contracts`](contracts) | เก็บ schema ของ message | Thanabadee |
| [`docs`](docs) | `design/` เอกสารออกแบบ · `results/` ผลทดสอบและ metric | ทุกคน |

## Getting Started

```bash
git clone https://github.com/BankTNBD/SmartFlora.git
cd SmartFlora
```