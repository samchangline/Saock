import streamlit as st
import pandas as pd
import requests
import urllib3
import plotly.graph_objects as go
from plotly.subplots import make_subplots

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
st.set_page_config(layout="wide", page_title="台股多週期海選與即時看盤")
st.title("📈 台股多週期海選與即時看盤")

if "watch_list_str" not in st.session_state:
    st.session_state["watch_list_str"] = "2303, 2881, 2603, 3231, 2356, 2330, 2317, 2454, 2382, 2882"

IND_MAP = {"01":"水泥","02":"食品","03":"塑膠","04":"紡織","05":"電機","06":"電器","10":"鋼鐵","11":"橡膠","12":"汽車","14":"營造","15":"航運","16":"觀光","17":"金融","18":"百貨","21":"化學","22":"生技","24":"半導體","25":"電腦週邊","26":"光電","27":"通信網路","28":"電子零組件","29":"電子通路","30":"資訊服務","31":"其他電子"}

@st.cache_data(ttl=86400)
def get_tw_market():
    info = {
        "2303":{"name":"聯電","ind":"半導體","mkt":"上市","vol":50000}, "2881":{"name":"富邦金","ind":"金融","mkt":"上市","vol":40000},
        "2603":{"name":"長榮","ind":"航運","mkt":"上市","vol":45000}, "3231":{"name":"緯創","ind":"電腦週邊","mkt":"上市","vol":60000},
        "2356":{"name":"英業達","ind":"電腦週邊","mkt":"上市","vol":35000}, "2330":{"name":"台積電","ind":"半導體","mkt":"上市","vol":55000},
        "2317":{"name":"鴻海","ind":"其他電子","mkt":"上市","vol":70000}, "2454":{"name":"聯發科","ind":"半導體","mkt":"上市","vol":15000},
        "2382":{"name":"廣達","ind":"電腦週邊","mkt":"上市","vol":30000}, "2882":{"name":"國泰金","ind":"金融","mkt":"上市","vol":38000}
    }
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        for url, mkt in [("https://twse.com.tw","上市"), ("https://tpex.org.tw","上櫃")]:
            for item in requests.get(url, headers=headers, timeout=4, verify=False).json():
                c = str(item.get("公司代號","")).strip()
                if len(c)==4 and c.isdigit():
                    info[c] = {"name":str(item.get("公司簡稱",c)).strip(), "ind":IND_MAP.get(str(item.get("產業別","")).strip().zfill(2),"其他"), "mkt":mkt, "vol":1000}
    except Exception:
        pass
    try:
        for item in requests.get("https://twse.com.tw", headers=headers, timeout=4, verify=False).json():
            c = str(item.get("Code","")).strip()
            if c in info: info[c]["vol"] = int(float(str(item.get("TradeVolume","0")).replace(",",""))//1000)
    except Exception:
        pass
    return info

@st.cache_data(ttl=300)
def fetch_chart(code, mkt, tf):
    c_code = code.split(".")[0].strip()
    pmap = {"1分鐘":("1m","5d"),"5分鐘":("5m","1mo"),"15分鐘":("15m","1mo"),"60分鐘":("60m","3mo"),"日線":("1d","5y"),"週線":("1wk","10y"),"月線":("1mo","max")}
    iv, rng = pmap.get(tf, ("1d","5y"))
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    for sfx in ([".TW",".TWO"] if mkt=="上市" else [".TWO",".TW"]):
        try:
            res = requests.get(f"https://yahoo.com{c_code}{sfx}?interval={iv}&range={rng}", headers=headers, timeout=6).json()
            r = res.get("chart",{}).get("result")
            if not r: continue
            ts, q = r[0].get("timestamp",[]), r[0].get("indicators",{}).get("quote",[{}])[0]
            if not ts or not q.get("close"): continue
            df = pd.DataFrame({"Open":q["open"],"High":q["high"],"Low":q["low"],"Close":q["close"],"Volume":q["volume"]}, index=pd.to_datetime(ts,unit="s",utc=True).tz_convert("Asia/Taipei")).dropna()
            if len(df) < 20: continue
            cl = df["Close"]
            df["MA5"], df["MA10"], df["MA20"], df["MA60"] = cl.rolling(5).mean(), cl.rolling(10).mean(), cl.rolling(20).mean(), cl.rolling(60).mean()
            std = cl.rolling(20).std()
            df["BB_UPPER"], df["BB_LOWER"] = df["MA20"]+(2*std), df["MA20"]-(2*std)
            df["MACD_LINE"] = cl.ewm(span=12,adjust=False).mean() - cl.ewm(span=26,adjust=False).mean()
            df["MACD_SIGNAL"] = df["MACD_LINE"].ewm(span=9,adjust=False).mean()
            df["MACD_HIST"] = df["MACD_LINE"] - df["MACD_SIGNAL"]
            return df
        except Exception:
            continue
    return None

def check_long(code, mkt):
    dd = fetch_chart(code, mkt, "日線")
    if dd is None or len(dd)<65: return False, 0, 0
    cp, vol = float(dd["Close"].iloc[-1]), float(dd["Volume"].iloc[-1])
    if vol<300000 or not (dd["MA5"].iloc[-1]>dd["MA20"].iloc[-1]>dd["MA60"].iloc[-1] and dd["MACD_HIST"].iloc[-1]>0 and dd["MACD_HIST"].iloc[-1]>dd["MACD_HIST"].iloc[-2]): return False, cp, vol
    dw = fetch_chart(code, mkt, "週線")
    if dw is None or len(dw)<65 or not (dw["MA5"].iloc[-1]>dw["MA20"].iloc[-1]>dw["MA60"].iloc[-1] and dw["MACD_LINE"].iloc[-1]>0 and dw["MACD_SIGNAL"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>0 and dw["MACD_HIST"].iloc[-1]>dw["MACD_HIST"].iloc[-2]): return False, cp, vol
    dm = fetch_chart(code, mkt, "月線")
    if dm is None or len(dm)<62 or not (dm["MA5"].iloc[-1]>dm["MA20"].iloc[-1]>dm["MA60"].iloc[-1] and dm["MACD_LINE"].iloc[-1]>0 and dm["MACD_SIGNAL"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-1]>0 and dm["MACD_HIST"].iloc[-2]>0): return False, cp, vol
    return True, cp, vol

def check_short(code, mkt):
    d60, d15, d5, d1 = fetch_chart(code,mkt,"60分鐘"), fetch_chart(code,mkt,"15分鐘"), fetch_chart(code,mkt,"5分鐘"), fetch_chart(code,mkt,"1分鐘")
    if any(x is None or len(x)<60 for x in [d60,d15,d5,d1]): return False, "非開盤時段"
    c60 = d60["MACD_HIST"].iloc[-1]>0 and d60["MACD_HIST"].iloc[-1]>d60["MACD_HIST"].iloc[-2] and d60["MA5"].iloc[-1]>d60["MA20"].iloc[-1]>d60["MA60"].iloc[-1]
    c15 = d15["MACD_HIST"].iloc[-2]<=0 and d15["MACD_HIST"].iloc[-1]>0
    c5 = d5["MACD_HIST"].iloc[-2]<=0 and d5["MACD_HIST"].iloc[-1]>0
    c1 = d1["MACD_HIST"].iloc[-1]>d1["MACD_HIST"].iloc[-2]
    if c60 and c15 and c5 and c1: return True, "🔥 100% 全部觸發！"
    st_l = [k for k,v in [("60分多頭✓",c60),("15分翻紅✓",c15),("5分翻紅✓",c5),("1分放大✓",c1)] if v]
    return False, " | ".join(st_l) if st_l else "等待中"

mkt_dict = get_tw_market()
tab1, tab2 = st.tabs(["🌅 1. 全市場海選", "⚡ 2. 即時監控與看盤"])

with tab1:
    st.write("條件：① 月/週MACD快慢線 > 0 ② 月MACD連2根 > 0 ③ 週/日MACD柱 > 0 且上升 ④ 月/週/日 5>20>60MA 多頭")
    scodes = sorted(mkt_dict.keys(), key=lambda x: mkt_dict[x]["vol"], reverse=True)
    cnt = st.slider("掃描成交量前 N 檔熱門股", 50, max(100, len(scodes)), min(150, len(scodes)), step=50)
    if st.button("🚀 開始海選", type="primary"):
        passed, pbar, stxt = [], st.progress(0), st.empty()
        for i, c in enumerate(scodes[:cnt]):
            m = mkt_dict[c]
            stxt.text(f"掃描 {c} {m['name']} ({i+1}/{cnt})...")
            ok, cp, vol = check_long(c, m["mkt"])
            if ok: passed.append({"代號":c, "名稱":m["name"], "產業":m["ind"], "收盤價":round(cp,2), "成交量(張)":int(vol//1000)})
            pbar.progress((i+1)/cnt)
        stxt.text("✅ 掃描完成！")
        if passed:
            df_r = pd.DataFrame(passed).sort_values(by="成交量(張)", ascending=False)
            st.success(f"共篩出 {len(df_r)} 檔符合條件（已自動同步至分頁 2）：")
            st.dataframe(df_r, use_container_width=True, hide_index=True)
            st.session_state["watch_list_str"] = ", ".join(df_r["代號"].tolist())
        else:
            st.warning("目前掃描範圍內無 100% 同時符合所有嚴格條件的股票。")

with tab2:
    s_in = st.text_area("監控股票代號 (可自由增減)：", value=st.session_state["watch_list_str"], height=70)
    st.session_state["watch_list_str"] = s_in
    w_list = [x.split(".")[0].strip() for x in s_in.split(",") if x.strip()]
    if st.button("⚡ 掃描監控名單短線訊號", type="primary"):
        rows, pbar = [], st.progress(0)
        for i, c in enumerate(w_list):
            m = mkt_dict.get(c, {"name":c, "ind":"其他", "mkt":"上市"})
            ok, msg = check_short(c, m["mkt"])
            rows.append({"代號":c, "名稱":m["name"], "產業":m["ind"], "符合": "✅" if ok else "❌", "狀態":msg})
            pbar.progress((i+1)/len(w_list))
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    sel_c = st.selectbox("選擇看圖股票", w_list if w_list else ["2303"], format_func=lambda x: f"{x} {mkt_dict.get(x,{}).get('name','')} ({mkt_dict.get(x,{}).get('ind','')})")
    sel_tf = st.selectbox("選擇週期", ["1分鐘","5分鐘","15分鐘","60分鐘","日線","週線","月線"], index=4)
    cdf = fetch_chart(sel_c, mkt_dict.get(sel_c,{}).get("mkt","上市"), sel_tf)
    if cdf is not None and not cdf.empty:
        pdf = cdf.tail(100).copy()
        pdf.index = pdf.index.strftime("%Y-%m-%d %H:%M") if "分鐘" in sel_tf else pdf.index.strftime("%Y-%m-%d")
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
        st.error("無法取得該週期資料")
