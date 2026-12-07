import streamlit as st
import yfinance as yf
import pandas as pd
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303.TW, 2881.TW, 2603.TW, 3231.TW, 2356.TW"

@st.cache_data(ttl=86400)
def get_all_tw_stocks():
    stock_dict = {}
    # 改用 FinMind 免費公開資料集 (對海外雲端主機極度友善，免金鑰直接取得完整台股代號、中文名稱與產業別)
    try:
        url = "https://finmindtrade.com"
        res = requests.get(url, timeout=20).json()
        if res.get("msg") == "success":
            for item in res.get("data", []):
                code = str(item.get("stock_id", "")).strip()
                market = str(item.get("type", "")).strip()
                # 只保留 4 碼純數字的上市(twse)與上櫃(tpex)普通股，排除 ETF 與權證
                if len(code) == 4 and code.isdigit() and not code.startswith("00"):
                    if market == "twse":
                        ticker = code + ".TW"
                    elif market == "tpex":
                        ticker = code + ".TWO"
                    else:
                        continue
                    name = str(item.get("stock_name", "")).strip()
                    ind = str(item.get("industry_category", "其他")).strip()
                    stock_dict[ticker] = {"name": name, "industry": ind}
    except Exception:
        pass
    return stock_dict

def check_long_term_conditions(daily_df):
    if daily_df is None or len(daily_df) < 1250:
        return False, 0, 0
    daily_df = daily_df.dropna(subset=["Close", "Volume"])
    if len(daily_df) < 1250:
        return False, 0, 0
    latest_close = float(daily_df["Close"].iloc[-1])
    latest_vol = float(daily_df["Volume"].iloc[-1])
    if latest_close >= 150 or latest_close <= 0 or latest_vol < 500000:
        return False, latest_close, latest_vol

    def calc_ind(series):
        ma5 = series.rolling(5).mean()
        ma20 = series.rolling(20).mean()
        ma60 = series.rolling(60).mean()
        ema12 = series.ewm(span=12, adjust=False).mean()
        ema26 = series.ewm(span=26, adjust=False).mean()
        dif = ema12 - ema26
        macd = dif.ewm(span=9, adjust=False).mean()
        hist = dif - macd
        return ma5, ma20, ma60, dif, macd, hist

    d_ma5, d_ma20, d_ma60, d_dif, d_macd, d_hist = calc_ind(daily_df["Close"])
    if not (d_ma5.iloc[-1] > d_ma20.iloc[-1] > d_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (d_hist.iloc[-1] > 0 and d_hist.iloc[-1] > d_hist.iloc[-2]):
        return False, latest_close, latest_vol

    weekly_close = daily_df["Close"].groupby(daily_df.index.to_period("W")).last()
    if len(weekly_close) < 65:
        return False, latest_close, latest_vol
    w_ma5, w_ma20, w_ma60, w_dif, w_macd, w_hist = calc_ind(weekly_close)
    if not (w_ma5.iloc[-1] > w_ma20.iloc[-1] > w_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (w_dif.iloc[-1] > 0 and w_macd.iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (w_hist.iloc[-1] > 0 and w_hist.iloc[-1] > w_hist.iloc[-2]):
        return False, latest_close, latest_vol

    monthly_close = daily_df["Close"].groupby(daily_df.index.to_period("M")).last()
    if len(monthly_close) < 62:
        return False, latest_close, latest_vol
    m_ma5, m_ma20, m_ma60, m_dif, m_macd, m_hist = calc_ind(monthly_close)
    if not (m_ma5.iloc[-1] > m_ma20.iloc[-1] > m_ma60.iloc[-1]):
        return False, latest_close, latest_vol
    if not (m_dif.iloc[-1] > 0 and m_macd.iloc[-1] > 0):
        return False, latest_close, latest_vol
    if not (m_hist.iloc[-1] > 0 and m_hist.iloc[-2] > 0):
        return False, latest_close, latest_vol

    return True, latest_close, latest_vol

def get_stock_data(ticker, interval, period):
    df = yf.download(ticker, interval=interval, period=period, progress=False)
    if df.empty or len(df) < 60:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    close = df["Close"]
    df["MA5"] = close.rolling(5).mean()
    df["MA10"] = close.rolling(10).mean()
    df["MA20"] = close.rolling(20).mean()
    df["MA60"] = close.rolling(60).mean()
    std20 = close.rolling(20).std()
    df["BB_MID"] = df["MA20"]
    df["BB_UPPER"] = df["BB_MID"] + (2 * std20)
    df["BB_LOWER"] = df["BB_MID"] - (2 * std20)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["MACD_LINE"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9, adjust=False).mean()
    df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
    return df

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
        return True, "🔥 100% 全部條件共振觸發！"
    status = []
    if c60_macd and c60_ma: status.append("60分多頭✓")
    if c15_flip: status.append("15分翻紅✓")
    if c5_flip: status.append("5分翻紅✓")
    if c1_grow: status.append("1分放大✓")
    return False, " | ".join(status) if status else "尚未觸發"

tab1, tab2 = st.tabs(["🌅 1. 盤後全市場海選 (挑15檔)", "⚡ 2. 盤中即時監控與看盤"])

with tab1:
    st.subheader("盤後全市場長線多頭嚴格篩選 (150元以下，依成交量取前15檔)")
    st.caption("必須同時符合：① 股價 < 150元 ② 月/週MACD快慢線皆 > 0 ③ 月MACD連2根 > 0 ④ 週/日MACD柱狀體 > 0 且上升 ⑤ 月/週/日 5>20>60MA 多頭排列")
    if st.button("🚀 開始執行盤後全市場海選 (約需 1~2 分鐘)", type="primary"):
        with st.spinner("正在載入全台灣上市櫃公司名單與產業類別..."):
            stock_info = get_all_tw_stocks()
        if not stock_info:
            st.error("無法取得台股名單，請稍後再試。")
        else:
            all_tickers = list(stock_info.keys())
            st.info(f"成功載入 {len(all_tickers)} 檔上市櫃普通股，開始批次下載歷史K線進行嚴格過濾...")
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
                progress_bar.progress(min((i + batch_size) / len(all_tickers), 1.0))
            status_text.text("✅ 全市場掃描完成！")
            if passed_stocks:
                df_res = pd.DataFrame(passed_stocks).sort_values(by="成交量(張)", ascending=False).head(15)
                st.success(f"共篩選出 {len(passed_stocks)} 檔 100% 符合所有嚴格條件的標的，以下為成交量最強的前 {len(df_res)} 檔：")
                st.dataframe(df_res, use_container_width=True, hide_index=True)
                st.session_state["watch_list_str"] = ", ".join(df_res["股票代號"].tolist())
                st.session_state["last_screen_df"] = df_res
            else:
                st.warning("今日盤後沒有 100% 同時符合上述所有嚴格條件的 150 元以下股票。")
    if "last_screen_df" in st.session_state:
        st.write("### 📋 最新盤後海選清單（全部條件 100% 符合）")
        st.dataframe(st.session_state["last_screen_df"], use_container_width=True, hide_index=True)

with tab2:
    st.subheader("🔍 盤中即時短線共振掃描 (最多監控15檔)")
    stock_input = st.text_area(
        "目前監控名單 (執行完分頁1海選會自動帶入，也可手動修改)：",
        value=st.session_state["watch_list_str"],
        height=80
    )
    st.session_state["watch_list_str"] = stock_input
    watch_list = [s.strip() for s in stock_input.split(",") if s.strip()][:15]
    if st.button("⚡ 立即掃描這 15 檔短線訊號", type="primary"):
        results = []
        progress_bar = st.progress(0)
        stock_info = get_all_tw_stocks()
        for idx, ticker in enumerate(watch_list):
            is_match, msg = check_intraday_signals(ticker)
            info = stock_info.get(ticker, {"name": "-", "industry": "-"})
            results.append({
                "股票代號": ticker,
                "公司名稱": info["name"],
                "產業類別": info["industry"],
                "是否完全符合": "✅ 符合" if is_match else "❌ 等待中",
                "短線達成狀態": msg
            })
            progress_bar.progress((idx + 1) / len(watch_list))
        st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("📊 個股多週期技術分析圖表")
    col1, col2 = st.columns(2)
    with col1:
        selected_stock = st.selectbox("選擇要看圖的股票", watch_list if watch_list else ["2303.TW"])
    with col2:
        timeframe_map = {
            "1分鐘": ("1m", "5d"),
            "5分鐘": ("5m", "1mo"),
            "15分鐘": ("15m", "1mo"),
