python
import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# 設定網頁為寬螢幕模式
st.set_page_config(layout="wide", page_title="台股多週期策略看盤系統")
st.title("📈 台股多週期共振選股與即時看盤系統")

# --- 側邊欄：輸入盤後海選出的 30 檔名單 ---
st.sidebar.header("1. 盤中監控名單設定")
default_stocks = "2330.TW, 2317.TW, 2454.TW, 2382.TW, 3231.TW, 2603.TW"
stock_input = st.sidebar.text_area(
    "請貼上盤後初篩出的股票代號 (上市加 .TW，上櫃加 .TWO)", 
    value=default_stocks, 
    height=120
)
watch_list = [s.strip() for s in stock_input.split(",") if s.strip()]

# 選擇目前要看圖的股票與週期
st.sidebar.header("2. 個股圖表檢視設定")
selected_stock = st.sidebar.selectbox("選擇要檢視圖表的股票", watch_list)
timeframe_map = {
    "1分鐘": ("1m", "5d"),
    "5分鐘": ("5m", "1mo"),
    "15分鐘": ("15m", "1mo"),
    "60分鐘": ("60m", "3mo"),
    "日線": ("1d", "1y"),
    "週線": ("1wk", "3y"),
    "月線": ("1mo", "10y")
}
selected_tf_label = st.sidebar.selectbox("選擇K線週期", list(timeframe_map.keys()), index=4)

# --- 函數：下載資料並使用純 Pandas 計算所有技術指標 ---
def get_stock_data(ticker, interval, period):
    df = yf.download(ticker, interval=interval, period=period, progress=False)
    if df.empty or len(df) < 60:
        return None
    
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
        
    close = df['Close']
    
    # 1. 計算均線 (5, 10, 20, 60 MA)
    df['MA5'] = close.rolling(window=5).mean()
    df['MA10'] = close.rolling(window=10).mean()
    df['MA20'] = close.rolling(window=20).mean()
    df['MA60'] = close.rolling(window=60).mean()
    
    # 2. 計算布林通道 (20MA, 2倍標準差)
    std20 = close.rolling(window=20).std()
    df['BB_MID'] = df['MA20']
    df['BB_UPPER'] = df['BB_MID'] + (2 * std20)
    df['BB_LOWER'] = df['BB_MID'] - (2 * std20)
    
    # 3. 計算 MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df['MACD_LINE'] = ema12 - ema26                                  # 快線 (DIF)
    df['MACD_SIGNAL'] = df['MACD_LINE'].ewm(span=9, adjust=False).mean() # 慢線 (MACD/DEM)
    df['MACD_HIST'] = df['MACD_LINE'] - df['MACD_SIGNAL']            # 柱狀體 (OSC)
    
    return df

# --- 函數：檢查短線觸發條件 ---
def check_intraday_signals(ticker):
    df_60m = get_stock_data(ticker, "60m", "3mo")
    df_15m = get_stock_data(ticker, "15m", "1mo")
    df_5m = get_stock_data(ticker, "5m", "1mo")
    df_1m = get_stock_data(ticker, "1m", "5d")
    
    if any(d is None for d in [df_60m, df_15m, df_5m, df_1m]):
        return False, "資料不足"
        
    # 條件 2 & 5 (60分K部分): 60分MACD柱狀體 > 0 且上升，且 5>20>60MA 多頭排列
    c60_macd = (df_60m['MACD_HIST'].iloc[-1] > 0) and (df_60m['MACD_HIST'].iloc[-1] > df_60m['MACD_HIST'].iloc[-2])
    c60_ma = (df_60m['MA5'].iloc[-1] > df_60m['MA20'].iloc[-1] > df_60m['MA60'].iloc[-1])
    
    # 條件 3: 5分K 與 15分K 的 MACD 柱狀體由黑(負)翻紅(正)
    c15_flip = (df_15m['MACD_HIST'].iloc[-2] <= 0) and (df_15m['MACD_HIST'].iloc[-1] > 0)
    c5_flip = (df_5m['MACD_HIST'].iloc[-2] <= 0) and (df_5m['MACD_HIST'].iloc[-1] > 0)
    
    # 條件 4: 1分K 柱狀體較前一根大
    c1_grow = df_1m['MACD_HIST'].iloc[-1] > df_1m['MACD_HIST'].iloc[-2]
    
    if c60_macd and c60_ma and c15_flip and c5_flip and c1_grow:
        return True, "🔥 全部短線條件觸發！"
    else:
        status = []
        if c60_macd and c60_ma: status.append("60分多頭✓")
        if c15_flip: status.append("15分翻紅✓")
        if c5_flip: status.append("5分翻紅✓")
        if c1_grow: status.append("1分放大✓")
        return False, " | ".join(status) if status else "尚未觸發"

# --- 區塊一：盤中即時掃描結果 ---
st.subheader("🔍 盤中即時短線共振掃描 (針對自選名單)")
if st.button("立即重新掃描名單"):
    results = []
    progress_bar = st.progress(0)
    for idx, ticker in enumerate(watch_list):
        is_match, msg = check_intraday_signals(ticker)
        results.append({"股票代號": ticker, "是否完全符合": "✅ 符合" if is_match else "❌ 等待中", "目前達成狀態": msg})
        progress_bar.progress((idx + 1) / len(watch_list))
    st.dataframe(pd.DataFrame(results), use_container_width=True)

st.divider()

# --- 區塊二：個股專業技術分析圖表 ---
st.subheader(f"📊 {selected_stock} - {selected_tf_label} 技術分析圖表")
interval, period = timeframe_map[selected_tf_label]
chart_df = get_stock_data(selected_stock, interval, period)

if chart_df is not None:
    plot_df = chart_df.tail(100).copy()
    plot_df.index = plot_df.index.astype(str)

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, 
        vertical_spacing=0.03, row_heights=[0.6, 0.2, 0.2]
    )

    # 1. 主圖：K線
    fig.add_trace(go.Candlestick(
        x=plot_df.index, open=plot_df['Open'], high=plot_df['High'],
        low=plot_df['Low'], close=plot_df['Close'], name="K線",
        increasing_line_color='red', decreasing_line_color='green'
    ), row=1, col=1)

    # 均線疊加
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MA5'], name="5MA", line=dict(color='orange', width=1)), row=1, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MA10'], name="10MA", line=dict(color='blue', width=1)), row=1, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MA20'], name="20MA(布林中)", line=dict(color='purple', width=1.5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MA60'], name="60MA", line=dict(color='brown', width=1.5)), row=1, col=1)

    # 布林上下軌
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['BB_UPPER'], name="布林上軌", line=dict(color='gray', dash='dot', width=1)), row=1, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['BB_LOWER'], name="布林下軌", line=dict(color='gray', dash='dot', width=1)), row=1, col=1)

    # 2. 副圖一：成交量
    vol_colors = ['red' if c >= o else 'green' for c, o in zip(plot_df['Close'], plot_df['Open'])]
    fig.add_trace(go.Bar(x=plot_df.index, y=plot_df['Volume'], name="成交量", marker_color=vol_colors), row=2, col=1)

    # 3. 副圖二：MACD 柱狀體與快慢線
    macd_colors = ['red' if val >= 0 else 'green' for val in plot_df['MACD_HIST']]
    fig.add_trace(go.Bar(x=plot_df.index, y=plot_df['MACD_HIST'], name="MACD柱狀體", marker_color=macd_colors), row=3, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MACD_LINE'], name="快線(DIF)", line=dict(color='orange', width=1.2)), row=3, col=1)
    fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df['MACD_SIGNAL'], name="慢線(MACD)", line=dict(color='blue', width=1.2)), row=3, col=1)

    fig.update_layout(height=800, xaxis_rangeslider_visible=False, template="plotly_white")
    st.plotly_chart(fig, use_container_width=True)
else:
    st.warning("無法取得該週期資料，請確認股票代號是否正確或稍後再試。")
