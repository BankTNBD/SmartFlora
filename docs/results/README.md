# docs/results — ผลทดสอบและ metric

## Packet delivery ratio และ uptime ของ sensor node

[`tools/link_metrics.py`](../../tools/link_metrics.py) คำนวณจาก log ของ MQTT (ใช้ Python 3 อย่างเดียว ไม่ต้องลงไลบรารี)

1. บน Pi เริ่มบันทึก แล้วเปิดทิ้งไว้ตลอดการทดสอบ (แทน `MQTT_PASSWORD` ด้วยรหัสของ broker และห้าม commit):

   ```bash
   nohup mosquitto_sub -h localhost -u smartflora -P 'MQTT_PASSWORD' -t 'smartflora/v1/+/telemetry' -t 'smartflora/v1/+/status' -F '%I %t %p' >> ~/telemetry.log &
   ```

2. ดูผลได้ทุกเมื่อ (รันจากโฟลเดอร์ของ repo หรือคัดลอกไฟล์สคริปต์ไปไว้บน Pi):

   ```bash
   python3 tools/link_metrics.py ~/telemetry.log
   ```

   เลือกช่วง 24 ชั่วโมงที่ต้องการด้วย `--start 2026-12-06T08:00:00 --end 2026-12-07T08:00:00`

3. เลิกบันทึก:

   ```bash
   pkill mosquitto_sub
   ```

| ผลในรายงานของสคริปต์ | ความหมาย |
|---|---|
| packet delivery | sample ที่อยู่ใน log ÷ sample ที่ node นับ (`seq`) ระหว่างตัวแรกกับตัวสุดท้ายที่ได้รับของแต่ละ boot |
| per whole hour | อัตราเดียวกันแยกรายชั่วโมง พร้อมค่าเฉลี่ย ต่ำสุด และสูงสุด |
| with restarts | นับ sample ที่หายก่อนข้อความแรกหลัง reset ว่าสูญหายด้วย |
| availability | สัดส่วนเวลาที่ไม่อยู่ในช่วงเงียบนานเกิน 15 s |
| resets, longest run without reset | จาก boot counter, `uptime_s` และ `reset_reason` |

ข้อจำกัด: sample หลังตัวสุดท้ายที่ได้รับก่อน reset หรือก่อนจบ log นับไม่ได้ จึงเห็นเฉพาะใน availability; ถ้า `mosquitto_sub` หรือ broker หยุด จะดูเหมือน sample หาย; ค่านี้คือการส่งจาก node ถึง broker บน gateway ไม่ใช่ถึง dashboard

สิ่งที่ควรจดคู่กับผล: วันเวลา ตำแหน่ง node และ router ระยะและสิ่งกีดขวาง และเวอร์ชันเฟิร์มแวร์

Unit test ของสคริปต์: `cd tools && python3 -m unittest test_link_metrics`
