import network
import time
import json
import machine

from machine import Pin, PWM, time_pulse_us
from umqtt.simple import MQTTClient

# =====================================
# 1. 基本設定（完全保留你原本的 MQTT 與 Wi-Fi 設定）
# =====================================

STUDENT_ID = "D1546703"

WIFI_SSID = "yi__02.21"
WIFI_PASS = "0123456789"

MQTT_BROKER = "mqtt.clearsky.idv.tw"
MQTT_PORT = 1883
MQTT_USER = "aita"
MQTT_PASS = "AITAb109"

CLIENT_ID = STUDENT_ID.encode()

TOPIC = (STUDENT_ID + "/aita/esp32/dht11").encode()
TOPIC_CMD = (STUDENT_ID + "/aita/esp32/cmd").encode()

INTERVAL = 3

# =====================================
# 2. 超音波感測器
# =====================================

trig = Pin(5, Pin.OUT)
echo = Pin(18, Pin.IN)

trig.off()

# =====================================
# 3. 無源蜂鳴器設定（GPIO 19、低電平觸發 PWM）
# =====================================

BUZZER_PIN = 19
buzzer = PWM(Pin(BUZZER_PIN))
buzzer.duty(1023)  # 低電平觸發：1023（高電平）才是靜音，0 會一直叫！

alarm_enabled = True

# 提醒旋律：(頻率 Hz, 持續時間 ms)，0 代表休止符（停頓）
MELODY = [
    (523, 180),   # Do
    (659, 180),   # Mi
    (784, 180),   # Sol
    (1047, 300),  # 高音 Do
    (0, 100),     # 停頓
    (784, 150),   # Sol
    (1047, 350),  # 高音 Do
]

def buzzer_off():
    """真正關閉低電平觸發蜂鳴器（設為高電平 1023）。"""
    buzzer.duty(1023)

def play_melody():
    """使用 PWM 播放提醒旋律。"""
    if not alarm_enabled:
        buzzer_off()
        return
    for freq, duration_ms in MELODY:
        if freq == 0:
            buzzer_off()             # 休止符：靜音
        else:
            buzzer.freq(freq)        # 設定音高頻率 (Hz)
            buzzer.duty(512)         # 設定音量（50% 占空比）
        time.sleep_ms(duration_ms)
    buzzer_off()                     # 播完立刻靜音
# =====================================
# 4. 超音波距離測量
# =====================================

def read_distance():
    """測量距離並回傳公分數。"""
    try:
        trig.off()
        time.sleep_us(3)
        trig.on()
        time.sleep_us(10)
        trig.off()

        duration = time_pulse_us(echo, 1, 40000)

        if duration == -2:
            print("未偵測到回波開始")
            return None
        elif duration == -1:
            print("回波未正常結束")
            return None

        distance = duration * 0.0343 / 2

        if distance < 2 or distance > 400:
            print("超出測量範圍")
            return None

        return round(distance, 2)

    except Exception as e:
        print("超音波錯誤：", e)
        return None

# =====================================
# 5. Wi-Fi 連線
# =====================================

def wifi_connect():
    """連接Wi-Fi並等待取得IP。"""
    print("Starting Wi-Fi...")
    wlan = network.WLAN(network.STA_IF)

    if wlan.isconnected():
        print("Wi-Fi IP:", wlan.ifconfig()[0])
        return wlan

    print("Resetting Wi-Fi...")
    wlan.active(False)
    time.sleep(2)
    wlan.active(True)
    time.sleep(2)

    print("Connecting to:", WIFI_SSID)
    wlan.connect(WIFI_SSID, WIFI_PASS)

    for i in range(30):
        if wlan.isconnected():
            break
        print("Waiting...", i + 1)
        print("Status:", wlan.status())
        time.sleep(1)

    if not wlan.isconnected():
        wlan.active(False)
        raise RuntimeError("Wi-Fi connect failed")

    print("Wi-Fi IP:", wlan.ifconfig()[0])
    return wlan

# =====================================
# 6. MQTT 遠端控制
# =====================================

def mqtt_callback(topic, msg):
    """接收Node-RED控制指令。"""
    global alarm_enabled
    print("收到指令：", msg)

    if topic == TOPIC_CMD:
        if msg == b"ON":
            alarm_enabled = True
            print("蜂鳴器自動控制開啟")
        elif msg == b"OFF":
            alarm_enabled = False
            buzzer.duty(0)
            print("蜂鳴器關閉")

# =====================================
# 7. MQTT 連線
# =====================================

def mqtt_connect():
    """連接MQTT伺服器並訂閱控制Topic。"""
    c = MQTTClient(
        CLIENT_ID,
        MQTT_BROKER,
        port=MQTT_PORT,
        user=MQTT_USER.encode(),
        password=MQTT_PASS.encode(),
        keepalive=60
    )
    c.set_callback(mqtt_callback)
    c.connect()
    c.subscribe(TOPIC_CMD)

    print("MQTT connected:", MQTT_BROKER)
    print("Publish Topic:", TOPIC)
    print("Subscribe Topic:", TOPIC_CMD)
    return c

# =====================================
# 8. 主程式
# =====================================

def main():
    """執行超音波距離讀取、無源蜂鳴器旋律控制與MQTT傳輸。"""
    client = None
    wlan = network.WLAN(network.STA_IF)

    print("================================")
    print("門口接近警報系統")
    print("學號：", STUDENT_ID)
    print("================================")
    time.sleep(2)

    try:
        while True:
            # 讀取距離
            distance = read_distance()

            # 距離小於 50 公分時播放旋律
            alarm_triggered = False
            if distance is not None and distance < 50:
                print("警告：距離小於 50 公分，播放旋律！")
                play_melody()
                alarm_triggered = True
            else:
                buzzer.duty(0)

            # 顯示感測資料
            print("================================")
            print("距離：", distance, "cm")
            print("警報：", "響鈴中" if alarm_triggered else "待機")
            print("================================")

            # 建立JSON資料
            payload = json.dumps({
                "distance": distance,
                "alarm": alarm_triggered
            })

            try:
                # 檢查Wi-Fi連線
                if not wlan.isconnected():
                    client = None
                    wlan = wifi_connect()

                # 檢查MQTT連線
                if client is None:
                    client = mqtt_connect()

                # 接收遠端控制指令
                client.check_msg()

                # 發布MQTT資料
                client.publish(
                    TOPIC,
                    payload.encode(),
                    retain=False,
                    qos=0
                )
                print("Published:", payload)

            except Exception as e:
                print("連線錯誤：", e)
                print("準備重新連線...")
                if client is not None:
                    try:
                        client.disconnect()
                    except Exception:
                        pass
                client = None

            # 等待3秒
            time.sleep(INTERVAL)

    except KeyboardInterrupt:
        print("程式停止")

    finally:
        buzzer.duty(0)
        if client is not None:
            try:
                client.disconnect()
            except Exception:
                pass

# =====================================
# 9. 執行程式
# =====================================

if __name__ == "__main__":
    main()

