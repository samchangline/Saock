import streamlit as st
import pandas as pd
import requests
import urllib3
import re
import json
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
            for item in requests.get(url, headers=headers, timeout=6, verify=False).json():
                c = str(item.get("公司代號","")).strip()
                if len(c)==4 and c.isdigit():
                    info[c] = {"name":str(item.get("公司簡稱",c)).strip(), "ind":IND_MAP.get(str(item.get("產業別","")).strip().zfill(2),"其他"), "mkt":mkt, "vol":1000}
    except Exception:
        pass
    try:
        for item in requests.get("https://twse.com.tw", headers=headers, timeout=6, verify=False).json():
            c = str(item.get("Code","")).strip()
            if c in info: info[c]["vol"] = int(float(str(item.get("TradeVolume","0")).replace(",",""))//1000)
    except Exception:
        pass
    return info

# --- 100% 暢通台灣本土數據源：直接抓取 Yahoo 奇摩股市台灣官網技術分析 JSON ---
@st.cache_data(ttl=600)
def fetch_tw_yahoo_history(code, mkt, tf="日線"):
    c_code = code.split(".")[0].strip()
    suffix = ".TW" if mkt == "上市" else ".TWO"
    # 對應奇摩股市 K 線週期參數 (d=日, w=週, m=月, 60m=60分, 15m=15分, 5m=5分, 1m=1分)
    tf_code = {"1分鐘":"1m","5分鐘":"5m","15分鐘":"15m","60分鐘":"60m","日線":"d","週線":"w","月線":"m"}.get(tf, "d")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    
    for sfx in ([suffix, ".TWO" if suffix==".TW" else ".TW"]):
        try:
            url = f"https://yahoo.net{tf_code}&mkt=10&sym={c_code}{sfx}"
            res = requests.get(url, headers=headers, timeout=8)
            if res.status_code != 200 or '"ta":[' not in res.text:
                continue
            # 擷取 JSONP 括號內的純 JSON
            json_str = res.text[res.text.find("(")+1 : res.text.rfind(")")]
            data = json.loads(json_str)
            ta_list = data.get("ta", [])
            if not ta_list or len(ta_list) < 20:
                continue
            
            rows = []
            for item in ta_list:
                t_str = str(item.get("t", ""))
                if len(t_str) == 8:
                    dt = f"{t_str[:4]}-{t_str[4:6]}-{t_str[6:8]}"
                elif len(t_str) == 12:
                    dt = f"{t_str[:4]}-{t_str[4:6]}-{t_str[6:8]} {t_str[8:10]}:{t_str[10:12]}"
                else:
                    continue
                rows.append([dt, float(item["o"]), float(item["h"]), float(item["l"]), float(item["c"]), float(item.get("v", 0))])
            
            df = pd.DataFrame(rows, columns=["Date","Open","High","Low","Close","Volume"]).set_index("Date")
            return df
        except Exception:
            continue
    return None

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

mkt_dict = get_tw_market()
tab1, tab2 = st.tabs(["🌅 1. 彈性條件海選", "📊 2. 個股多週期技術圖表"])

with tab1:
    st.subheader("彈性多頭條件海選 (可自由勾選或取消放寬條件)")
    c1 = st.checkbox("① 日線均線多頭 (5MA > 20MA > 60MA)", value=True)
    c2 = st.checkbox("② 日線 MACD 柱狀體 > 0 且較前日上升", value=True)
    c3 = st.checkbox("③ 週線均線多頭 + MACD快慢線 > 0 且柱狀體上升", value=True)
    c4 = st.checkbox("④ 月線均線多頭 + MACD快慢線 > 0 + 柱狀體連2紅", value=True)

    scodes = sorted(mkt_dict.keys(), key=lambda x: mkt_dict[x]["vol"], reverse=True)
    cnt = st.slider("掃描成交量前 N 檔熱門股 (台灣本土高速介面，建議 100~300 檔)", 50, min(500, max(100, len(scodes))), 150, step=50)
    
    if st.button("🚀 開始執行海選", type="primary"):
        passed, valid_data_count, pbar, stxt = [], 0, st.progress(0), st.empty()
        for i, code in enumerate(scodes[:cnt]):
            m = mkt_dict[code]
            stxt.text(f"正在掃描 {code} {m['name']} ({i+1}/{cnt})...")
            raw_d = fetch_tw_yahoo_history(code, m["mkt"], "日線")
            if raw_d is None or len(raw_d) < 62:
                pbar.progress((i+1)/cnt)
                continue
            valid_data_count += 1
            dd = add_indicators(raw_d.copy())
            ok = True
            if c1 and not (dd["MA5"].iloc[-1] > dd["MA20"].iloc[-1] > dd["MA60"].iloc[-1]): ok = False
            if ok and c2 and not (dd["MACD_HIST"].iloc[-1] > 0 and dd["MACD_HIST"].iloc[-1] > dd["MACD_HIST"].iloc[-2]): ok = False
            if ok and c3:
                raw_w = fetch_tw_yahoo_history(code, m["mkt"], "週線")
                dw = add_indicators(raw_w)
                if dw is None or len(dw)<62 or not (dw["MA5"].iloc[-1]>dw["MA20"].iloc[-1]>dw["MA60"].iloc[-1] and dw["MACD_LINE"].iloc[-1]>0 and dw["MACD_SIGNAL"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>dw["MACD_HIST"].iloc[-2]):
                    ok = False
            if ok and c4:
                raw_m = fetch_tw_yahoo_history(code, m["mkt"], "月線")
                dm = add_indicators(raw_m)
                if dm is None or len(dm)<62 or not (dm["MA5"].iloc[-1]>dm["MA20"].iloc[-1]>dm["MA60"].iloc[-1] and dm["MACD_LINE"].iloc[-1]>0 and dm["MACD_SIGNAL"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-2]>0):
                    ok = False
            if ok:
                passed.append({"代號":code, "名稱":m["name"], "產業":m["ind"], "收盤價":round(float(dd["Close"].iloc[-1]),2), "成交量(張)":int(dd["Volume"].iloc[-1])})
            pbar.progress((i+1)/cnt)
        stxt.text(f"✅ 海選完成！(成功讀取 {valid_data_count}/{cnt} 檔歷史數據)")
        if passed:
            df_r = pd.DataFrame(passed).sort_values(by="成交量(張)", ascending=False)
            st.success(f"共篩出 {len(df_r)} 檔符合勾選條件的股票（已同步至分頁 2 看盤選單）：")
            st.dataframe(df_r, use_container_width=True, hide_index=True)
            st.session_state["watch_list_str"] = ", ".join(df_r["代號"].tolist())
        else:
            st.warning(f"在成功讀取的 {valid_data_count} 檔股票中，目前勾選條件下無符合標的，請試著減少勾選條件或調高掃描檔數！")

with tab2:
    s_in = st.text_area("自選看盤名單 (輸入4碼代號，逗號隔開)：", value=st.session_state["watch_list_str"], height=70)
    st.session_state["watch_list_str"] = s_in
    w_list = [x.split(".")[0].strip() for x in s_in.split(",") if x.strip()]
    
    sel_c = st.selectbox("選擇看圖股票", w_list if w_list else ["2317"], format_func=lambda x: f"{x} {mkt_dict.get(x,{}).get('name','')} ({mkt_dict.get(x,{}).get('ind','')})")
    sel_tf = st.selectbox("選擇K線週期", ["1分鐘", "5分鐘", "15分鐘", "60分鐘", "日線", "週線", "月線"], index=4)
    
    raw_chart = fetch_tw_yahoo_history(sel_c, mkt_dict.get(sel_c,{}).get("mkt","上市"), sel_tf)
    cdf = add_indicators(raw_chart)
    if cdf is not None and not cdf.empty:
        pdf = cdf.tail(100).copy()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.6,0.2,0.2])
        fig.add_trace(go.Candlestick(x=pdf.index, open=pdf["Open"], high=pdf["High"], low=pdf["Low"], close=pdf["Close"], name="K線", increasing_line_color="red", decreasing_line_color="green"), row=1, col=1)
        for col, nm, clr, w, dsh in [("MA5","5MA","orange",1,"solid"),("MA10","10MA","blue",1,"solid"),("MA20","20MA(布林中)","purple",1.5,"solid"),("MA60","60MA","brown",1.5,"solid"),("BB_UPPER","布林上軌","gray",1,"dot"),("BB_LOWER","布林下軌","gray",1,"dot")]:
            fig.add_trace(go.Scatter(x=pdf.index, y=pdf[col], name=nm, line=dict(color=clr,width=w,dash=dsh)), row=1, col=1)
        fig.add_trace(go.Bar(x=pdf.index, y=pdf["Volume"], name="成交量", marker_color=["red" if c>=o else "green" for c,o in zip(pdf["Close"],pdf["Open"])]), row=2, col=1)
        fig.add_trace(go.Bar(x=pdf.index, y=pdf["MACD_HIST"], name="MACD柱", marker_color=["red" if v>=0 else "green" for v in pdf["MACD_HIST"]]), row=3, col=1)
        fig.add_trace(go.Scatter(x=pdf.index, y=pdf["MACD_LINE"], name="快線", line=dict(color="orange",width=1.2)), row=3, col=1)
        fig.add_trace(go.Scatter(x=pdf.index, y=pdf["MACD_SIGNAL"], name="慢線", line=dict(color="blue",width=1.2)), row=3, col=1)
        fig.update_layout(height=800, xaxis_rangeslider_visible=False, template="plotly_white", margin=dict(l=10,r=10,t=30,b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.error("無法取得該檔歷史資料，請確認代號是否正確")
