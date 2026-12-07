import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303, 2881, 2603, 3231, 2356"

# --- 1. 取得全台灣上市櫃中文名稱與產業類別 (使用 FinMind 雲端無封鎖 API) ---
@st.cache_data(ttl=86400)
def get_tw_stock_info():
    info_dict = {}
    try:
        r = requests.get("https://finmindtrade.com", timeout=15).json()
        if r.get("msg") == "success":
            for item in r.get("data", []):
                code = str(item.get("stock_id", "")).strip()
                m_type = str(item.get("type", "")).strip()
                if len(code) == 4 and code.isdigit() and not code.startswith("00") and m_type in ["twse", "tpex"]:
                    info_dict[code] = {
                        "name": str(item.get("stock_name", code)).strip(),
                        "industry": str(item.get("industry_category", "其他產業")).strip(),
                        "market": "上市" if m_type == "twse" else "上櫃"
                    }
    except Exception:
        pass
    # 內建常用股保底對照，確保任何情況都有中文名稱
    fallback = {
        "2303": {"name": "聯電", "industry": "半導體業", "market": "上市"},
        "2881": {"name": "富邦金", "industry": "金融保險業", "market": "上市"},
        "2603": {"name": "長榮", "industry": "航運業", "market": "上市"},
        "3231": {"name": "緯創", "industry": "電腦及週邊設備業", "market": "上市"},
        "2356": {"name": "英業達", "industry": "電腦及週邊設備業", "market": "上市"},
        "2330": {"name": "台積電", "industry": "半導體業", "market": "上市"},
        "2317": {"name": "鴻海", "industry": "其他電子業", "market": "上市"}
    }
    for k, v in fallback.items():
        if k not in info_dict:
            info_dict[k] = v
    return info_dict

# --- 2. 取得單一股票歷史日線並合成日/週/月與計算所有技術指標 ---
@st.cache_data(ttl=600)
def fetch_kline_data(stock_code, tf_label):
    clean_code = stock_code.split(".")[0].strip()
    start_date = (datetime.now() - timedelta(days=2300)).strftime("%Y-%m-%d") # 抓約 6.3 年日線供計算月60MA
    try:
        url = f"https://finmindtrade.com{clean_code}&start_date={start_date}"
        r = requests.get(url, timeout=15).json()
        if r.get("msg") != "success" or not r.get("data"):
            return None
        raw = pd.DataFrame(r["data"])
        raw["date"] = pd.to_datetime(raw["date"])
        raw = raw.set_index("date").sort_index()
        df = pd.DataFrame({
            "Open": raw["open"].astype(float),
            "High": raw["max"].astype(float),
            "Low": raw["min"].astype(float),
            "Close": raw["close"].astype(float),
            "Volume": raw["Trading_Volume"].astype(float)
        }).dropna()

        if tf_label == "週線":
            df = df.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
        elif tf_label == "月線":
            df = df.resample("ME").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()

        if len(df) < 20:
            return None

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
        return None

# --- 3. 檢查嚴格長線條件 (月/週/日全數符合) ---
def check_strict_long_term(stock_code):
    df_d = fetch_kline_data(stock_code, "日線")
    if df_d is None or len(df_d) < 1200:
        return False, 0, 0
    latest_close = float(df_d["Close"].iloc[-1])
    latest_vol = float(df_d["Volume"].iloc[-1])
    if latest_close >= 150 or latest_close <= 0 or latest_vol < 500000:
        return False, latest_close, latest_vol

    # 日線檢查：5>20>60MA 且 MACD柱狀體 > 0 且上升
    if not (df_d["MA5"].iloc[-1] > df_d["MA20"].iloc[-1] > df_d["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_d["MACD_HIST"].iloc[-1] > 0 and df_d["MACD_HIST"].iloc[-1] > df_d["MACD_HIST"].iloc[-2]):
        return False, latest_close, latest_vol

    # 週線檢查：5>20>60MA 且 快慢線 > 0 且 柱狀體 > 0 且上升
    df_w = fetch_kline_data(stock_code, "週線")
    if df_w is None or len(df_w) < 65:
        return False, latest_close, latest_vol
    if not (df_w["MA5"].iloc[-1] > df_w["MA20"].iloc[-1] > df_w["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_w["MACD_LINE"].iloc[-1] > 0 and df_w["MACD_SIGNAL"].iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (df_w["MACD_HIST"].iloc[-1] > 0 and df_w["MACD_HIST"].iloc[-1] > df_w["MACD_HIST"].iloc[-2]):
        return False, latest_close, latest_vol

    # 月線檢查：5>20>60MA 且 快慢線 > 0 且 柱狀體連2根 > 0
    df_m = fetch_kline_data(stock_code, "月線")
    if df_m is None or len(df_m) < 62:
        return False, latest_close, latest_vol
    if not (df_m["MA5"].iloc[-1] > df_m["MA20"].iloc[-1] > df_m["MA60"].iloc[-1]):
        return False, latest_close, latest_vol
    if not (df_m["MACD_LINE"].iloc[-1] > 0 and df_m["MACD_SIGNAL"].iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (df_m["MACD_HIST"].iloc[-1] > 0 and df_m["MACD_HIST"].iloc[-2] > 0):
        return False, latest_close, latest_vol

    return True, latest_close, latest_vol

# --- 4. 取得證交所/櫃買即時報價狀態 (盤中與盤後皆可查最新價量) ---
def get_realtime_quote(stock_code, market):
    clean_code = stock_code.split(".")[0].strip()
    prefix = "tse" if market == "上市" else "otc"
    try:
        url = f"https://twse.com.tw{prefix}_{clean_code}.tw&json=1&delay=0"
        r = requests.get(url, timeout=5, verify=False).json()
        msg = r.get("msgArray", [])
        if msg:
            item = msg[0]
            price = item.get("z") if item.get("z") != "-" else item.get("y", "-")
            vol = item.get("v", "0")
            return price, vol
    except Exception:
        pass
    return "-", "-"

stock_info = get_tw_stock_info()
tab1, tab2 = st.tabs(["🌅 1. 盤後全市場海選 (挑15檔)", "⚡ 2. 自選股監控與多週期看盤"])

with tab1:
    st.subheader("盤後全市場長線多頭嚴格篩選 (150元以下，取成交量前15檔)")
    st.caption("條件：① 股價 < 150元 ② 月/週MACD快慢線皆 > 0 ③ 月MACD連2根 > 0 ④ 週/日MACD柱狀體 > 0 且上升 ⑤ 月/週/日 5>20>60MA 多頭排列")
    
    # 因為雲端免費 API 逐檔查詢需要時間，先過濾出主流活躍股池進行快速掃描
    scan_limit = st.slider("設定掃描前幾大活躍股池 (免費模式建議 150~300 檔，約需 1 分鐘)", 50, 400, 150, step=50)
    if st.button("🚀 開始執行海選篩選", type="primary"):
        all_codes = list(stock_info.keys())[:scan_limit]
        passed, pbar, stxt = [], st.progress(0), st.empty()
        for idx, code in enumerate(all_codes):
            stxt.text(f"正在精算 {code} {stock_info[code]['name']} ({idx+1}/{len(all_codes)})...")
            ok, cp, vol = check_strict_long_term(code)
            if ok:
                passed.append({
                    "股票代號": code,
                    "公司名稱": stock_info[code]["name"],
                    "產業類別": stock_info[code]["industry"],
                    "收盤價": round(cp, 2),
                    "成交量(張)": int(vol // 1000)
                })
            pbar.progress((idx + 1) / len(all_codes))
        stxt.text("✅ 掃描完成！")
        if passed:
            df_top = pd.DataFrame(passed).sort_values(by="成交量(張)", ascending=False).head(15)
            st.success(f"共篩出 {len(passed)} 檔 100% 符合所有嚴格條件的標的（已自動帶入分頁 2 監控名單）：")
            st.dataframe(df_top, use_container_width=True, hide_index=True)
            st.session_state["watch_list_str"] = ", ".join(df_top["股票代號"].tolist())
            st.session_state["last_screen_df"] = df_top
        else:
            st.warning("目前掃描範圍內沒有 100% 同時符合所有嚴格條件的 150 元以下股票（可調高上方掃描檔數再試）。")

    if "last_screen_df" in st.session_state:
        st.write("### 📋 最新海選清單")
        st.dataframe(st.session_state["last_screen_df"], use_container_width=True, hide_index=True)

with tab2:
    st.subheader("🔍 自選股即時報價與長線狀態總覽 (最多15檔)")
    stock_input = st.text_area("監控股票代號 (直接輸入4碼數字即可，例如 2303, 2881)：", value=st.session_state["watch_list_str"], height=75)
    st.session_state["watch_list_str"] = stock_input
    watch_list = [s.split(".")[0].strip() for s in stock_input.split(",") if s.strip()][:15]

    if st.button("⚡ 立即更新這 15 檔報價與技術狀態", type="primary"):
        rows, pbar = [], st.progress(0)
        for idx, code in enumerate(watch_list):
            meta = stock_info.get(code, {"name": code, "industry": "其他產業", "market": "上市"})
            rt_price, rt_vol = get_realtime_quote(code, meta["market"])
            df_d = fetch_kline_data(code, "日線")
            if df_d is not None:
                c_price = rt_price if rt_price != "-" else round(float(df_d["Close"].iloc[-1]), 2)
                c_vol = rt_vol if rt_vol != "-" else int(df_d["Volume"].iloc[-1] // 1000)
                ma_ok = df_d["MA5"].iloc[-1] > df_d["MA20"].iloc[-1] > df_d["MA60"].iloc[-1]
                macd_ok = df_d["MACD_HIST"].iloc[-1] > 0 and df_d["MACD_HIST"].iloc[-1] > df_d["MACD_HIST"].iloc[-2]
                status = "🔥 日線多頭+MACD上升" if (ma_ok and macd_ok) else ("📈 日線均線多頭" if ma_ok else "⏳ 整理中")
            else:
                c_price, c_vol, status = rt_price, rt_vol, "讀取中"
            rows.append({
                "代號": code, "公司名稱": meta["name"], "產業類別": meta["industry"],
                "最新成交價": c_price, "成交張數": c_vol, "日線技術狀態": status
            })
            pbar.progress((idx + 1) / len(watch_list))
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
