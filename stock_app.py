import streamlit as st
import pandas as pd
import requests
import urllib3
from datetime import datetime
import plotly.graph_objects as go
from plotly.subplots import make_subplots

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303, 2881, 2603, 3231, 2356"

IND_MAP = {
    "01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維",
    "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙工業",
    "10": "鋼鐵工業", "11": "橡膠工業", "12": "汽車工業", "14": "建材營造",
    "15": "航運業", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨",
    "20": "其他", "21": "化學工業", "22": "生技醫療業", "23": "油電燃氣業",
    "24": "半導體業", "25": "電腦及週邊設備業", "26": "光電業", "27": "通信網路業",
    "28": "電子零組件業", "29": "電子通路業", "30": "資訊服務業", "31": "其他電子業",
    "32": "文化創意業", "33": "農業科技業", "34": "電子商務", "35": "綠能環保",
    "36": "數位雲端", "37": "運動休閒", "38": "居家生活"
}

# --- 1. 取得全台灣上市櫃中文名稱、產業類別與最新收盤行情 (證交所/櫃買官方OpenAPI，零封鎖) ---
@st.cache_data(ttl=3600)
def get_tw_market_snapshot():
    info_dict = {}
    headers = {"User-Agent": "Mozilla/5.0"}
    # 上市公司基本資料
    try:
        r1 = requests.get("https://twse.com.tw", headers=headers, timeout=15, verify=False).json()
        for item in r1:
            code = str(item.get("公司代號", "")).strip()
            if len(code) == 4 and code.isdigit():
                info_dict[code] = {
                    "name": str(item.get("公司簡稱", code)).strip(),
                    "industry": IND_MAP.get(str(item.get("產業別", "")).strip().zfill(2), "其他產業"),
                    "market": "上市", "close": 0.0, "vol": 0
                }
    except Exception:
        pass
    # 上櫃公司基本資料
    try:
        r2 = requests.get("https://tpex.org.tw", headers=headers, timeout=15, verify=False).json()
        for item in r2:
            code = str(item.get("公司代號", "")).strip()
            if len(code) == 4 and code.isdigit():
                info_dict[code] = {
                    "name": str(item.get("公司簡稱", code)).strip(),
                    "industry": IND_MAP.get(str(item.get("產業別", "")).strip().zfill(2), "其他產業"),
                    "market": "上櫃", "close": 0.0, "vol": 0
                }
    except Exception:
        pass
    # 抓取上市每日收盤行情 (一次取得全市場最新成交價與成交量)
    try:
        r3 = requests.get("https://twse.com.tw", headers=headers, timeout=15, verify=False).json()
        for item in r3:
            code = str(item.get("Code", "")).strip()
            if code in info_dict:
                try:
                    info_dict[code]["close"] = float(str(item.get("ClosingPrice", "0")).replace(",", ""))
                    info_dict[code]["vol"] = int(float(str(item.get("TradeVolume", "0")).replace(",", "")) // 1000)
                except Exception:
                    pass
    except Exception:
        pass
    # 抓取上櫃每日收盤行情
    try:
        r4 = requests.get("https://tpex.org.tw", headers=headers, timeout=15, verify=False).json()
        for item in r4:
            code = str(item.get("SecuritiesCompanyCode", "")).strip()
            if code in info_dict:
                try:
                    info_dict[code]["close"] = float(str(item.get("Close", "0")).replace(",", ""))
                    info_dict[code]["vol"] = int(float(str(item.get("TradingShares", "0")).replace(",", "")) // 1000)
                except Exception:
                    pass
    except Exception:
        pass

    # 內建常用股保底，確保任何環境都能正常運作
    fallback = {
        "2303": {"name": "聯電", "industry": "半導體業", "market": "上市", "close": 0.0, "vol": 0},
        "2881": {"name": "富邦金", "industry": "金融保險業", "market": "上市", "close": 0.0, "vol": 0},
        "2603": {"name": "長榮", "industry": "航運業", "market": "上市", "close": 0.0, "vol": 0},
        "3231": {"name": "緯創", "industry": "電腦及週邊設備業", "market": "上市", "close": 0.0, "vol": 0},
        "2356": {"name": "英業達", "industry": "電腦及週邊設備業", "market": "上市", "close": 0.0, "vol": 0}
    }
    for k, v in fallback.items():
        if k not in info_dict:
            info_dict[k] = v
    return info_dict

# --- 2. 取得個股歷史K線 (使用 Yahoo Query v8 JSON 直連介面，繞過 yfinance 套件封鎖，秒速出圖) ---
@st.cache_data(ttl=600)
def fetch_yahoo_v8_chart(stock_code, market, tf_label):
    clean_code = stock_code.split(".")[0].strip()
    suffix = ".TW" if market == "上市" else ".TWO"
    symbol = clean_code + suffix
    
    # 對應 Yahoo v8 API 參數
    param_map = {
        "1分鐘": ("1m", "5d"),
        "5分鐘": ("5m", "1mo"),
        "15分鐘": ("15m", "1mo"),
        "60分鐘": ("60m", "3mo"),
        "日線": ("1d", "5y"),
        "週線": ("1wk", "10y"),
        "月線": ("1mo", "max")
    }
    interval, rng = param_map.get(tf_label, ("1d", "5y"))
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    }
    
    for sfx in [suffix, ".TWO" if suffix == ".TW" else ".TW"]:
        try:
            url = f"https://yahoo.com{clean_code}{sfx}?interval={interval}&range={rng}"
            res = requests.get(url, headers=headers, timeout=10).json()
            result = res.get("chart", {}).get("result")
            if not result:
                continue
            data = result[0]
            timestamps = data.get("timestamp", [])
            quote = data.get("indicators", {}).get("quote", [{}])[0]
            if not timestamps or not quote.get("close"):
                continue
            
            df = pd.DataFrame({
                "Open": quote.get("open"),
                "High": quote.get("high"),
                "Low": quote.get("low"),
                "Close": quote.get("close"),
                "Volume": quote.get("volume")
            }, index=pd.to_datetime(timestamps, unit="s", utc=True).tz_convert("Asia/Taipei"))
            df = df.dropna(subset=["Open", "High", "Low", "Close"])
            if len(df) < 20:
                continue

            c = df["Close"]
            df["MA5"] = c.rolling(5).mean()
            df["MA10"] = c.rolling(10).mean()
            df["MA20"] = c.rolling(20).mean()
            df["MA60"] = c.rolling(60).mean()
            std20 = c.rolling(20).std()
            df["BB_UPPER"] = df["MA20"] + (2 * std20)
            df["BB_LOWER"] = df["MA20"] - (2 * std20)
            df["MACD_LINE"] = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
            df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9, adjust=False).mean()
            df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
            return df
        except Exception:
            continue
    return None

# --- 3. 檢查嚴格長線海選條件 (不限股價、不限檔數，全數符合才入選) ---
def check_strict_long_term(code, market):
    df_d = fetch_yahoo_v8_chart(code, market, "日線")
    if df_d is None or len(df_d) < 65:
        return False, 0, 0
    latest_close = float(df_d["Close"].iloc[-1])
    latest_vol = float(df_d["Volume"].iloc[-1])
    if latest_vol < 300000: # 基本流動性濾網 (>300張)
        return False, latest_close, latest_vol

    # 日線：5>20>60MA 且 MACD柱狀體 > 0 且上升
    if not (df_d["MA5"].iloc[-1] > df_d["MA20"].iloc[-1] > df_d["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_d["MACD_HIST"].iloc[-1] > 0 and df_d["MACD_HIST"].iloc[-1] > df_d["MACD_HIST"].iloc[-2]):
        return False, latest_close, latest_vol

    # 週線：5>20>60MA 且 快慢線 > 0 且 柱狀體 > 0 且上升
    df_w = fetch_yahoo_v8_chart(code, market, "週線")
    if df_w is None or len(df_w) < 65:
        return False, latest_close, latest_vol
    if not (df_w["MA5"].iloc[-1] > df_w["MA20"].iloc[-1] > df_w["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_w["MACD_LINE"].iloc[-1] > 0 and df_w["MACD_SIGNAL"].iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (df_w["MACD_HIST"].iloc[-1] > 0 and df_w["MACD_HIST"].iloc[-1] > df_w["MACD_HIST"].iloc[-2]):
        return False, latest_close, latest_vol

    # 月線：5>20>60MA 且 快慢線 > 0 且 柱狀體連2根 > 0
    df_m = fetch_yahoo_v8_chart(code, market, "月線")
    if df_m is None or len(df_m) < 62:
        return False, latest_close, latest_vol
    if not (df_m["MA5"].iloc[-1] > df_m["MA20"].iloc[-1] > df_m["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_m["MACD_LINE"].iloc[-1] > 0 and df_m["MACD_SIGNAL"].iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (df_m["MACD_HIST"].iloc[-1] > 0 and df_m["MACD_HIST"].iloc[-2] > 0):
        return False, latest_close, latest_vol

    return True, latest_close, latest_vol

# --- 4. 檢查盤中短線共振條件 ---
def check_intraday_signals(code, market):
    d60 = fetch_yahoo_v8_chart(code, market, "60分鐘")
    d15 = fetch_yahoo_v8_chart(code, market, "15分鐘")
    d5 = fetch_yahoo_v8_chart(code, market, "5分鐘")
    d1 = fetch_yahoo_v8_chart(code, market, "1分鐘")
    if any(d is None or len(d) < 60 for d in [d60, d15, d5, d1]):
        return False, "資料不足(非開盤時段)"
    c60 = (d60["MACD_HIST"].iloc[-1] > 0) and (d60["MACD_HIST"].iloc[-1] > d60["MACD_HIST"].iloc[-2]) and (d60["MA5"].iloc[-1] > d60["MA20"].iloc[-1] > d60["MA60"].iloc[-1])
    c15 = (d15["MACD_HIST"].iloc[-2] <= 0) and (d15["MACD_HIST"].iloc[-1] > 0)
    c5 = (d5["MACD_HIST"].iloc[-2] <= 0) and (d5["MACD_HIST"].iloc[-1] > 0)
    c1 = d1["MACD_HIST"].iloc[-1] > d1["MACD_HIST"].iloc[-2]
    if c60 and c15 and c5 and c1:
        return True, "🔥 100% 全部短線共振觸發！"
    st_list = [x for x, ok in [("60分多頭✓", c60), ("15分翻紅✓", c15), ("5分翻紅✓", c5), ("1分放大✓", c1)] if ok]
    return False, " | ".join(st_list) if st_list else "尚未觸發"

market_dict = get_tw_market_snapshot()
tab1, tab2 = st.tabs(["🌅 1. 全市場嚴格海選 (不限價位/檔數)", "⚡ 2. 自選股即時監控與多週期看盤"])

with tab1:
    st.subheader("全市場長線多頭嚴格篩選 (不限股價、不限檔數)")
