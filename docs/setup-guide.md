# คู่มือติดตั้งและ calibrate SmartFlora

ทำตามลำดับ: **Firebase → Raspberry Pi → Sensor node → กล้อง → Dashboard → ฟีเจอร์เสริม → Calibrate**

ค่าในคู่มือที่ต้องแทนด้วยของตัวเอง: `pi` (ชื่อผู้ใช้บน Pi), `192.168.1.50` (IP ของ Pi), `192.168.1.60` (IP ของ node), `MQTT_PASSWORD`, `your-project-id`

---

## 0. สิ่งที่ต้องมี

**ฮาร์ดแวร์**

| ชุด | อุปกรณ์ |
|---|---|
| Gateway | Raspberry Pi 4 (ถ้าใช้จอสัมผัสแนะนำ RAM 2 GB ขึ้นไป), SD card, ultrasonic (HC-SR04 / JSN-SR04T), ADS1115, บอร์ด TDS, relay 2 ช่อง, ปั๊ม, พัดลม, ไฟเลี้ยงแยกสำหรับปั๊มและพัดลม, ตัวต้านทาน 1 kΩ และ 2 kΩ |
| Sensor node | ESP32 DevKit, AM2301, DS18B20, BH1750, หัววัดความชื้นดิน, ปุ่ม push (NO), float switch (ไม่บังคับ), ตัวต้านทาน 10 kΩ และ 4.7 kΩ |
| กล้อง | AI-Thinker ESP32-CAM, ตัวแปลง USB-serial, ไฟ 5 V ที่จ่ายได้นิ่ง |

**ซอฟต์แวร์บนคอมพิวเตอร์:** git, Node.js 20.9 ขึ้นไป, [PlatformIO Core](https://platformio.org), Firebase CLI

```bash
npm install -g firebase-tools
```

```bash
git clone https://github.com/BankTNBD/SmartFlora.git
```

---

## 1. Firebase

1. [console.firebase.google.com](https://console.firebase.google.com) → สร้าง project
2. **Firestore Database** → Create database (เลือก location ใกล้ไทย เช่น `asia-southeast1`)
3. **Authentication → Sign-in method** → เปิด Google
4. **Project settings → Your apps** → เพิ่ม Web app แล้วจด config ไว้ (ใช้ในข้อ 5)
5. **Firestore** → สร้าง collection `allowed_users` โดย **document id คืออีเมล Google ตัวพิมพ์เล็ก** ของแต่ละคนที่ให้เข้าได้ (ใส่ field อะไรก็ได้ เช่น `name`)
6. Deploy rules และ TTL (จากโฟลเดอร์ `cloud/`):

   ```bash
   firebase login
   ```

   ```bash
   firebase use --add
   ```

   ```bash
   firebase deploy --only firestore
   ```

7. **Project settings → Service accounts → Generate new private key** ได้ไฟล์ JSON (ใช้ในข้อ 2.4) ไฟล์นี้มีสิทธิ์เต็มของ project **ห้าม commit หรือส่งในแชต**

---

## 2. Raspberry Pi (gateway)

### 2.1 เตรียม OS

1. ใช้ Raspberry Pi Imager ลง **Raspberry Pi OS Lite 64-bit** (Bookworm ขึ้นไป) ตั้ง hostname `smartflora-gw`, เปิด SSH และใส่ Wi-Fi
2. ที่ router ตั้ง **DHCP reservation** ให้ Pi ได้ IP คงที่ (node และกล้องใช้เป็นค่าสำรองเมื่อหาชื่อ `smartflora-gw.local` ไม่เจอ)
3. ถ้าจะย้าย Wi-Fi: เพิ่มวงอื่นล่วงหน้าด้วย `sudo nmtui` (Edit a connection → Add)

### 2.2 ต่อสาย (ปิดไฟ Pi ก่อน)

| อุปกรณ์ | ขา | ต่อเข้า Pi (BCM / ขาจริง) |
|---|---|---|
| Ultrasonic | VCC, GND | 5 V, GND |
| | TRIG | GPIO 23 / ขา 16 |
| | ECHO | GPIO 24 / ขา 18 **ผ่าน voltage divider** |
| ADS1115 | VDD, GND, ADDR | 3.3 V, GND, GND (ที่อยู่ 0x48) |
| | SDA, SCL | GPIO 2 / ขา 3, GPIO 3 / ขา 5 |
| บอร์ด TDS | VCC, GND, AOUT | 3.3 V, GND, ADS1115 A0 |
| Relay | IN1 (ปั๊ม), IN2 (พัดลม) | GPIO 17 / ขา 11, GPIO 27 / ขา 13 |

- **ECHO เป็น 5 V** ต่อตรงจะทำให้ขา Pi เสีย: `ECHO ── 1 kΩ ── GPIO 24 ── 2 kΩ ── GND`
- ปั๊มและพัดลมใช้ไฟเลี้ยงของตัวเองผ่านหน้าสัมผัส **NO** ของ relay ห้ามกินไฟจาก Pi

### 2.3 คัดลอกโค้ดและติดตั้ง

บนคอมพิวเตอร์ จากโฟลเดอร์ repo (`contracts` ต้องอยู่ข้าง `gateway`):

```bash
rsync -av --exclude .venv --exclude __pycache__ gateway contracts pi@192.168.1.50:~/
```

SSH เข้า Pi แล้วติดตั้ง MQTT broker (จะถามรหัส MQTT ให้ตั้งและจดไว้):

```bash
cd ~/gateway && ./setup-mosquitto.sh
```

ติดตั้ง service:

```bash
cd ~/gateway && ./setup-gateway.sh
```

จากนั้น **logout แล้ว login ใหม่** หนึ่งครั้ง ให้สิทธิ์กลุ่ม `gpio`/`i2c` มีผล

### 2.4 ใส่ key และตั้งค่า

บนคอมพิวเตอร์:

```bash
scp ~/Downloads/your-key.json pi@192.168.1.50:/etc/smartflora/firebase-key.json
```

บน Pi:

```bash
chmod 600 /etc/smartflora/firebase-key.json && nano /etc/smartflora/gateway.toml
```

ต้องแก้อย่างน้อย:

| ส่วน | ค่า |
|---|---|
| `gateway_id` | สคริปต์เติมจาก MAC ให้แล้ว ตรวจว่าไม่ใช่ `gw-000000000000` |
| `[mqtt] password` | รหัสที่ตั้งตอน `setup-mosquitto.sh` |
| `[tank] empty_distance_cm`, `full_distance_cm` | วัดคร่าว ๆ ก่อน แล้ว calibrate ในข้อ 7.2 |

ถ้ายังไม่มีฮาร์ดแวร์ ตั้ง `driver = "simulate"` ใต้ `[hardware]`

### 2.5 เริ่มทำงาน

```bash
sudo systemctl start smartflora-gateway
```

```bash
journalctl -u smartflora-gateway -f
```

---

## 3. Sensor node (ESP32)

### 3.1 ต่อสาย

| เซนเซอร์ | ขาสัญญาณ | GPIO | หมายเหตุ |
|---|---|---|---|
| AM2301 | DATA | 27 | pull-up 10 kΩ ไป 3V3 |
| DS18B20 | DATA | 25 | pull-up 4.7 kΩ ไป 3V3 |
| BH1750 | SDA / SCL | 21 / 22 | ADDR ลอยหรือต่อ GND |
| หัววัดดิน | S | 34 | ไฟ 3.3 V |
| ปุ่ม Emergency stop | ระหว่างขากับ GND | 32 | ใช้ pull-up ภายใน |
| Float switch | ระหว่างขากับ GND | 33 | **วงจรปิดเมื่อน้ำต่ำ** ถ้าทำงานกลับด้านให้กลับหัวลูกลอย |

เซนเซอร์ทุกตัวใช้ 3V3 และ GND

### 3.2 ตั้งค่า

จากโฟลเดอร์ `firmware/node`:

```bash
cp src/secrets.example.h src/secrets.h
```

```bash
cp platformio.local.ini.example platformio.local.ini
```

- `src/secrets.h`: ชื่อและรหัส Wi-Fi (ESP32 ใช้ได้เฉพาะ 2.4 GHz), `MQTT_HOST` (IP ของ Pi ใช้เป็นค่าสำรอง ปกติ node หา `smartflora-gw.local` เอง), `WIFI_MORE_NETWORKS` (Wi-Fi วงอื่น ไม่บังคับ), `MQTT_USER`, `MQTT_PASSWORD`, `OTA_PASSWORD`
- `platformio.local.ini`: ใส่ serial port (ดูด้วย `pio device list`)

ถ้าเรียก `pio` ไม่เจอ:

```bash
export PATH="$HOME/.platformio/penv/bin:$PATH"
```

### 3.3 Flash และตรวจ

```bash
pio run -e node -t upload
```

```bash
pio device monitor
```

ต้องเห็น JSON ทุก 5 วินาที โดย `faults` เป็น `[]` จด `node_id` (`node-` + 12 หลัก) ไว้

ตรวจบน Pi ว่าข้อมูลมาถึง:

```bash
mosquitto_sub -h localhost -u smartflora -P 'MQTT_PASSWORD' -t 'smartflora/v1/#' -v
```

### 3.4 อัปเดตผ่าน Wi-Fi (ครั้งต่อ ๆ ไป)

ใน `platformio.local.ini` ใต้ `[env:node_ota]` ตั้ง `upload_port = 192.168.1.60` และ `upload_flags = --auth=รหัสเดียวกับ OTA_PASSWORD` ต้อง flash ผ่าน USB สำเร็จมาก่อนหนึ่งครั้ง

```bash
pio run -e node_ota -t upload
```

**ลำดับสำคัญ:** อัปเดต gateway ก่อน node เสมอ เพราะ node รอ ack จาก gateway

---

## 4. กล้อง (ESP32-CAM)

จากโฟลเดอร์ `firmware/camera`:

```bash
cp src/secrets.example.h src/secrets.h && cp platformio.local.ini.example platformio.local.ini
```

แก้ `secrets.h` เหมือน node (ไม่ต้องใส่รหัสกระถาง กล้องทุกตัวใช้ค่าเหมือนกันได้)

```bash
pio run -e cam -t upload && pio device monitor
```

ต้องเห็น `picture sent: 320x240, ... bytes` ทุกนาที การเล็งกล้องให้ดูภาพบน dashboard แล้วขยับ (ภาพอัปเดตทุก ~60 s)

**จับคู่กับ node:** บน dashboard กล้องใหม่จะขึ้นในหัวข้อ **กล้อง** ว่า “ยังไม่มี node เชื่อม” เลือก node ที่กล้องถ่ายได้จากตรงนั้น (เปลี่ยนภายหลังได้ ไม่ต้องแฟลชใหม่)

---

## 5. Dashboard

จากโฟลเดอร์ `dashboard/web`:

```bash
cp .env.example .env.local
```

เติมค่า `NEXT_PUBLIC_FIREBASE_*` จากข้อ 1.4 แล้วรัน:

```bash
npm install && npm run dev
```

เปิด http://localhost:3000 แล้ว sign in ด้วยอีเมลที่อยู่ใน `allowed_users`

Deploy ขึ้นเว็บจริง (เริ่มจาก `dashboard/web`):

```bash
npm ci && npm run build && cd ../../cloud && firebase deploy --only hosting
```

หลังเข้าได้: ตั้งชื่อกระถาง เลือกชนิดพืช และตรวจช่วงค่าที่เหมาะสม

---

## 6. ฟีเจอร์เสริม

### 6.1 Discord alerts

1. [discord.com/developers/applications](https://discord.com/developers/applications) → New Application → Bot → Reset Token → คัดลอก token
2. OAuth2 → URL Generator: scope `bot`, สิทธิ์ View Channels + Send Messages แล้วเปิด URL เพื่อเชิญ bot
3. เปิด Developer Mode ใน Discord → คลิกขวาที่ channel → Copy Channel ID
4. ใน `/etc/smartflora/gateway.toml` เปิด `[discord]` แล้วใส่ `bot_token`, `channel_id`
5. ทดสอบจาก `~/gateway`:

   ```bash
   .venv/bin/python alerts.py /etc/smartflora/gateway.toml
   ```

### 6.2 AI (Gemini)

1. สร้าง API key ที่ [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)
2. สร้างไฟล์ key บน Pi แล้วใส่หนึ่งบรรทัด `GEMINI_API_KEY=...`

   ```bash
   install -m 600 /dev/null /etc/smartflora/ai.env && nano /etc/smartflora/ai.env
   ```

3. ใน `gateway.toml` เปิด `[ai]` (`interval_s = 1800` ใช้จริง, `120` ตอน demo)
4. ทดสอบ key จาก `~/gateway`:

   ```bash
   set -a && . /etc/smartflora/ai.env && set +a && .venv/bin/python ai.py
   ```

AI ทำงานเฉพาะโหมด auto คำถามแรกมาหลังเริ่ม service 2 นาที

### 6.3 จอสัมผัส

1. ใน `gateway.toml` เปิด `[ui]`
2. ตั้ง PIN (4–8 หลัก):

   ```bash
   cd ~/gateway && .venv/bin/python ui.py set-pin /etc/smartflora/gateway.toml
   ```

3. ติดตั้ง kiosk:

   ```bash
   cd ~/gateway/kiosk && ./setup-kiosk.sh
   ```

4. เริ่ม:

   ```bash
   sudo systemctl restart smartflora-gateway && sudo systemctl start smartflora-kiosk
   ```

จอตะแคง: ตั้ง `KIOSK_ROTATE=1` หรือ `3` ใน `/etc/smartflora/kiosk.env` · ตัวหนังสือเล็ก: ปุ่ม **A** บนแถบบน

**หลังแก้ `gateway.toml` ทุกครั้ง** ต้อง restart:

```bash
sudo systemctl restart smartflora-gateway
```

---

## 7. Calibration

| รายการ | ปรับที่ไหน | วิธี |
|---|---|---|
| ความชื้นดิน | `firmware/node/src/sensors.h` | 7.1 |
| ระดับน้ำในถัง | `gateway.toml` `[tank]` | 7.2 |
| TDS | `gateway.toml` `[tank]` | 7.3 |
| AM2301, DS18B20, BH1750 | โค้ดไม่มีค่าปรับ | 7.4 (ตรวจความแม่น) |
| Relay | `gateway.toml` `[relays]` | 7.5 |
| ปั๊ม | `gateway.toml` `[control]` | 7.6 |
| ปุ่มและ float switch | ไม่มีค่าปรับ | 7.7 (ตรวจการทำงาน) |
| เกณฑ์ auto และแจ้งเตือน | dashboard, `[alerts]` | 7.8 |

> **ข้อควรระวัง:** ค่าที่แก้จากจอสัมผัสถูกเก็บใน `/etc/smartflora/overrides.json` และ **ทับค่าใน `gateway.toml`** ถ้าแก้ `gateway.toml` แล้วค่าไม่เปลี่ยน ให้ดูไฟล์นี้ก่อน ส่วน `check_tank.py` อ่านเฉพาะ `gateway.toml`

### 7.1 ความชื้นดิน

ค่าที่ใช้อยู่คือ `SOIL_DRY_RAW = 0`, `SOIL_WET_RAW = 2680` (หัวแบบ resistive วัดในดินชุ่มที่ระบายน้ำแล้ว หลังค่านิ่งประมาณ 4 นาที) ถ้าเปลี่ยนหัววัดหรือดิน ต้องวัดใหม่

1. เปิด `pio device monitor` และดูค่า `soil_moisture_raw`
2. **ค่าแห้ง:** เสียบหัววัดในดินแห้ง รอ 1 นาที จด 10 ค่าแล้วเฉลี่ย
3. **ค่าเปียก:** รดดินชนิดเดียวกันจนชุ่ม ปล่อยน้ำส่วนเกินไหลออก เสียบที่ความลึกเดิม รอจนค่านิ่ง (อาจ 4 นาที) แล้วเฉลี่ย 10 ค่า
4. แก้ใน [`sensors.h`](../firmware/node/src/sensors.h):

   ```cpp
   constexpr int SOIL_DRY_RAW = 0;     // ค่าเฉลี่ยตอนแห้ง
   constexpr int SOIL_WET_RAW = 2680;  // ค่าเฉลี่ยตอนเปียก
   ```

5. เพิ่ม `FW_VERSION` ใน `main.cpp` แล้ว flash ใหม่ (USB หรือ OTA)
6. ตรวจ: ดินแห้งควรได้ใกล้ 0 % ดินชุ่มใกล้ 100 %

หมายเหตุ

- การวัดค่าเปียกในดินชุ่มให้ % ที่มีความหมายกับเกณฑ์รดน้ำมากกว่าการจุ่มน้ำ ถ้าจะใช้แบบจุ่มน้ำก็ได้ แต่ต้องจดวิธีไว้ในรายงาน
- หัว resistive: ค่า raw ≤ 2 ถูกรายงานเป็น `disconnected` (เป็น `null`) ถ้าดินแห้งสนิทแล้วได้ `null` ให้คง `SOIL_DRY_RAW = 0`
- หัว capacitive: ค่าตอนแห้ง **สูงกว่า** ตอนเปียก ใส่ตามที่วัดได้เลย สูตรรองรับ
- หลาย node ที่ใช้หัววัดต่างกัน ต้องแก้ค่าและ flash แยกทีละตัว

### 7.2 ระดับน้ำในถัง (ultrasonic)

**ถอดไฟปั๊มก่อน** เพื่อไม่ให้ปั๊มทำงานตอนถังว่าง

1. ยึดเซนเซอร์เหนือถังให้หันตั้งฉากกับผิวน้ำ ไม่ให้คลื่นชนผนัง
2. หยุด service:

   ```bash
   sudo systemctl stop smartflora-gateway
   ```

3. ใส่ `empty_distance_cm` ใน `gateway.toml` ตามที่วัดด้วยตลับเมตรก่อน (ถ้าระยะจริงเกิน 1.5 เท่าของค่านี้ จะขึ้น `out_of_range`)
4. **ถังว่าง** รัน แล้วเฉลี่ย `distance` 10 ค่า → `empty_distance_cm`

   ```bash
   cd ~/gateway && .venv/bin/python check_tank.py
   ```

5. **เติมถึงระดับ "เต็ม"** ที่ต้องการ รันคำสั่งเดิม แล้วเฉลี่ย → `full_distance_cm`
6. เติมครึ่งถัง ตรวจว่า `level` ใกล้ 50 % และ `distance` ตรงกับไม้บรรทัด
7. Start service:

   ```bash
   sudo systemctl start smartflora-gateway
   ```

สูตร: `level % = (empty − distance) / (empty − full) × 100`

- `full` ต้องน้อยกว่า `empty` อย่างน้อย 5 cm
- เว้นระยะจากเซนเซอร์ถึงน้ำเต็มให้พ้น blind zone: HC-SR04 ประมาณ 2 cm, **JSN-SR04T โดยทั่วไปประมาณ 20 cm** (ดู datasheet ของรุ่นที่ใช้)
- ถังไม่ใช่ทรงตั้งตรง (เช่น ก้นสอบ) % จะเป็นสัดส่วนความสูง ไม่ใช่ปริมาตร

ถ้าอ่านไม่ได้ `check_tank.py` จะบอกสาเหตุ และมีโหมดทดสอบขา Pi (ถอดสาย ECHO/TRIG ของเซนเซอร์ออก แล้วจัมป์ GPIO 23 กับ 24):

```bash
.venv/bin/python check_tank.py --loopback
```

### 7.3 TDS

ต้องมีค่าอ้างอิง: น้ำยามาตรฐาน (เช่น 1413 µS/cm ซึ่งเท่ากับประมาณ **707 ppm** ในสเกลที่โค้ดใช้) หรือปากกาวัด TDS ที่เชื่อถือได้

1. ล้างหัววัดด้วยน้ำกลั่น ซับให้แห้ง
2. วัดอุณหภูมิของสารละลาย ใส่ใน `water_temp_c`
3. ตั้ง `tds_factor = 1.0`
4. จุ่มหัววัดในสารละลาย (จุ่มเฉพาะส่วนหัว ไม่ชิดผนังภาชนะ) รอ 1 นาที
5. หยุด service แล้วรัน `check_tank.py` เฉลี่ยค่า `tds` 10 ค่า (ภาชนะไม่ใช่ถังจริง ให้ดูเฉพาะ `tds`)
6. คำนวณ: **`tds_factor = ค่าอ้างอิง ÷ ค่าที่อ่านได้`** เช่น 707 ÷ 640 = 1.10
7. ใส่ค่าใหม่ รัน `check_tank.py` อีกครั้ง ควรได้ใกล้ค่าอ้างอิง
8. ตรวจจุดที่สอง (น้ำประปาเทียบกับปากกาวัด) แล้ว start service

`water_temp_c` เป็นค่าคงที่ ตั้งให้ใกล้อุณหภูมิน้ำในถังตอนใช้งานจริง (ผิด 5 °C ค่าคลาดประมาณ 10 %)

### 7.4 AM2301, DS18B20, BH1750

โค้ดไม่มีค่า offset ให้ปรับ ทำได้เฉพาะตรวจเทียบและจดความคลาดเคลื่อน (ใช้เป็นตัวชี้วัด Q3 ใน [test plan](results/test-plan.md))

| เซนเซอร์ | เทียบกับ | วิธี |
|---|---|---|
| AM2301 | เครื่องวัดอุณหภูมิ/ความชื้น | วางติดกันในร่ม รอ 10 นาที จด 10 จุด |
| DS18B20 | เทอร์โมมิเตอร์ | จุ่มน้ำแก้วเดียวกัน (ใช้หัวแบบกันน้ำ) รอ 2 นาที |
| BH1750 | lux meter หรือแอปมือถือ (หยาบ) | วางระนาบเดียวกัน หันทิศเดียวกัน |

### 7.5 Relay (ตรวจก่อนต่อปั๊ม)

1. โหมด manual สั่งเปิด/ปิดปั๊มและพัดลมจาก dashboard
2. ฟังเสียงคลิกและดูไฟ: ต้อง **ติดและดับตรงกับคำสั่ง**
3. ถ้ากลับด้าน: สลับ `active_low` ใน `[relays]`
4. ถ้าติดตลอดและดับเมื่อหยุด service เท่านั้น: สัญญาณ 3.3 V ไม่พอสำหรับบอร์ด 5 V ให้ถอดจัมเปอร์ `JD-VCC` (ต่อ `JD-VCC` → 5 V, `VCC` → 3.3 V) หรือใช้บอร์ดที่รองรับ 3.3 V

### 7.6 ปริมาณน้ำของปั๊ม

1. ให้ปลายท่อลงถ้วยตวง เปิดปั๊มในโหมด manual โดยจับเวลา 10 วินาที
2. อัตราไหล = ปริมาตร ÷ 10 (ml/s)
3. `pump_pulse_s` = น้ำที่อยากให้ต่อรอบ ÷ อัตราไหล
4. `pump_rest_s`: รดหนึ่งรอบแล้วดูว่าค่าความชื้นดินนิ่งภายในกี่วินาที ตั้งให้นานกว่านั้น
5. `pump_max_on_s`: เพดานความปลอดภัย (ต้องไม่น้อยกว่า `pump_pulse_s`)
6. `min_water_level_pct`: ตั้งให้สูงกว่าระดับปากดูดของปั๊ม ปั๊มจะไม่ทำงานแบบแห้ง

### 7.7 ปุ่ม Emergency stop และ float switch

- กดหนึ่งครั้ง: LED บนบอร์ดติด ปั๊มและพัดลมดับ
- กดค้าง 3 วินาที: ปลด
- ยก float switch ให้เป็นน้ำต่ำ: ปั๊มดับทันที กลับเป็นปกติหลังน้ำคงที่ 5 วินาที

ปุ่มนี้ส่งผ่าน Wi-Fi จึงต้องมีสวิตช์ตัดไฟปั๊มแยกไว้เป็นทางหยุดด้วยมือ

### 7.8 เกณฑ์ auto และแจ้งเตือน

โหมด auto ใช้ค่าเฉลี่ยของกระถางที่ online (กรณีไม่มีคำแนะนำจาก AI):

| อุปกรณ์ | เปิดเมื่อ | ปิด |
|---|---|---|
| ปั๊ม | ความชื้นดิน < ขอบล่าง + 5 | ครบ `pump_pulse_s` แล้วพัก `pump_rest_s` |
| พัดลม | อุณหภูมิ > ขอบบน − 1 หรือความชื้น > ขอบบน − 3 | ต่ำกว่าจุดเปิด 0.5 °C และ 2 % |

ช่วงตั้งต้น (แก้ได้ที่หน้า `/plants` หรือรายกระถางบน dashboard):

| พืช | ดิน % | อุณหภูมิ °C | ความชื้นอากาศ % |
|---|---|---|---|
| Tomato | 55–75 | 20–30 | 55–75 |
| Basil | 50–70 | 18–28 | 40–65 |
| Lettuce | 60–80 | 15–22 | 50–70 |
| Chili pepper | 45–65 | 22–32 | 50–70 |

**ทำ 7.1 ก่อนตั้งช่วงความชื้นดิน** เพราะ % ขึ้นกับการ calibrate

แจ้งเตือนอยู่ใน `[alerts]`: `low_water_pct`, `tds_min_ppm`, `tds_max_ppm`, `hold_s`, `repeat_s`, `metrics`

---

## 8. ตรวจรวมหลังติดตั้ง

- [ ] serial ของ node ไม่มี `faults`
- [ ] `check_tank.py` อ่านได้ครบ 10/10
- [ ] dashboard แสดงค่ากระถาง ถัง และภาพจากกล้อง
- [ ] สั่งปั๊มและพัดลมในโหมด manual ได้ และดับจริง
- [ ] Emergency stop ตัดได้
- [ ] ได้ข้อความทดสอบใน Discord
- [ ] ดึงไฟ Pi แล้วเสียบใหม่: ระบบกลับมาเอง และปั๊มดับระหว่างไม่มีไฟ

รายการทดสอบเต็มอยู่ที่ [results/test-plan.md](results/test-plan.md)

## 9. ปัญหาที่พบบ่อย

| อาการ | ตรวจ |
|---|---|
| node ไม่ขึ้นบน dashboard | Wi-Fi 2.4 GHz, serial บรรทัด `Wi-Fi:` และ `gateway:` ชี้ถูกที่ไหม, วงนั้นให้อุปกรณ์คุยกันได้ไหม, รหัส MQTT, `mosquitto_sub` เห็นข้อความไหม |
| serial ขึ้น `backlog: ... not acknowledged` ต่อเนื่อง | service บน Pi ไม่ทำงาน หรือเป็นเวอร์ชันเก่า |
| DS18B20 `disconnected` | ขาด pull-up 4.7 kΩ |
| ultrasonic `no_response` | ไฟ 5 V, divider, TRIG/ECHO, `check_tank.py --loopback` |
| TDS `disconnected` | `i2cdetect -y 1` ต้องเห็น `48` (ลงด้วย `sudo apt install i2c-tools`) |
| ปั๊มไม่ติด | โหมด manual?, ระดับน้ำต่ำกว่า `min_water_level_pct` หรืออ่านไม่ได้, emergency stop ค้าง |
| dashboard อ่านข้อมูลไม่ได้ | อีเมลใน `allowed_users` (ตัวพิมพ์เล็ก), deploy rules แล้วหรือยัง |
