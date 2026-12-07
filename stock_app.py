import streamlit as st
import yfinance as yf
import pandas as pd
import requests
import urllib3
import plotly.graph_objects as go
from plotly.subplots import make_subplots

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303.TW, 2881.TW, 2603.TW, 3231.TW, 2356.TW"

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

SECTOR_MAP = {
    "Technology": "科技/半導體電子業", "Financial Services": "金融保險業",
    "Industrials": "電機機械/航運工業", "Basic Materials": "鋼鐵/塑化/原物料",
    "Consumer Cyclical": "汽車/紡織/百貨消費", "Healthcare": "生技醫療業",
    "Communication Services": "通信網路/文創業", "Consumer Defensive": "食品/民生消費",
    "Real Estate": "建材營造業", "Energy": "油電燃氣業", "Utilities": "公用事業"
}

@st.cache_data(ttl=86400)
def get_tw_chinese_dict():
    zh_dict = {}
    headers = {"User-Agent": "Mozilla/5.0"}
    sources = [
        ("https://twse.com.tw", ".TW"),
        ("https://tpex.org.tw", ".TWO")
    ]
    for url, suffix in sources:
        try:
            res = requests.get(url, headers=headers, timeout=15, verify=False).json()
            for item in res:
                code = str(item.get("公司代號", "")).strip()
                if len(code) == 4 and code.isdigit():
                    name = str(item.get("公司簡稱", "")).strip()
                    ind_code = str(item.get("產業別", "")).strip().zfill(2)
                    zh_dict[code + suffix] = (name, IND_MAP.get(ind_code, "其他產業"))
        except Exception:
            pass
    return zh_dict

def get_stock_meta(ticker, zh_dict):
    if ticker in zh_dict: return zh_dict[ticker]
    try:
        info = yf.Ticker(ticker).info
        name = info.get("shortName") or info.get("longName") or ticker
        sec = SECTOR_MAP.get(info.get("sector", ""), info.get("industry", "其他產業"))
        return name, sec
    except Exception:
        return ticker, "其他產業"

def generate_tw_candidates(zh_dict):
    if len(zh_dict) > 500: return list(zh_dict.keys())
    prefixes = list(range(11, 18)) + list(range(20, 38)) + [41, 45, 47, 49, 52, 53, 54, 55, 61, 62, 64, 65, 66, 67, 80, 81, 82, 84, 89, 99]
    otc = {30, 31, 32, 33, 34, 35, 36, 37, 41, 45, 47, 49, 52, 53, 54, 55, 61, 62, 64, 65, 66, 67, 80, 81, 82, 84, 89}
    cands = []
    for p in prefixes:
        for tail in range(0, 100):
            code = f"{p}{tail:02d}"
            cands.append(code + ".TW")
            if p in otc: cands.append(code + ".TWO")
    return cands

def check_long_term_conditions(daily_df):
    if daily_df is None or len(daily_df) < 1250: return False, 0, 0
    daily_df = daily_df.dropna(subset=["Close", "Volume"])
    if len(daily_df) < 1250: return False, 0, 0
    latest_close = float(daily_df["Close"].iloc[-1])
    latest_vol = float(daily_df["Volume"].iloc[-1])
    if latest_close >= 150 or latest_close <= 0 or latest_vol < 500000: return False, latest_close, latest_vol

    def calc_ind(s):
        ma5, ma20, ma60 = s.rolling(5).mean(), s.rolling(20).mean(), s.rolling(60).mean()
        dif = s.ewm(span=12, adjust=False).mean() - s.ewm(span=26, adjust=False).mean()
        macd = dif.ewm(span=9, adjust=False).mean()
        return ma5, ma20, ma60, dif, macd, dif - macd

    d_ma5, d_ma20, d_ma60, d_dif, d_macd, d_hist = calc_ind(daily_df["Close"])
    if not (d_ma5.iloc[-1] > d_ma20.iloc[-1] > d_ma60.iloc[-1] and d_hist.iloc[-1] > 0 and d_hist.iloc[-1] > d_hist.iloc[-2]):
        return False, latest_close, latest_vol

    w_close = daily_df["Close"].groupby(daily_df.index.to_period("W")).last()
    if len(w_close) < 65: return False, latest_close, latest_vol
    w_ma5, w_ma20, w_ma60, w_dif, w_macd, w_hist = calc_ind(w_close)
    if not (w_ma5.iloc[-1] > w_ma20.iloc[-1] > w_ma60.iloc[-1] and w_dif.iloc[-1] > 0 and w_macd.iloc[-1] > 0 and w_hist.iloc[-1] > 0 and w_hist.iloc[-1] > w_hist.iloc[-2]):
        return False, latest_close, latest_vol

    m_close = daily_df["Close"].groupby(daily_df.index.to_period("M")).last()
    if len(m_close) < 62: return False, latest_close, latest_vol
    m_ma5, m_ma20, m_ma60, m_dif, m_macd, m_hist = calc_ind(m_close)
    if not (m_ma5.iloc[-1] > m_ma20.iloc[-1] > m_ma60.iloc[-1] and m_dif.iloc[-1] > 0 and m_macd.iloc[-1] > 0 and m_hist.iloc[-1] > 0 and m_hist.iloc[-2] > 0):
        return False, latest_close, latest_vol

    return True, latest_close, latest_vol

def get_stock_data(ticker, interval, period):
    try:
        df = yf.Ticker(ticker).history(period=period, interval=interval)
        if df is None or df.empty or len(df) < 60: return None
        df = df.dropna(subset=["Open", "High", "Low", "Close"])
        if len(df) < 60: return None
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

def check_intraday_signals(ticker):
    d60 = get_stock_data(ticker, "60m", "3mo")
    d15 = get_stock_data(ticker, "15m", "1mo")
    d5 = get_stock_data(ticker, "5m", "1mo")
    d1 = get_stock_data(ticker, "1m", "5d")
    if any(d is None for d in [d60, d15, d5, d1]): return False, "資料不足"
    c60 = (d60["MACD_HIST"].iloc[-1] > 0) and (d60["MACD_HIST"].iloc[-1] > d60["MACD_HIST"].iloc[-2]) and (d60["MA5"].iloc[-1] > d60["MA20"].iloc[-1] > d60["MA60"].iloc[-1])
    c15 = (d15["MACD_HIST"].iloc[-2] <= 0) and (d15["MACD_HIST"].iloc[-1] > 0)
    c5 = (d5["MACD_HIST"].iloc[-2] <= 0) and (d5["MACD_HIST"].iloc[-1] > 0)
    c1 = d1["MACD_HIST"].iloc[-1] > d1["MACD_HIST"].iloc[-2]
    if c60 and c15 and c5 and c1: return True, "🔥 100% 全部條件共振觸發！"
    st_list = [x for x, ok in [("60分多頭✓", c60), ("15分翻紅✓", c15), ("5分翻紅✓", c5), ("1分放大✓", c1)] if ok]
    return False, " | ".join(st_list) if st_list else "尚未觸發"

zh_dict = get_tw_chinese_dict()
tab1, tab2 = st.tabs(["🌅 1. 盤後全市場海選 (挑15檔)", "⚡ 2. 盤中即時監控與看盤"])

with tab1:
    st.subheader("盤後全市場長線多頭嚴格篩選 (150元以下，依成交量取前15檔)")
    st.caption("必須同時符合：① 股價 < 150元 ② 月/週MACD快慢線皆 > 0 ③ 月MACD連2根 > 0 ④ 週/日MACD柱狀體 > 0 且上升 ⑤ 月/週/日 5>20>60MA 多頭排列")
    if st.button("🚀 開始執行盤後全市場海選 (約需 1~2 分鐘)", type="primary"):
        all_tickers = generate_tw_candidates(zh_dict)
        st.info(f"啟動掃描引擎（共掃描 {len(all_tickers)} 檔標的），請稍候...")
        passed, batch_size, pbar, stxt = [], 300, st.progress(0), st.empty()
        for i in range(0, len(all_tickers), batch_size):
            batch = all_tickers[i : i + batch_size]
            stxt.text(f"正在批次過濾第 {i+1} ~ {min(i+batch_size, len(all_tickers))} 檔...")
            data = yf.download(batch, period="6y", interval="1d", group_by="ticker", progress=False, threads=True)
            for t in batch:
                try:
                    df_t = data[t] if len(batch) > 1 else data
                    ok, cp, vol = check_long_term_conditions(df_t)
                    if ok:
                        name, ind = get_stock_meta(t, zh_dict)
                        passed.append({"股票代號": t, "公司名稱": name, "產業類別": ind, "收盤價": round(cp, 2), "成交量(張)": int(vol // 1000)})
                except Exception:
                    continue
            pbar.progress(min((i + batch_size) / len(all_tickers), 1.0))
        stxt.text("✅ 全市場掃描完成！")
        if passed:
            df_top = pd.DataFrame(passed).sort_values(by="成交量(張)", ascending=False).head(15)
            st.success(f"共篩出 {len(passed)} 檔 100% 符合所有嚴格條件的標的，以下為成交量最強的前 {len(df_top)} 檔：")
            st.dataframe(df_top, use_container_width=True, hide_index=True)
            st.session_state["watch_list_str"] = ", ".join(df_top["股票代號"].tolist())
            st.session_state["last_screen_df"] = df_top
        else:
            st.warning("今日盤後沒有 100% 同時符合上述所有嚴格條件的 150 元以下股票。")
    if "last_screen_df" in st.session_state:
        st.write("### 📋 最新盤後海選清單（全部條件 100% 符合）")
        st.dataframe(st.session_state["last_screen_df"], use_container_width=True, hide_index=True)

with tab2:
    st.subheader("🔍 盤中即時短線共振掃描 (最多15檔)")
    stock_input = st.text_area("目前監控名單：", value=st.session_state["watch_list_str"], height=80)
    st.session_state["watch_list_str"] = stock_input
    watch_list = [s.strip() for s in stock_input.split(",") if s.strip()][:15]
    if st.button("⚡ 立即掃描這 15 檔短線訊號", type="primary"):
        results, pbar = [], st.progress(0)
        for idx, t in enumerate(watch_list):
            is_match, msg = check_intraday_signals(t)
            name, ind = get_stock_meta(t, zh_dict)
            results.append({"股票代號": t, "公司名稱": name, "產業類別": ind, "是否符合": "✅ 符合" if is_match else "❌ 等待中", "狀態": msg})
            pbar.progress((idx + 1) / len(watch_list))
        st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("📊 個股多週期技術分析圖表")
    selected_stock = st.selectbox("選擇股票", watch_list if watch_list else ["2303.TW"], format_func=lambda x: f"{x} {get_stock_meta(x, zh_dict)[0]}")
