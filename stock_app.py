import streamlit as st
import yfinance as yf
import pandas as pd
import requests
import re
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# 設定網頁標題與版面
st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤系統")

# 初始化自選股清單狀態 (預設先放幾檔 150 元以下代表股供測試)
if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303.TW, 2881.TW, 2603.TW, 3231.TW, 2356.TW"

# --- 函數 1：免費取得全台灣上市櫃股票清單 (含代號、公司名稱、產業類別) ---
@st.cache_data(ttl=86400)
def get_all_tw_stocks():
    stock_dict = {}
    headers = {"User-Agent": "Mozilla/5.0"}
    
    # 1. 優先從證交所 ISIN 公開網頁解析 (同時取得上市與上櫃完整產業名稱)
    urls = [
        ("https://twse.com.tw", ".TW"),   # 上市
        ("https://twse.com.tw", ".TWO")   # 上櫃
    ]
    for url, suffix in urls:
        try:
            res = requests.get(url, headers=headers, timeout=15)
            res.encoding = "ms950"
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", res.text, re.S)
            for row in rows:
                cols = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
                if len(cols) >= 6:
                    # 過濾出普通股 (CFICode == ESVUFR)
                    cfi = re.sub(r"<.*?>", "", cols[5]).strip()
                    if cfi == "ESVUFR":
                        code_name = re.sub(r"<.*?>", "", cols[0]).strip()
                        parts = re.split(r"[\s\u3000]+", code_name, maxsplit=1)
                        if len(parts) == 2 and len(parts[0]) == 4 and parts[0].isdigit():
                            ticker = parts[0] + suffix
                            name = parts[1].strip()
                            industry = re.sub(r"<.*?>", "", cols[4]).strip() or "其他"
                            stock_dict[ticker] = {"name": name, "industry": industry}
        except Exception:
            pass

    # 2. 備援機制：若雲端連線 ISIN 逾時，改抓證交所/櫃買中心 OpenAPI JSON
    if len(stock_dict) < 500:
        ind_map = {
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
        api_sources = [
            ("https://twse.com.tw", ".TW"),
            ("https://tpex.org.tw", ".TWO")
        ]
        for api_url, suffix in api_sources:
            try:
                data = requests.get(api_url, headers=headers, timeout=15).json()
                for item in data:
                    code = str(item.get("公司代號", "")).strip()
                    if len(code) == 4 and code.isdigit():
                        ticker = code + suffix
                        name = str(item.get("公司簡稱", "")).strip()
                        ind_code = str(item.get("產業別", "")).strip().zfill(2)
                        industry = ind_map.get(ind_code, "其他")
                        stock_dict[ticker] = {"name": name, "industry": industry}
            except Exception:
                pass

    return stock_dict

# --- 函數 2：計算長線海選條件 (月、週、日線) ---
def check_long_term_conditions(daily_df):
    if daily_df is None or len(daily_df) < 1250: # 需約 5 年以上日線才能算出月 60MA
        return False, 0, 0

    daily_df = daily_df.dropna(subset=["Close", "Volume"])
    if len(daily_df) < 1250:
        return False, 0, 0

    latest_close = float(daily_df["Close"].iloc[-1])
    latest_vol = float(daily_df["Volume"].iloc[-1])

    # 價格濾網：150 元以下 (且排除成交量過低的殭屍股 < 500張)
    if latest_close >= 150 or latest_close <= 0 or latest_vol < 500000:
        return False, latest_close, latest_vol

    def calc_indicators(series):
        ma5 = series.rolling(5).mean()
        ma20 = series.rolling(20).mean()
        ma60 = series.rolling(60).mean()
        ema12 = series.ewm(span=12, adjust=False).mean()
        ema26 = series.ewm(span=26, adjust=False).mean()
        dif = ema12 - ema26
        macd = dif.ewm(span=9, adjust=False).mean()
        hist = dif - macd
        return ma5, ma20, ma60, hist

    # 1. 日線指標與條件檢查
    d_ma5, d_ma20, d_ma60, d_hist = calc_indicators(daily_df["Close"])
    if not (d_ma5.iloc[-1] > d_ma20.iloc[-1] > d_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (d_hist.iloc[-1] > 0 and d_hist.iloc[-1] > d_hist.iloc[-2]):
        return False, latest_close, latest_vol

    # 2. 週線合成與條件檢查
    weekly_close = daily_df["Close"].groupby(daily_df.index.to_period("W")).last()
    if len(weekly_close) < 65:
        return False, latest_close, latest_vol
    w_ma5, w_ma20, w_ma60, w_hist = calc_indicators(weekly_close)
    if not (w_ma5.iloc[-1] > w_ma20.iloc[-1] > w_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (w_hist.iloc[-1] > 0 and w_hist.iloc[-1] > w_hist.iloc[-2]):
        return False, latest_close, latest_vol

    # 3. 月線合成與條件檢查 (月 MACD 連續兩根在 0 軸之上且為紅柱，且 5>20>60MA)
    monthly_close = daily_df["Close"].groupby(daily_df.index.to_period("M")).last()
    if len(monthly_close) < 62:
        return False, latest_close, latest_vol
    m_ma5, m_ma20, m_ma60, m_hist = calc_indicators(monthly_close)
    if not (m_ma5.iloc[-1] > m_ma20.iloc[-1] > m_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (m_hist.iloc[-1] > 0 and m_hist.iloc[-2] > 0):
        return False, latest_close, latest_vol

    return True, latest_close, latest_vol

# --- 函數 3：下載單一週期資料並計算圖表與短線指標 ---
def get_stock_data(ticker, interval, period):
    df = yf.download(ticker, interval=interval, period=period, progress=False)
    if df.empty or len(df) < 60:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
        
    close = df["Close"]
    df["MA5"] = close.rolling(window=5).mean()
    df["MA10"] = close.rolling(window=10).mean()
    df["MA20"] = close.rolling(window=20).mean()
    df["MA60"] = close.rolling(window=60).mean()
    
    std20 = close.rolling(window=20).std()
    df["BB_MID"] = df["MA20"]
    df["BB_UPPER"] = df["BB_MID"] + (2 * std20)
    df["BB_LOWER"] = df["BB_MID"] - (2 * std20)
    
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["MACD_LINE"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9, adjust=False).mean()
    df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
    return df

# --- 函數 4：檢查盤中短線共振條件 ---
def check_intraday_signals(ticker):
    df_60m = get_stock_data(ticker, "60m", "3mo")
    df_15m = get_stock_data(ticker, "15m", "1mo")
    df_5m = get_stock_data(ticker, "5m", "1mo")
    df_1m = get_stock_data(ticker, "1m", "5d")
    
    if any(d is None for d in [df_60m, df_15m, df_5m, df_1m]):
        return False, "資料不足"
        
    c60_macd = (df_60m["MACD_HIST"].iloc[-1] > 0) and (df_60m["MACD_HIST"].iloc[-1] > df_60m["MACD_HIST"].iloc[-2])
    c60_ma = (df_60m["MA5"].iloc[-1] > df_60m["MA20"].iloc[-1] > df_60m["MA60"].iloc[-1])
    c15_flip = (df_15m["MACD_HIST"].iloc[-2] <= 0) and (df_15m["MACD_HIST"].iloc[-1] > 0)
    c5_flip = (df_5m["MACD_HIST"].iloc[-2] <= 0) and (df_5m["MACD_HIST"].iloc[-1] > 0)
    c1_grow = df_1m["MACD_HIST"].iloc[-1] > df_1m["MACD_HIST"].iloc[-2]
    
    if c60_macd and c60_ma and c15_flip and c5_flip and c1_grow:
        return True, "🔥 全部短線條件觸發！"
    else:
        status = []
        if c60_macd and c60_ma: status.append("60分多頭✓")
        if c15_flip: status.append("15分翻紅✓")
        if c5_flip: status.append("5分翻紅✓")
        if c1_grow: status.append("1分放大✓")
        return False, " | ".join(status) if status else "尚未觸發"

# ================= 主畫面：雙分頁設計 =================
tab1, tab2 = st.tabs(["🌅 1. 盤後全市場海選 (挑15檔)", "⚡ 2. 盤中即時監控與看盤"])

# ---------------- 分頁 1：盤後海選 ----------------
with tab1:
    st.subheader("盤後全市場長線多頭篩選 (150元以下，依成交量取前15檔)")
    st.caption("篩選條件：① 股價 < 150元 ② 月MACD連續兩根在0軸上紅柱 ③ 週/日MACD在0軸上且柱狀體上升 ④ 月/週/日 5>20>60MA 多頭排列")
    
    if st.button("🚀 開始執行盤後全市場海選 (約需 1~2 分鐘)", type="primary"):
        with st.spinner("正在載入全台灣上市櫃公司名單與產業類別..."):
            stock_info = get_all_tw_stocks()
            
        if not stock_info:
            st.error("無法取得台股名單，請稍後再試。")
        else:
            all_tickers = list(stock_info.keys())
            st.info(f"成功載入 {len(all_tickers)} 檔上市櫃普通股，開始批次下載歷史K線進行過濾...")
            
            passed_stocks = []
            batch_size = 200
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            for i in range(0, len(all_tickers), batch_size):
                batch = all_tickers[i : i + batch_size]
                status_text.text(f"正在掃描第 {i+1} ~ {min(i+batch_size, len(all_tickers))} 檔股票...")
                
                data = yf.download(batch, period="6y", interval="1d", group_by="ticker", progress=False, threads=True)
                
                for ticker in batch:
                    try:
                        df_t = data[ticker] if len(batch) > 1 else data
                        is_ok, close_p, vol = check_long_term_conditions(df_t)
                        if is_ok:
                            passed_stocks.append({
                                "股票代號": ticker,
                                "公司名稱": stock_info[ticker]["name"],
                                "產業類別": stock_info[ticker]["industry"],
                                "收盤價": round(close_p, 2),
                                "成交量(張)": int(vol // 1000)
                            })
                    except Exception:
                        continue
                
