import streamlit as st
import pandas as pd
import requests
import urllib3
from datetime import datetime
import plotly.graph_objects as go
from plotly.subplots import make_subplots

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(layout="wide", page_title="台股多週期海選與看盤")
st.title("📈 台股多週期海選與看盤系統")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2317, 2330, 2303, 2881, 2603, 3231, 2356, 2454, 2382, 2882"

IND_MAP = {"01":"水泥","02":"食品","03":"塑膠","04":"紡織","05":"電機","06":"電器","10":"鋼鐵","11":"橡膠","12":"汽車","14":"營造","15":"航運","16":"觀光","17":"金融","18":"百貨","21":"化學","22":"生技","24":"半導體","25":"電腦週邊","26":"光電","27":"通信網路","28":"電子零組件","29":"電子通路","30":"資訊服務","31":"其他電子"}

@st.cache_data(ttl=86400)
def get_tw_market():
    info = {
        "2317":{"name":"鴻海","ind":"其他電子","mkt":"上市","vol":70000}, "2330":{"name":"台積電","ind":"半導體","mkt":"上市","vol":55000},
        "2303":{"name":"聯電","ind":"半導體","mkt":"上市","vol":50000}, "2881":{"name":"富邦金","ind":"金融","mkt":"上市","vol":40000},
        "2603":{"name":"長榮","ind":"航運","mkt":"上市","vol":45000}, "3231":{"name":"緯創","ind":"電腦週邊","mkt":"上市","vol":60000},
        "2356":{"name":"英業達","ind":"電腦週邊","mkt":"上市","vol":35000}, "2454":{"name":"聯發科","ind":"半導體","mkt":"上市","vol":15000},
        "2382":{"name":"廣達","ind":"電腦週邊","mkt":"上市","vol":30000}, "2882":{"name":"國泰金","ind":"金融","mkt":"上市","vol":38000}
    }
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        for url, mkt in [("https://twse.com.tw","上市"), ("https://tpex.org.tw","上櫃")]:
            for item in requests.get(url, headers=headers, timeout=5, verify=False).json():
                c = str(item.get("公司代號","")).strip()
                if len(c)==4 and c.isdigit():
                    info[c] = {"name":str(item.get("公司簡稱",c)).strip(), "ind":IND_MAP.get(str(item.get("產業別","")).strip().zfill(2),"其他"), "mkt":mkt, "vol":1000}
    except Exception:
        pass
    try:
        for item in requests.get("https://twse.com.tw", headers=headers, timeout=5, verify=False).json():
            c = str(item.get("Code","")).strip()
            if c in info: info[c]["vol"] = int(float(str(item.get("TradeVolume","0")).replace(",",""))//1000)
    except Exception:
        pass
    return info

# --- 100% 穩定公式：直接抓取證交所/櫃買中心官方歷史日K (永不封鎖) ---
@st.cache_data(ttl=3600)
def fetch_twse_history(code, mkt, months_back=6):
    c_code = code.split(".")[0].strip()
    headers = {"User-Agent": "Mozilla/5.0"}
    now = datetime.now()
    rows = []
    for m in range(months_back):
        yr = now.year + (now.month - 1 - m) // 12
        mo = (now.month - 1 - m) % 12 + 1
        date_str = f"{yr}{mo:02d}01"
        try:
            if mkt == "上市":
                url = f"https://twse.com.tw{date_str}&stockNo={c_code}"
                res = requests.get(url, headers=headers, timeout=5, verify=False).json()
                if res.get("stat") == "OK":
                    for r in res.get("data", []):
                        dp = r[0].split("/")
                        dt = f"{int(dp[0])+1911}-{dp[1]}-{dp[2]}"
                        rows.append([dt, float(r[3].replace(",","")), float(r[4].replace(",","")), float(r[5].replace(",","")), float(r[6].replace(",","")), float(r[1].replace(",",""))])
            else:
                roc_str = f"{yr-1911}/{mo:02d}"
                url = f"https://tpex.org.tw{roc_str}&stkno={c_code}"
                res = requests.get(url, headers=headers, timeout=5, verify=False).json()
                for r in res.get("aaData", []):
                    dp = r[0].split("/")
                    dt = f"{int(dp[0])+1911}-{dp[1]}-{dp[2]}"
                    rows.append([dt, float(r[3].replace(",","")), float(r[4].replace(",","")), float(r[5].replace(",","")), float(r[6].replace(",","")), float(r[1].replace(",",""))*1000])
        except Exception:
            continue
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=["Date","Open","High","Low","Close","Volume"])
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.drop_duplicates("Date").set_index("Date").sort_index()
    return df

def add_indicators(df):
    if df is None or len(df) < 15: return None
    cl = df["Close"]
    df["MA5"], df["MA10"], df["MA20"], df["MA60"] = cl.rolling(5).mean(), cl.rolling(10).mean(), cl.rolling(20).mean(), cl.rolling(60).mean()
    std = cl.rolling(20).std()
    df["BB_UPPER"], df["BB_LOWER"] = df["MA20"]+(2*std), df["MA20"]-(2*std)
    df["MACD_LINE"] = cl.ewm(span=12,adjust=False).mean() - cl.ewm(span=26,adjust=False).mean()
    df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9,adjust=False).mean()
    df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
    return df

def get_tf_df(code, mkt, tf):
    # 若看月線或週線抓 62 個月 (算月60MA)，看日線只需抓 6 個月 (秒開)
    m_back = 62 if tf in ["週線", "月線"] else 6
    df = fetch_twse_history(code, mkt, m_back)
    if df is None or df.empty: return None
    if tf == "週線":
        df = df.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
    elif tf == "月線":
        df = df.resample("ME").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
    return add_indicators(df)

mkt_dict = get_tw_market()
tab1, tab2 = st.tabs(["🌅 1. 彈性條件海選", "📊 2. 個股多週期技術圖表"])

with tab1:
    st.subheader("彈性多頭條件海選 (選不到股時可取消勾選放寬條件)")
    c1 = st.checkbox("① 日線均線多頭 (5MA > 20MA > 60MA)", value=True)
    c2 = st.checkbox("② 日線 MACD 柱狀體 > 0 且較前日上升", value=True)
    c3 = st.checkbox("③ 週線均線多頭 + MACD快慢線 > 0 且柱狀體上升", value=True)
    c4 = st.checkbox("④ 月線均線多頭 + MACD快慢線 > 0 + 柱狀體連2紅", value=True)

    scodes = sorted(mkt_dict.keys(), key=lambda x: mkt_dict[x]["vol"], reverse=True)
    cnt = st.slider("掃描成交量前 N 檔熱門股 (因逐檔向證交所抓資料，建議選 30~80 檔)", 20, 150, 40, step=10)
    
    if st.button("🚀 開始執行海選", type="primary"):
        passed, pbar, stxt = [], st.progress(0), st.empty()
        need_months = 62 if (c3 or c4) else 5
        for i, code in enumerate(scodes[:cnt]):
            m = mkt_dict[code]
            stxt.text(f"正在精算 {code} {m['name']} ({i+1}/{cnt})...")
            raw_d = fetch_twse_history(code, m["mkt"], need_months)
            if raw_d is None or len(raw_d) < 62:
                pbar.progress((i+1)/cnt)
                continue
            dd = add_indicators(raw_d.copy())
            ok = True
            if c1 and not (dd["MA5"].iloc[-1] > dd["MA20"].iloc[-1] > dd["MA60"].iloc[-1]): ok = False
            if ok and c2 and not (dd["MACD_HIST"].iloc[-1] > 0 and dd["MACD_HIST"].iloc[-1] > dd["MACD_HIST"].iloc[-2]): ok = False
            if ok and c3:
                dw = add_indicators(raw_d.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna())
                if dw is None or len(dw)<62 or not (dw["MA5"].iloc[-1]>dw["MA20"].iloc[-1]>dw["MA60"].iloc[-1] and dw["MACD_LINE"].iloc[-1]>0 and dw["MACD_SIGNAL"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>dw["MACD_HIST"].iloc[-2]):
                    ok = False
            if ok and c4:
                dm = add_indicators(raw_d.resample("ME").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna())
                if dm is None or len(dm)<62 or not (dm["MA5"].iloc[-1]>dm["MA20"].iloc[-1]>dm["MA60"].iloc[-1] and dm["MACD_LINE"].iloc[-1]>0 and dm["MACD_SIGNAL"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-2]>0):
                    ok = False
            if ok:
                passed.append({"代號":code, "名稱":m["name"], "產業":m["ind"], "收盤價":round(float(dd["Close"].iloc[-1]),2), "成交量(張)":int(dd["Volume"].iloc[-1]//1000)})
            pbar.progress((i+1)/cnt)
        stxt.text("✅ 海選完成！")
        if passed:
            df_r = pd.DataFrame(passed).sort_values(by="成交量(張)", ascending=False)
            st.success(f"共篩出 {len(df_r)} 檔符合勾選條件的股票（已同步至分頁 2 看盤選單）：")
            st.dataframe(df_r, use_container_width=True, hide_index=True)
            st.session_state["watch_list_str"] = ", ".join(df_r["代號"].tolist())
        else:
            st.warning("目前勾選條件下無符合標的，請試著取消勾選上方條件 ③ 或 ④ 再重新海選！")

with tab2:
    s_in = st.text_area("自選看盤名單 (輸入4碼代號，逗號隔開)：", value=st.session_state["watch_list_str"], height=70)
    st.session_state["watch_list_str"] = s_in
    w_list = [x.split(".")[0].strip() for x in s_in.split(",") if x.strip()]
    
    sel_c = st.selectbox("選擇看圖股票", w_list if w_list else ["2317"], format_func=lambda x: f"{x} {mkt_dict.get(x,{}).get('name','')} ({mkt_dict.get(x,{}).get('ind','')})")
    sel_tf = st.selectbox("選擇K線週期", ["日線", "週線", "月線"], index=0)
    
    with st.spinner("正在從台灣證交所讀取官方K線數據..."):
        cdf = get_tf_df(sel_c, mkt_dict.get(sel_c,{}).get("mkt","上市"), sel_tf)
        
    if cdf is not None and not cdf.empty:
        pdf = cdf.tail(100).copy()
        pdf.index = pdf.index.strftime("%Y-%m-%d")
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.6,0.2,0.2])
        fig.add_trace(go.Candlestick(x=pdf.index, open=pdf["Open"], high=pdf["High"], low=pdf["Low"], close=pdf["Close"], name="K線", increasing_line_color="red", decreasing_line_color="green"), row=1, col=1)
        for col, nm, clr, w, dsh in [("MA5","5MA","orange",1,"solid"),("MA10","10MA","blue",1,"solid"),("MA20","20MA(布林中)","purple",1.5,"solid"),("MA60","60MA","brown",1.5,"solid"),("BB_UPPER","布林上軌","gray",1,"dot"),("BB_LOWER","布林下軌","gray",1,"dot")]:
            fig.add_trace(go.Scatter(x=pdf.index, y=pdf[col], name=nm, line=dict(color=clr,width=w,dash=dsh)), row=1, col=1)
