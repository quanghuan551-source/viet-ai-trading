import os, sqlite3, threading
from datetime import datetime, timezone, timedelta
from contextlib import closing
import feedparser, yfinance as yf, pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler

ROOT=os.path.dirname(os.path.abspath(__file__))
DB=os.getenv("DB_PATH",os.path.join(ROOT,"viet_ai.db"))
SYMBOLS=["VCB","FPT","VNM","SSI","MBB","HPG","MWG","GAS","TCB","DGC"]
FRAMES={"M5":{"interval":"5m","period":"5d"},"M15":{"interval":"15m","period":"1mo"},"H1":{"interval":"60m","period":"3mo"},"D1":{"interval":"1d","period":"1y"}}
FEEDS=[
("Stockbiz - Thị trường","https://stockbiz.vn/api/rss/thi-truong.rss"),
("Stockbiz - Doanh nghiệp","https://stockbiz.vn/api/rss/doanh-nghiep.rss"),
("Vietstock","https://vietstock.vn/830/chung-khoan/co-phieu.rss"),
("VnEconomy","https://vneconomy.vn/chung-khoan.rss")]
app=FastAPI(title="VIET AI TRADING Multi-timeframe API",version="2.0.0")
app.add_middleware(CORSMiddleware,allow_origins=["*"],allow_methods=["*"],allow_headers=["*"])
scheduler=BackgroundScheduler(daemon=True); lock=threading.Lock()
state={"last_news":None,"last_scan":None,"last_eod":None,"errors":[]}
def conn():
 c=sqlite3.connect(DB,timeout=30);c.row_factory=sqlite3.Row;return c
def init():
 with closing(conn()) as c:
  c.execute("CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY,source TEXT,title TEXT,summary TEXT,link TEXT UNIQUE,published TEXT,fetched TEXT)")
  c.execute("CREATE TABLE IF NOT EXISTS analyses(symbol TEXT,frame TEXT,price REAL,change_pct REAL,rsi REAL,macd REAL,signal TEXT,score REAL,reason TEXT,updated TEXT,PRIMARY KEY(symbol,frame))")
  c.execute("CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY,symbol TEXT,kind TEXT,score REAL,message TEXT,created TEXT)")
  c.execute("CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,report_date TEXT,content TEXT,created TEXT)")
  c.commit()
def now(): return datetime.now(timezone.utc).isoformat()
def rsi(s,n=14):
 d=s.diff();g=d.clip(lower=0).rolling(n).mean();l=(-d.clip(upper=0)).rolling(n).mean()
 z=100-100/(1+g/l.replace(0,float("nan")))
 return float(z.dropna().iloc[-1]) if len(z.dropna()) else 50.0
def indicators(df):
 x=df.dropna(subset=["Close"]).copy();cl=x["Close"].astype(float)
 if len(cl)<35: raise ValueError("Không đủ nến")
 e12=cl.ewm(span=12,adjust=False).mean();e26=cl.ewm(span=26,adjust=False).mean()
 macd=e12-e26;sig=macd.ewm(span=9,adjust=False).mean()
 last=float(cl.iloc[-1]);prev=float(cl.iloc[-2]);ma20=float(cl.tail(20).mean());ma50=float(cl.tail(50).mean())
 rv=rsi(cl);m=float(macd.iloc[-1]-sig.iloc[-1])
 score=50;reasons=[]
 if last>ma20:score+=10;reasons.append("Giá trên MA20")
 else:score-=8;reasons.append("Giá dưới MA20")
 if ma20>ma50:score+=12;reasons.append("MA20 trên MA50")
 else:score-=10;reasons.append("MA20 dưới MA50")
 if m>0:score+=10;reasons.append("MACD trên đường tín hiệu")
 else:score-=6;reasons.append("MACD dưới đường tín hiệu")
 if 45<=rv<=65:score+=8;reasons.append("RSI trung tính tích cực")
 elif rv>75:score-=12;reasons.append("RSI quá mua")
 elif rv<30:reasons.append("RSI thấp, cần xác nhận")
 # candle hints, not predictive guarantees
 o=float(x["Open"].iloc[-1]) if "Open" in x else last
 h=float(x["High"].iloc[-1]) if "High" in x else last
 lo=float(x["Low"].iloc[-1]) if "Low" in x else last
 body=abs(last-o);rng=max(h-lo,1e-9)
 candle="Nến tăng" if last>o else "Nến giảm" if last<o else "Doji/ít biến động"
 if body/rng<0.12:candle="Doji/thân nến nhỏ"
 score=max(0,min(100,score))
 signal="TÍCH CỰC" if score>=70 else "CHỜ XÁC NHẬN" if score>=52 else "YẾU"
 return {"price":last,"change_pct":(last/prev-1)*100 if prev else 0,"rsi":rv,"macd":m,"score":score,"signal":signal,"reason":"; ".join(reasons+[candle]),"candle":candle}
def fetch_news():
 stamp=now();n=0
 for source,url in FEEDS:
  try:
   feed=feedparser.parse(url)
   for e in feed.entries[:35]:
    title=" ".join(str(e.get("title","")).split())[:300];link=e.get("link","")
    if not title or not link:continue
    with closing(conn()) as c:
     cur=c.execute("INSERT OR IGNORE INTO news(source,title,summary,link,published,fetched) VALUES(?,?,?,?,?,?)",
       (source,title," ".join(str(e.get("summary","")).split())[:600],link,str(e.get("published",""))[:100],stamp));n+=cur.rowcount;c.commit()
  except Exception as ex:state["errors"]=[str(ex)[:180]]+state["errors"][:4]
 state["last_news"]=stamp
 return n
def scan_symbol(sym):
 results={}
 for frame,conf in FRAMES.items():
  try:
   hist=yf.Ticker(sym+".VN").history(period=conf["period"],interval=conf["interval"],auto_adjust=False)
   if hist is None or hist.empty:raise ValueError("Nguồn giá không trả dữ liệu")
   results[frame]=indicators(hist)
   with closing(conn()) as c:
    a=results[frame]
    c.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,?,?,?,?,?,?,?)",
     (sym,frame,a["price"],a["change_pct"],a["rsi"],a["macd"],a["signal"],a["score"],a["reason"],now()));c.commit()
  except Exception as ex:
   state["errors"]=[f"{sym} {frame}: {str(ex)[:120]}"]+state["errors"][:4]
 return results
def align(results):
 # Higher timeframe trend confirmation, lower timeframe entry timing.
 weights={"D1":.4,"H1":.3,"M15":.2,"M5":.1}
 valid=[(f,results[f]) for f in weights if f in results]
 if not valid:return None
 score=sum(v["score"]*weights[f] for f,v in valid)/sum(weights[f] for f,v in valid)
 have={f for f,_ in valid}
 if "D1" in have and "H1" in have and results["D1"]["score"]<45 and results["H1"]["score"]<45:
  signal="TRÁNH / XU HƯỚNG YẾU"
 elif "D1" in have and "H1" in have and "M15" in have and "M5" in have:
  if results["D1"]["score"]>=60 and results["H1"]["score"]>=55 and results["M15"]["score"]>=55 and results["M5"]["score"]>=50:
   signal="THIẾT LẬP TÍCH CỰC – CHỜ XÁC NHẬN"
  else:signal="CHƯA ĐỒNG THUẬN ĐA KHUNG"
 else:signal="THIẾU DỮ LIỆU KHUNG"
 return {"score":round(score,1),"signal":signal,"frames":results}
def scan_all():
 stamp=now();allrows=[]
 for sym in SYMBOLS:
  r=scan_symbol(sym);a=align(r)
  if a:
   allrows.append({"symbol":sym,**a})
   if a["signal"].startswith("THIẾT LẬP"):
    with closing(conn()) as c:
     c.execute("INSERT INTO signals(symbol,kind,score,message,created) VALUES(?,?,?,?,?)",
      (sym,"MULTI_TIMEFRAME",a["score"],a["signal"]+"; kiểm tra tin tức và thanh khoản trước khi quyết định.",stamp));c.commit()
 state["last_scan"]=stamp
 return allrows
def make_eod():
 with closing(conn()) as c:
  rows=c.execute("SELECT symbol,frame,price,change_pct,rsi,macd,signal,score,reason FROM analyses ORDER BY symbol,frame").fetchall()
  news=c.execute("SELECT source,title,link FROM news ORDER BY id DESC LIMIT 15").fetchall()
 by={}
 for r in rows:by.setdefault(r["symbol"],{})[r["frame"]]=dict(r)
 lines=["BÁO CÁO CUỐI NGÀY VIET AI TRADING",datetime.now().strftime("%d/%m/%Y %H:%M"),"",
 "Bảng điểm đa khung (D1 40%, H1 30%, M15 20%, M5 10%)."]
 for sym,frames in by.items():
  a=align({f:{"score":v["score"],"signal":v["signal"],"price":v["price"],"change_pct":v["change_pct"],"rsi":v["rsi"],"macd":v["macd"],"reason":v["reason"]} for f,v in frames.items()})
  if a:lines.append(f"{sym}: {a['score']}/100 — {a['signal']}")
  for f in ["D1","H1","M15","M5"]:
   if f in frames:
    v=frames[f];lines.append(f"  {f}: {v['signal']}, RSI {v['rsi']:.1f}, {v['reason']}")
 lines += ["","TIN MỚI:"]
 for n in news:lines.append(f"- {n['source']}: {n['title']} ({n['link']})")
 lines += ["","Lưu ý: Điểm kỹ thuật là bộ lọc tham khảo, không phải dự báo chắc chắn. Cần xác minh dữ liệu, báo cáo tài chính, định giá, tin tức và rủi ro."]
 content="\n".join(lines);stamp=now()
 with closing(conn()) as c:
  c.execute("INSERT INTO reports(report_date,content,created) VALUES(?,?,?)",(datetime.now().strftime("%Y-%m-%d"),content,stamp));c.commit()
 state["last_eod"]=stamp
def refresh_all():
 if not lock.acquire(False):return
 try:fetch_news();scan_all()
 finally:lock.release()
@app.on_event("startup")
def start():
 init()
 threading.Thread(target=refresh_all,daemon=True).start()
 scheduler.add_job(refresh_all,"interval",minutes=5,id="intraday_scan",replace_existing=True)
 scheduler.add_job(make_eod,"cron",hour=15,minute=5,timezone="Asia/Ho_Chi_Minh",id="eod",replace_existing=True)
 scheduler.start()
@app.on_event("shutdown")
def stop():
 if scheduler.running:scheduler.shutdown(wait=False)
@app.get("/")
def root():return FileResponse(os.path.join(ROOT,"index.html"))
@app.get("/api/health")
def health():return {"ok":True,"ssi":False,"frames":list(FRAMES),"last":state}
@app.get("/api/analyses")
def analyses():
 with closing(conn()) as c:rows=c.execute("SELECT * FROM analyses ORDER BY symbol,frame").fetchall()
 grouped={}
 for r in rows:grouped.setdefault(r["symbol"],{})[r["frame"]]=dict(r)
 out=[]
 for sym,frames in grouped.items():
  normalized={f:{"score":v["score"],"signal":v["signal"],"price":v["price"],"change_pct":v["change_pct"],"rsi":v["rsi"],"macd":v["macd"],"reason":v["reason"]} for f,v in frames.items()}
  a=align(normalized)
  if a:out.append({"symbol":sym,**a})
 return sorted(out,key=lambda x:x["score"],reverse=True)
@app.get("/api/news")
def news(limit:int=60):
 with closing(conn()) as c:rows=c.execute("SELECT * FROM news ORDER BY id DESC LIMIT ?",(max(1,min(100,limit)),)).fetchall()
 return [dict(x) for x in rows]
@app.get("/api/signals")
def signals():
 with closing(conn()) as c:rows=c.execute("SELECT * FROM signals ORDER BY id DESC LIMIT 80").fetchall()
 return [dict(x) for x in rows]
@app.get("/api/reports/latest")
def latest():
 with closing(conn()) as c:r=c.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 1").fetchone()
 return dict(r) if r else {"content":"Chưa có báo cáo. Hãy đợi lần quét đầu tiên."}
@app.post("/api/refresh")
def refresh():
 threading.Thread(target=refresh_all,daemon=True).start()
 return {"started":True,"message":"Đã yêu cầu quét lại dữ liệu."}
