import csv
import json
from pathlib import Path

# 定義資料儲存的資料夾與檔案路徑
DATA_DIR = Path("data")
CSV_PATH = DATA_DIR / "records.csv"
JSON_PATH = DATA_DIR / "records.json"


# ==============================================================================
# 1. CSV 附加寫入函式（對應驗收：W12 with open 檔案操作與 try/except 例外處理）
# ==============================================================================
def save_record_csv(record: dict) -> None:
    """將單筆感測資料附加寫入 CSV 檔案。"""
    try:
        # 確保 data/ 資料夾存在，若已存在則不報錯
        DATA_DIR.mkdir(exist_ok=True)
        # 檢查 CSV 檔案是否已經存在，用來決定要不要寫入標題列（header）
        file_exists = CSV_PATH.exists()

        # 使用 with open 自動管理檔案開關，mode="a" 代表附加在檔案最後方不覆蓋舊資料
        with open(CSV_PATH, mode="a", newline="", encoding="utf-8") as f:
            # 指定 CSV 的三個欄位名稱，須與 MQTT 傳來的字典 key 一致
            writer = csv.DictWriter(f, fieldnames=["sid", "distance", "alarm"])
            if not file_exists:
                writer.writeheader()    # 若是新檔案，先寫入欄位標題列
            writer.writerow(record)     # 寫入這一筆感測資料
    except OSError as e:
        # 檔案權限不足或磁碟空間問題時捕捉例外，避免整個程式崩潰
        print(f"[錯誤] CSV 寫入失敗：{e}")


# ==============================================================================
# 2. JSON 歷史紀錄寫入函式（對應驗收：W12 with open 檔案操作與 list 容器存取）
# ==============================================================================
def save_records_json(records: list) -> None:
    """將歷史紀錄清單存成 JSON 檔案。"""
    try:
        DATA_DIR.mkdir(exist_ok=True)
        # mode="w" 代表重新寫入完整的歷史紀錄清單（list of dict）
        with open(JSON_PATH, mode="w", encoding="utf-8") as f:
            # ensure_ascii=False 保留中文不被轉碼；indent=2 讓檔案排版整齊好閱讀
            json.dump(records, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"[錯誤] JSON 寫入失敗：{e}")
