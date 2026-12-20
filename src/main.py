import json
import paho.mqtt.client as mqtt
# 匯入自己寫的儲存模組（對應驗收：W11 程式拆成多個 .py 模組）
from storage import save_record_csv, save_records_json

# ==============================================================================
# 1. MQTT 連線參數與歷史紀錄容器初始化（對應驗收：W06–W07 list 容器）
# ==============================================================================
BROKER = "mqtt.clearsky.idv.tw"
PORT = 1883
TOPIC_DATA = "fcu115iot/D1546703/data"      # 訂閱 ESP32 傳來的感測資料
TOPIC_CTRL = "fcu115iot/D1546703/control"   # 發布遠端控制指令給 ESP32

# 用 list 存放程式啟動後收到的所有歷史讀數（每一筆都是 dict）
history_records = []


# ==============================================================================
# 2. MQTT 連線成功回呼函式
# ==============================================================================
def on_connect(client, userdata, flags, rc, properties=None):
    """當成功連線至 MQTT Broker 時自動觸發，並訂閱資料主題。"""
    print(f"已連線到 MQTT Broker，訂閱主題：{TOPIC_DATA}")
    client.subscribe(TOPIC_DATA)


# ==============================================================================
# 3. MQTT 收到訊息回呼函式（對應驗收：W02–W03 f-string 精度控制、W12 例外處理）
# ==============================================================================
def on_message(client, userdata, msg):
    """當收到 ESP32 發布的距離資料時，解析、印出並存檔。"""
    try:
        # 將收到的 bytes 訊息解碼為字串，再解析成 Python 字典（dict）
        data = json.loads(msg.payload.decode("utf-8"))
        dist = data.get("distance")     # 取得距離（可能為 float 或 None）
        alarm = data.get("alarm")       # 取得警報狀態（bool）

        # 使用 f-string 格式化輸出，:.1f 控制小數點後顯示 1 位
        if dist is not None:
            print(f"[收到資料] 距離：{dist:.1f} cm | 警報：{alarm}")
        else:
            print(f"[收到資料] 距離：逾時(None) | 警報：{alarm}")

        # 將這筆資料加入歷史紀錄清單（list），並同步寫入 CSV 與 JSON 檔案
        history_records.append(data)
        save_record_csv(data)
        save_records_json(history_records)
    except Exception as e:
        # 若收到格式錯誤的 JSON 訊息，印出錯誤而不讓程式當機
        print(f"[錯誤] 解析資料失敗：{e}")


# ==============================================================================
# 4. 主程式與 CLI 互動介面（對應驗收：W02–W03 input() 驗證與流程控制）
# ==============================================================================
def main():
    """啟動 MQTT 背景接收迴圈，並提供終端機介面讓使用者動態修改警報門檻。"""
    # 建立 MQTT Client（使用 paho-mqtt 2.x 的 Callback API 版本）
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, 60)

    # loop_start() 會開一條背景執行緒持續接收 MQTT 訊息，才不會卡住下面的 input()
    client.loop_start()

    print("=== ESP32 超聲波警報系統 CLI 控制台 ===")
    print("輸入數字可動態修改警報距離門檻（cm），輸入 q 離開。")

    try:
        while True:
            # 讀取使用者輸入，並用 strip() 去除前後多餘的空白鍵
            user_input = input("請輸入新門檻 (cm) 或 q: ").strip()
            # 如果輸入 q 或 Q，就跳出迴圈準備結束程式
            if user_input.lower() == "q":
                break
            try:
                # 嘗試將輸入的文字轉成浮點數
                threshold = float(user_input)
                # 數值範圍驗證：距離門檻必須大於 0
                if threshold <= 0:
                    print("請輸入大於 0 的數字。")
                    continue
                # 打包成 JSON 字串，發布到控制主題通知 ESP32 修改門檻
                payload = json.dumps({"threshold": threshold})
                client.publish(TOPIC_CTRL, payload)
                print(f"已發送新門檻：{threshold:.1f} cm")
            except ValueError:
                # 使用者輸入非數字文字時（例如打錯字）捕捉例外並提示重輸
                print("輸入無效，請輸入數字（例如 30）或 q。")
    finally:
        # 無論正常離開或按 Ctrl+C，都確保先停止背景執行緒再斷開 MQTT 連線
        client.loop_stop()
        client.disconnect()
        print("已安全關閉程式。")


# 只有直接執行這個檔案時才啟動 main()（對應驗收：W11）
if __name__ == "__main__":
    main()