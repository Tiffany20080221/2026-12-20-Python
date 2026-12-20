import time
import json

# ==============================================================================
# 1. 硬體模組匯入與「無硬體防崩潰」保護（對應驗收：例外處理 / 沒有硬體也不崩潰）
# ==============================================================================
try:
    import network                                  # ESP32 Wi-Fi 網路功能
    from machine import Pin, PWM, time_pulse_us     # 腳位控制、PWM 音頻輸出、微秒計時
    from umqtt.simple import MQTTClient             # MQTT 通訊協定客戶端
    HARDWARE_AVAILABLE = True                       # 標記目前在真正的 ESP32 硬體上執行
except ImportError as import_error:
    # 如果在一般電腦（沒有 ESP32 韌體環境）執行，會進到這裡而不會直接報錯崩潰
    HARDWARE_AVAILABLE = False
    print(f"[警告] 偵測不到 ESP32 硬體模組（{import_error}），已進入無硬體保護模式。")

# ==============================================================================
# 2. 讀取外部設定檔（對應驗收：禁止硬寫 Wi-Fi 密碼，需分離至 wifi_config.py）
# ==============================================================================
try:
    import wifi_config                              # 讀取存有真實 Wi-Fi 帳密的本地設定檔
except ImportError:
    wifi_config = None
    print("[錯誤] 找不到 wifi_config.py，請先複製 wifi_config.example.py 並填入設定。")

# ==============================================================================
# 3. MQTT Topic 設定與警報參數初始化
# ==============================================================================
STUDENT_ID = wifi_config.STUDENT_ID if wifi_config else "D1546703"
# 發布（Publish）距離資料用的主題
TOPIC_DATA_PUB = f"fcu115iot/{STUDENT_ID}/data".encode()
# 訂閱（Subscribe）遠端控制指令用的主題
TOPIC_CTRL_SUB = f"fcu115iot/{STUDENT_ID}/control".encode()

alarm_threshold_cm = 50.0   # 預設警報距離門檻：小於 50 公分就播放旋律
buzzer_enabled = True       # 蜂鳴器總開關（可透過 MQTT 遠端關閉靜音）

# 定義每個音符對應的頻率 (Hz)，REST 代表休止符（不發聲）
NOTE_FREQUENCIES = {
    "C4": 262, "D4": 294, "E4": 330,
    "F4": 349, "G4": 392, "A4": 440, "REST": 0,
}

# 定義要播放的旋律：格式為 (音符名稱, 持續秒數) -> 這裡是小星星前奏
ALARM_MELODY = [
    ("C4", 0.25), ("C4", 0.25), ("G4", 0.25), ("G4", 0.25),
    ("A4", 0.25), ("A4", 0.25), ("G4", 0.50),
]

# 只有在 ESP32 硬體環境下才初始化腳位，避免電腦端測試時報錯
if HARDWARE_AVAILABLE:
    trigger_pin = Pin(5, Pin.OUT)   # 超聲波發射腳 TRIG 接 GPIO 5
    echo_pin = Pin(18, Pin.IN)      # 超聲波接收腳 ECHO 接 GPIO 18
    buzzer_pwm = PWM(Pin(25))      # 無源蜂鳴器接 GPIO 25（透過 PWM 控制音高）
    buzzer_pwm.duty(0)              # 開機先設為靜音（工作週期 0）


# ==============================================================================
# 4. 超聲波距離量測函式（對應驗收：自訂函式、docstring、感測器輸入）
# ==============================================================================
def get_distance() -> float | None:
    """量測 HC-SR04 超聲波距離（公分）。"""
    if not HARDWARE_AVAILABLE:
        return None
    # 發送一個 10 微秒的高電位脈衝，通知超聲波模組射出音波
    trigger_pin.off()
    time.sleep_us(2)
    trigger_pin.on()
    time.sleep_us(10)
    trigger_pin.off()

    # 計算 ECHO 腳維持高電位的時間（微秒），超過 30000us (30ms) 視為逾時
    duration_us = time_pulse_us(echo_pin, 1, 30000)
    if duration_us < 0:
        return None
    # 聲音來回距離公式：(時間 / 2) / 29.1 ≈ 公分，取到小數第 1 位
    return round((duration_us / 2) / 29.1, 1)


# ==============================================================================
# 5. 蜂鳴器播放旋律函式（對應驗收：致動器輸出）
# ==============================================================================
def play_melody(melody: list) -> None:
    """透過 PWM 驅動無源蜂鳴器播放指定旋律。"""
    if not HARDWARE_AVAILABLE:
        return
    for note_name, duration_sec in melody:
        frequency = NOTE_FREQUENCIES.get(note_name, 0)  # 查表取得音符頻率
        if frequency > 0:
            buzzer_pwm.freq(frequency)  # 設定聲音頻率（決定音高）
            buzzer_pwm.duty(512)        # 打開音量（50% 工作週期，ESP32 滿值為 1023）
        else:
            buzzer_pwm.duty(0)          # 休止符：靜音
        time.sleep(duration_sec)        # 維持這個音的拍子長度
        buzzer_pwm.duty(0)              # 每個音之間短暫停頓，避免音符黏在一起
        time.sleep(0.05)


# ==============================================================================
# 6. Wi-Fi 連線函式
# ==============================================================================
def connect_wifi() -> bool:
    """連線至 Wi-Fi 網路，最多嘗試 20 次避免無限卡死。"""
    if not HARDWARE_AVAILABLE or wifi_config is None:
        return False
    wlan = network.WLAN(network.STA_IF) # 啟用 ESP32 的 Wi-Fi 基地台連線模式
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(wifi_config.WIFI_SSID, wifi_config.WIFI_PASS)
        attempts = 0
        # 最多等 20 次（每次 0.5 秒 = 10 秒），避免連不上時程式永久卡住
        while not wlan.isconnected() and attempts < 20:
            time.sleep(0.5)
            attempts += 1
    if wlan.isconnected():
        print("Wi-Fi 已連線:", wlan.ifconfig()[0])
        return True
    print("[錯誤] Wi-Fi 連線逾時。")
    return False


# ==============================================================================
# 7. MQTT 訂閱回呼函式（對應驗收：MQTT Subscribe 遠端控制）
# ==============================================================================
def on_control_message(topic: bytes, msg: bytes) -> None:
    """處理 MQTT 訂閱的控制指令，動態修改距離門檻或蜂鳴器開關。"""
    global alarm_threshold_cm, buzzer_enabled   # 宣告要修改外部的全域變數
    try:
        # 將收到的 bytes 轉成文字，再解析成 JSON 字典
        data = json.loads(msg.decode("utf-8"))
        if "threshold" in data:
            alarm_threshold_cm = float(data["threshold"])
        if "buzzer" in data:
            buzzer_enabled = bool(data["buzzer"])
        print(f"已更新設定 -> 門檻: {alarm_threshold_cm:.1f} cm, 蜂鳴器: {buzzer_enabled}")
    except Exception as parse_error:
        print("無效的控制指令:", parse_error)


# ==============================================================================
# 8. 遞迴函式：指數退避重試連線 MQTT（對應驗收：W10 至少 1 個遞迴函式）
# ==============================================================================
def connect_mqtt_with_retry(client, retries_left: int = 3, delay_sec: float = 1.0) -> bool:
    """使用遞迴實作指數退避重試連線至 MQTT Broker。"""
    try:
        client.connect()
        client.subscribe(TOPIC_CTRL_SUB)  # 連上後順便訂閱控制主題
        print("MQTT 已連線並訂閱:", TOPIC_CTRL_SUB.decode())
        return True
    except Exception as mqtt_error:
        # 【遞迴終止條件】：如果剩餘重試次數 <= 0，就放棄並回傳 False
        if retries_left <= 0:
            print("MQTT 連線失敗，已達最大重試次數:", mqtt_error)
            return False
        # 等待時間每次乘以 2（1秒 -> 2秒 -> 4秒），避免短時間狂撞伺服器
        print(f"MQTT 連線失敗 ({mqtt_error})，{delay_sec:.1f} 秒後重試...")
        time.sleep(delay_sec)
        # 【遞迴呼叫自己】：次數減 1，等待時間加倍
        return connect_mqtt_with_retry(client, retries_left - 1, delay_sec * 2)


# ==============================================================================
# 9. 主程式迴圈
# ==============================================================================
def main() -> None:
    """主程式：量測超聲波距離、發布 MQTT，並在距離小於門檻時播放旋律。"""
    # 若缺乏硬體或設定檔，直接提示並結束，不讓程式崩潰
    if not HARDWARE_AVAILABLE or wifi_config is None:
        print("[提示] 缺乏硬體或設定檔，程式已安全結束。")
        return

    if not connect_wifi():
        return

    # 建立 MQTT 物件並指定收到訂閱訊息時要呼叫 on_control_message
    client = MQTTClient(
        client_id=STUDENT_ID,
        server=wifi_config.BROKER,
        port=wifi_config.MQTT_PORT,
    )
    client.set_callback(on_control_message)

    # 使用上面的遞迴函式進行連線
    if not connect_mqtt_with_retry(client):
        return

    # 進入無限迴圈，每 2 秒執行一次偵測與回報
    while True:
        try:
            client.check_msg()          # 檢查有沒有收到遠端發來的控制指令
            dist_val = get_distance()   # 呼叫超聲波函式取得距離

            # 判斷條件：有成功讀到距離，且小於門檻（預設 50 公分）
            is_alarm = dist_val is not None and dist_val < alarm_threshold_cm

            # 把資料打包成字典（dict），準備轉成 JSON 傳送
            payload = {
                "sid": STUDENT_ID,
                "distance": dist_val,
                "alarm": is_alarm,
            }

            msg = json.dumps(payload)           # 將字典轉為 JSON 字串
            client.publish(TOPIC_DATA_PUB, msg) # 發布（Publish）到 MQTT Broker
            print("已發送:", msg)

            # 如果觸發警報且蜂鳴器沒被遠端靜音，就播放旋律
            if is_alarm and buzzer_enabled:
                print(f"距離 {dist_val:.1f} cm < {alarm_threshold_cm:.1f} cm，蜂鳴器播放旋律！")
                play_melody(ALARM_MELODY)

        except Exception as loop_error:
            # 單次讀取或發送失敗時只印出錯誤，不讓整個迴圈掛掉
            print("讀取或發送失敗:", loop_error)

        time.sleep(2)  # 休息 2 秒後進行下一輪偵測


# 只有直接執行這個檔案時才會啟動 main()（對應驗收：W11 模組與套件）
if __name__ == "__main__":
    main()
