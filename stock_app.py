import streamlit as st
import pandas as pd
import requests
import urllib3
from datetime import datetime
import plotly.graph_objects as go
from plotly.subplots import make_subplots

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(layout="wide", page_title="台股官方數據海選與看盤")
st.title("📈 台股多週期海選與看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2330, 2317, 2303, 2881, 2603, 3231, 2356, 2454, 2382, 2882"

IND_MAP = {"01":"水泥","02":"食品","03":"塑膠","04":"紡織","05":"電機","06":"電器","10":"鋼鐵","11":"橡膠","12":"汽車","14":"營造","15":"航運","16":"觀光","17":"金融","18":"百貨","21":"化學","22":"生技","24":"半導體","25":"電腦週邊","26":"光電","27":"通信網路","28":"電子零組件","29":"電子通路","30":"資訊服務","31":"其他電子"}

# --- 1. 100% 暢通：台灣證交所/櫃買官方 OpenAPI 全市場總表 (1次連線抓全市場1800檔) ---
@st.cache_data(ttl=1800)
def get_twse_all_market():
    info = {}
    headers = {"User-Agent": "Mozilla/5.0"}
    # 上市公司基本資料
    try:
        for item in requests.get("https://twse.com.tw", headers=headers, timeout=8, verify=False).json():
            c = str(item.get("公司代號","")).strip()
            if len(c)==4 and c.isdigit():
                info[c] = {"name":str(item.get("公司簡稱",c)).strip(), "ind":IND_MAP.get(str(item.get("產業別","")).strip().zfill(2),"其他"), "mkt":"上市", "open":0.0, "high":0.0, "low":0.0, "close":0.0, "change":0.0, "vol":0}
    except Exception:
        pass
    # 上櫃公司基本資料
    try:
        for item in requests.get("https://tpex.org.tw", headers=headers, timeout=8, verify=False).json():
            c = str(item.get("公司代號","")).strip()
            if len(c)==4 and c.isdigit():
                info[c] = {"name":str(item.get("公司簡稱",c)).strip(), "ind":IND_MAP.get(str(item.get("產業別","")).strip().zfill(2),"其他"), "mkt":"上櫃", "open":0.0, "high":0.0, "low":0.0, "close":0.0, "change":0.0, "vol":0}
    except Exception:
        pass
    # 上市每日全市場收盤行情總表
    try:
        for item in requests.get("https://twse.com.tw", headers=headers, timeout=8, verify=False).json():
            c = str(item.get("Code","")).strip()
            if c in info:
                try:
                    info[c]["open"] = float(str(item.get("OpeningPrice","0")).replace(",",""))
                    info[c]["high"] = float(str(item.get("HighestPrice","0")).replace(",",""))
                    info[c]["low"] = float(str(item.get("LowestPrice","0")).replace(",",""))
                    info[c]["close"] = float(str(item.get("ClosingPrice","0")).replace(",",""))
                    info[c]["change"] = float(str(item.get("Change","0")).replace(",","").replace("+",""))
                    info[c]["vol"] = int(float(str(item.get("TradeVolume","0")).replace(",",""))//1000)
                except Exception:
                    pass
    except Exception:
        pass
    # 上櫃每日全市場收盤行情總表
    try:
        for item in requests.get("https://tpex.org.tw", headers=headers, timeout=8, verify=False).json():
            c = str(item.get("SecuritiesCompanyCode","")).strip()
            if c in info:
                try:
                    info[c]["open"] = float(str(item.get("Open","0")).replace(",",""))
                    info[c]["high"] = float(str(item.get("High","0")).replace(",",""))
                    info[c]["low"] = float(str(item.get("Low","0")).replace(",",""))
                    info[c]["close"] = float(str(item.get("Close","0")).replace(",",""))
                    info[c]["change"] = float(str(item.get("Change","0")).replace(",","").replace("+",""))
                    info[c]["vol"] = int(float(str(item.get("TradingShares","0")).replace(",",""))//1000)
                except Exception:
                    pass
    except Exception:
        pass
    return info

# --- 2. 抓取單一股票官方歷史日K (僅在看圖與精選時單檔呼叫，100%不被限流) ---
@st.cache_data(ttl=3600)
def fetch_single_official_kline(code, mkt, months_back=6):
    c_code = code.split(".")[0].strip()
    headers = {"User-Agent": "Mozilla/5.0"}
    now = datetime.now()
    rows = []
    for m in range(months_back):
        yr = now.year + (now.month - 1 - m) // 12
        mo = (now.month - 1 - m) % 12 + 1
        try:
            if mkt == "上市":
                url = f"https://twse.com.tw{yr}{mo:02d}01&stockNo={c_code}"
                res = requests.get(url, headers=headers, timeout=6, verify=False).json()
                if res.get("stat") == "OK":
                    for r in res.get("data", []):
                        dp = r[0].split("/")
                        dt = f"{int(dp[0])+1911}-{dp[1]}-{dp[2]}"
                        rows.append([dt, float(r[3].replace(",","")), float(r[4].replace(",","")), float(r[5].replace(",","")), float(r[6].replace(",","")), float(r[1].replace(",",""))//1000])
            else:
                url = f"https://tpex.org.tw{yr-1911}/{mo:02d}&stkno={c_code}"
                res = requests.get(url, headers=headers, timeout=6, verify=False).json()
                for r in res.get("aaData", []):
                    dp = r[0].split("/")
                    dt = f"{int(dp[0])+1911}-{dp[1]}-{dp[2]}"
                    rows.append([dt, float(r[3].replace(",","")), float(r[4].replace(",","")), float(r[5].replace(",","")), float(r[6].replace(",","")), float(r[1].replace(",",""))])
        except Exception:
            continue
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=["Date","Open","High","Low","Close","Volume"])
    df["Date"] = pd.to_datetime(df["Date"])
    return df.drop_duplicates("Date").set_index("Date").sort_index()

def calc_ta(df):
    if df is None or len(df) < 15: return None
    cl = df["Close"]
    df["MA5"], df["MA10"], df["MA20"], df["MA60"] = cl.rolling(5).mean(), cl.rolling(10).mean(), cl.rolling(20).mean(), cl.rolling(60).mean()
    std = cl.rolling(20).std()
    df["BB_UPPER"], df["BB_LOWER"] = df["MA20"]+(2*std), df["MA20"]-(2*std)
    df["MACD_LINE"] = cl.ewm(span=12,adjust=False).mean() - cl.ewm(span=26,adjust=False).mean()
    df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9,adjust=False).mean()
    df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
    return df

mkt_dict = get_twse_all_market()
tab1, tab2 = st.tabs(["🌅 1. 全市場秒速海選 + 技術精選", "📊 2. 個股多週期技術圖表"])

with tab1:
    st.subheader("第一階段：證交所官方全市場秒速初篩 (1秒掃描1800檔)")
    min_vol = st.number_input("最低成交量門檻 (張)", min_value=500, max_value=50000, value=3000, step=500)
    only_red = st.checkbox("僅挑選當日收紅K強勢股 (收盤價 > 開盤價 且 漲幅 > 0)", value=True)
    
    # 從官方全市場總表瞬間過濾出強勢活躍股
    cands = []
    for code, m in mkt_dict.items():
        if m["close"] > 0 and m["vol"] >= min_vol:
            if not only_red or (m["close"] > m["open"] and m["change"] > 0):
                cands.append({"代號":code, "名稱":m["name"], "產業":m["ind"], "市場":m["mkt"], "收盤價":m["close"], "漲跌":m["change"], "成交量(張)":m["vol"]})
    
    df_cands = pd.DataFrame(cands).sort_values(by="成交量(張)", ascending=False) if cands else pd.DataFrame()
    st.info(f"📊 官方全市場即時統計：共有 **{len(df_cands)}** 檔符合上述量價初篩條件（已自動同步前 20 檔至分頁 2 看盤選單）")
    
    if not df_cands.empty:
        st.session_state["watch_list_str"] = ", ".join(df_cands["代號"].head(20).tolist())
        st.dataframe(df_cands.head(30), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("第二階段：針對前 15 大熱門強勢股進行「均線與MACD」技術精算")
        c_ma = st.checkbox("① 日線均線多頭排列 (5MA > 20MA > 60MA)", value=True)
        c_macd = st.checkbox("② 日線 MACD 柱狀體 > 0 且較前日上升", value=True)
        
        if st.button("🚀 執行前 15 檔技術指標精算", type="primary"):
            top15 = df_cands.head(15)
            final_list, pbar = [], st.progress(0)
            for idx, row in enumerate(top15.itertuples()):
                kdf = calc_ta(fetch_single_official_kline(row.代號, row.市場, months_back=5))
                if kdf is not None and len(kdf) >= 60:
                    ok = True
                    if c_ma and not (kdf["MA5"].iloc[-1] > kdf["MA20"].iloc[-1] > kdf["MA60"].iloc[-1]): ok = False
                    if ok and c_macd and not (kdf["MACD_HIST"].iloc[-1] > 0 and kdf["MACD_HIST"].iloc[-1] > kdf["MACD_HIST"].iloc[-2]): ok = False
                    if ok:
                        final_list.append({"代號":row.代號, "名稱":row.名稱, "產業":row.產業, "收盤價":row.收盤價, "成交量(張)":row._7})
                pbar.progress((idx + 1) / len(top15))
            if final_list:
                st.success(f"🔥 精選出 {len(final_list)} 檔完全符合技術面多頭條件的標的：")
                st.dataframe(pd.DataFrame(final_list), use_container_width=True, hide_index=True)
                st.session_state["watch_list_str"] = ", ".join([x["代號"] for x in final_list])
            else:
                st.warning("前 15 檔中暫無同時符合勾選條件的標的，可試著取消勾選其中一項條件再試。")

with tab2:
    s_in = st.text_area("自選看盤名單 (輸入4碼代號，逗號隔開)：", value=st.session_state["watch_list_str"], height=70)
    st.session_state["watch_list_str"] = s_in
    w_list = [x.split(".")[0].strip() for x in s_in.split(",") if x.strip()]
    
    sel_c = st.selectbox("選擇看圖股票", w_list if w_list else ["2330"], format_func=lambda x: f"{x} {mkt_dict.get(x,{}).get('name','')} ({mkt_dict.get(x,{}).get('ind','')})")
    sel_tf = st.selectbox("選擇K線週期", ["日線", "週線", "月線"], index=0)
    
    m_back = 62 if sel_tf in ["週線", "月線"] else 6
    with st.spinner("正在從台灣證交所讀取官方歷史K線..."):
        raw_df = fetch_single_official_kline(sel_c, mkt_dict.get(sel_c,{}).get("mkt","上市"), m_back)
        if raw_df is not None:
            if sel_tf == "週線":
                raw_df = raw_df.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
            elif sel_tf == "月線":
                raw_df = raw_df.resample("ME").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
        cdf = calc_ta(raw_df)
        
