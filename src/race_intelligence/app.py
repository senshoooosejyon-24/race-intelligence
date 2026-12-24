"""Local web UI (stdlib only). Run: python -m race_intelligence.app
Then open http://127.0.0.1:8765 on Mac / phone on same Wi-Fi (use --host 0.0.0.0).
Personal use; no voting automation."""
from __future__ import annotations
import argparse, json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import __version__, boat
from .ev import evaluate
from .model import Entrant, predict, extra_features

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "race.db"

PAGE = """<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RACE INTELLIGENCE</title><style>
:root{--bg:#06231a;--card:#0b3527;--gold:#c9a227;--ink:#f5f1e6;--mut:#a9b8ae}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:-apple-system,"Hiragino Sans",sans-serif}
header{padding:20px 16px 8px}h1{margin:0;font-size:22px;letter-spacing:.12em}
h1 span{color:var(--gold)}.sub{color:var(--mut);font-size:13px;margin-top:4px}
main{padding:12px 16px 40px;max-width:880px;margin:auto}
.card{background:var(--card);border:1px solid #17503c;border-radius:14px;
padding:14px;margin:10px 0}.gold{color:var(--gold);font-weight:700}
.row{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}
small{color:var(--mut)}input,button{font-size:16px;padding:10px;border-radius:10px}
input{width:31%;background:#04231a;color:var(--ink);border:1px solid #17503c}
button{background:var(--gold);border:0;font-weight:700;width:100%;margin-top:8px}
.bar{height:8px;background:#04231a;border-radius:4px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--gold)}
.chips{position:sticky;top:0;background:var(--bg);padding:10px 0;z-index:5;
display:flex;gap:8px;overflow-x:auto;-webkit-overflow-scrolling:touch}
.chip{flex:0 0 auto;width:auto;margin:0;padding:9px 14px;border-radius:999px;
background:#0b3527;color:var(--ink);border:1px solid #17503c;font-size:15px}
.chip small{color:var(--mut);font-weight:400}
.chip.on{background:var(--gold);color:#06231a;border-color:var(--gold)}
.chip.on small{color:#3d3410}
.venuehead{font-size:18px;margin:18px 2px 2px}.top{color:var(--gold);font-weight:700}
</style></head><body>
<header><h1>RACE <span>INTELLIGENCE</span></h1>
<div class="sub" id="statusLine">読み込み中…</div></header>
<main>
<nav class="chips" id="venues"></nav>
<section id="races"></section>
<section class="card"><div class="gold">期待値チェック</div>
<p><small>的中確率(%)・オッズ(倍)・投票額(円)を入れて計算。◎本命 ○対抗 ▲穴 ☆大穴 ―見送り</small></p>
<input id="p" type="number" step="0.1" placeholder="確率%">
<input id="o" type="number" step="0.1" placeholder="オッズ">
<input id="s" type="number" step="100" value="1000">
<button onclick="calc()">計算する</button><p id="ev"></p></section>
<p><small>予測は未校正のベースラインv0です。確率の精度検証（Brier/log loss）が済むまで
表示確率を鵜呑みにしないでください。投票の自動実行は行いません。</small></p>
</main><script>
async function calc(){const r=await fetch(`/api/ev?p=${p.value/100}&odds=${o.value}&stake=${s.value}`);
const d=await r.json();ev.textContent=d.error||`${d.category} 期待回収率 ${(d.expected_roi*100).toFixed(1)}% / 期待損益 ${Math.round(d.expected_profit)}円 / 的中時 ${Math.round(d.payout_if_hit).toLocaleString()}円`;}
let ALL=[],SEL='全場';
function card(r){const top=r.entrants.reduce((a,e)=>e.p1>a.p1?e:a,r.entrants[0]);
return `<div class="card">
<div class="row"><b>${r.venue} ${r.race_no}R</b><span class="gold">締切 ${r.deadline||'-'}</span></div>
<small>${(r.title||'').replace(/Ｈ１８００ｍ/g,'1800m')}</small>
${r.entrants.map(e=>`<div class="row"><span class="${e===top?'top':''}">${e===top?'◎ ':''}${e.frame}号艇 ${e.name} <small>${e.grade}</small></span>
<span>1着 ${(e.p1*100).toFixed(1)}%</span></div><div class="bar"><i style="width:${e.p1*100}%"></i></div>`).join('')}
<p><small>3連単上位: ${r.trifecta_top.slice(0,5).map(t=>t.combination+' '+(t.probability*100).toFixed(2)+'%').join(' / ')}</small></p>
<div class="row">${r.entrants.map(e=>`<input id="exh-${r.venue_code}-${r.race_no}-${e.frame}" type="number" step="0.01" placeholder="${e.frame}号艇 展示" style="width:31%">`).join('')}</div>
<div class="row"><input id="wind-${r.venue_code}-${r.race_no}" type="number" step="1" placeholder="風 m" style="width:31%">
<input id="wave-${r.venue_code}-${r.race_no}" type="number" step="1" placeholder="波 cm" style="width:31%"></div>
<button onclick="auto(${r.venue_code},${r.race_no})">展示を自動取得して予測を更新</button>
<button onclick="upd(${r.venue_code},${r.race_no})">手入力の展示で更新</button>
</div>`;}
async function auto(vc,rno){
 const d=await (await fetch(`/api/beforeinfo?vc=${vc}&rno=${rno}`)).json();
 if(d.error){alert(d.error);return;}
 d.exhibition.forEach((x,i)=>{document.getElementById(`exh-${vc}-${rno}-${i+1}`).value=x;});
 if(d.wind_m!=null)document.getElementById(`wind-${vc}-${rno}`).value=d.wind_m;
 if(d.wave_cm!=null)document.getElementById(`wave-${vc}-${rno}`).value=d.wave_cm;
 const r=ALL.find(x=>x.venue_code===vc&&x.race_no===rno);
 r.entrants=d.entrants; r.trifecta_top=d.trifecta_top; r.model=d.model;
 const y=window.scrollY; render(); window.scrollTo(0,y);
 alert('展示を取得して予測を更新しました');
}
async function upd(vc,rno){
 const exh=[1,2,3,4,5,6].map(f=>document.getElementById(`exh-${vc}-${rno}-${f}`).value).join(',');
 const wind=document.getElementById(`wind-${vc}-${rno}`).value||0;
 const wave=document.getElementById(`wave-${vc}-${rno}`).value||0;
 const d=await (await fetch(`/api/predict?vc=${vc}&rno=${rno}&exh=${exh}&wind=${wind}&wave=${wave}`)).json();
 if(d.error){alert(d.error);return;}
 const r=ALL.find(x=>x.venue_code===vc&&x.race_no===rno);
 r.entrants=d.entrants; r.trifecta_top=d.trifecta_top; r.model=d.model;
 const y=window.scrollY; render(); window.scrollTo(0,y);
}
function render(){
 const names=[...new Set(ALL.map(r=>r.venue))];
 venues.innerHTML=['全場',...names].map(n=>{
   const rs=n==='全場'?ALL:ALL.filter(r=>r.venue===n);
   const first=rs.map(r=>r.deadline).filter(Boolean).sort()[0]||'';
   return `<button class="chip ${SEL===n?'on':''}" onclick="SEL='${n}';render()">${n} <small>${rs.length}R ${first}〜</small></button>`;}).join('');
 const list=(SEL==='全場'?ALL:ALL.filter(r=>r.venue===SEL))
   .slice().sort((a,b)=>(a.deadline||'99').localeCompare(b.deadline||'99'));
 if(SEL==='全場'){
   races.innerHTML=names.map(n=>`<div class="venuehead gold">${n}</div>`+
     list.filter(r=>r.venue===n).map(card).join('')).join('');
 }else{
   races.innerHTML=`<div class="venuehead gold">${SEL}（${list.length}レース）</div>`+list.map(card).join('');
 }
 window.scrollTo({top:0});
}
(async()=>{const d=await (await fetch('/api/races')).json();ALL=d.races;
statusLine.textContent=d.date+' のレース: '+d.races.length+'件 / '+
 [...new Set(d.races.map(r=>r.venue))].length+'場 / 版 '+d.version;
if(!ALL.length){races.innerHTML='<div class="card">まだレースデータが入っていません。黒い画面（ターミナル）の表示を写真で送ってください。原因をこちらで特定します。</div>';return;}
render();})();
</script></body></html>"""

_STATS = None
def load_stats(db):
    global _STATS
    if _STATS is not None:
        return _STATS
    stats, fstats, recent, vfstats = {}, {}, {}, {}
    try:
        for reg, vc, frame, pos in db.execute(
                "SELECT e.reg_no, e.venue_code, e.frame, f.position FROM entrants e "
                "JOIN finishes f ON f.race_date=e.race_date AND f.venue_code=e.venue_code "
                "AND f.race_no=e.race_no AND f.frame=e.frame WHERE f.position IS NOT NULL "
                "ORDER BY e.race_date, e.venue_code, e.race_no"):
            st = stats.setdefault(reg, [0,0,0]); st[0]+=1; st[1]+=pos==1; st[2]+=pos<=2
            fs = fstats.setdefault((reg,frame), [0,0]); fs[0]+=1; fs[1]+=pos==1
            rc = recent.setdefault(reg, [0.0,0.0]); rc[0]=rc[0]*0.95+(pos==1); rc[1]=rc[1]*0.95+1
            vf = vfstats.setdefault((vc,frame), [0,0]); vf[0]+=1; vf[1]+=pos==1
    except Exception:
        pass
    _STATS = (stats, fstats, recent, vfstats)
    return _STATS

def races_payload(day: str) -> dict:
    db = boat.init_db(DB)
    stats, fstats, recent, vfstats = load_stats(db)
    out = []
    for vc, venue, rno, title, deadline in db.execute(
            "SELECT venue_code,venue,race_no,title,deadline FROM races "
            "WHERE race_date=? ORDER BY venue_code,race_no", (day,)):
        ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                        national_win_rate=r[4], national_top2_rate=r[5],
                        local_win_rate=r[6], motor_top2_rate=r[7],
                        boat_top2_rate=r[8])
                for r in db.execute(
                    "SELECT frame,reg_no,name,grade,national_win_rate,"
                    "national_top2_rate,local_win_rate,motor_top2_rate,"
                    "boat_top2_rate FROM entrants WHERE race_date=? AND "
                    "venue_code=? AND race_no=? ORDER BY frame", (day, vc, rno))]
        pred = predict(ents, vc, extra=extra_features(ents, stats, fstats, recent=recent, vfstats=vfstats, venue_code=vc))
        out.append({"venue": venue, "venue_code": vc, "race_no": rno, "title": title,
                    "deadline": deadline, **pred})
    return {"date": day, "version": __version__, "races": out}

class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/":
            self._send(PAGE.encode(), "text/html; charset=utf-8")
        elif u.path == "/api/health":
            self._send(json.dumps({"ok": True, "version": __version__}).encode(),
                       "application/json")
        elif u.path == "/api/races":
            day = q.get("date", [str(date.today())])[0]
            self._send(json.dumps(races_payload(day), ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
        elif u.path == "/api/predict":
            try:
                day = q.get("date", [str(date.today())])[0]
                vc = int(q["vc"][0]); rno = int(q["rno"][0])
                exh = [float(x) if x else None for x in q.get("exh", [""])[0].split(",")]
                wind = float(q.get("wind", ["0"])[0] or 0); wave = float(q.get("wave", ["0"])[0] or 0)
                db = boat.init_db(DB)
                stats, fstats, recent, vfstats = load_stats(db)
                ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                                national_win_rate=r[4], national_top2_rate=r[5],
                                local_win_rate=r[6], motor_top2_rate=r[7], boat_top2_rate=r[8])
                        for r in db.execute(
                            "SELECT frame,reg_no,name,grade,national_win_rate,national_top2_rate,"
                            "local_win_rate,motor_top2_rate,boat_top2_rate FROM entrants "
                            "WHERE race_date=? AND venue_code=? AND race_no=? ORDER BY frame",
                            (day, vc, rno))]
                pred = predict(ents, vc, extra=extra_features(
                    ents, stats, fstats, exhibition=exh, wind_m=wind, wave_cm=wave,
                    recent=recent, vfstats=vfstats, venue_code=vc))
                body = json.dumps(pred, ensure_ascii=False)
            except Exception as e:
                body = json.dumps({"error": str(e)}, ensure_ascii=False)
            self._send(body.encode(), "application/json; charset=utf-8")
        elif u.path == "/api/beforeinfo":
            try:
                day = q.get("date", [str(date.today())])[0]
                vc = int(q["vc"][0]); rno = int(q["rno"][0])
                info = boat.fetch_beforeinfo(day, vc, rno)
                if len(info["exhibition"]) < 6:
                    raise ValueError("展示タイムがまだ公開されていません（締切30分前ごろから）")
                db = boat.init_db(DB)
                stats, fstats, recent, vfstats = load_stats(db)
                ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                                national_win_rate=r[4], national_top2_rate=r[5],
                                local_win_rate=r[6], motor_top2_rate=r[7], boat_top2_rate=r[8])
                        for r in db.execute(
                            "SELECT frame,reg_no,name,grade,national_win_rate,national_top2_rate,"
                            "local_win_rate,motor_top2_rate,boat_top2_rate FROM entrants "
                            "WHERE race_date=? AND venue_code=? AND race_no=? ORDER BY frame",
                            (day, vc, rno))]
                pred = predict(ents, vc, extra=extra_features(
                    ents, stats, fstats, exhibition=info["exhibition"],
                    wind_m=info["wind_m"] or 0, wave_cm=info["wave_cm"] or 0,
                    recent=recent, vfstats=vfstats, venue_code=vc))
                body = json.dumps({**info, **pred}, ensure_ascii=False)
            except Exception as e:
                body = json.dumps({"error": str(e)}, ensure_ascii=False)
            self._send(body.encode(), "application/json; charset=utf-8")
        elif u.path == "/api/ev":
            try:
                ev = evaluate(float(q["p"][0]), float(q["odds"][0]),
                              int(q.get("stake", ["100"])[0]))
                body = json.dumps(ev.__dict__, ensure_ascii=False)
            except Exception as e:  # noqa: BLE001
                body = json.dumps({"error": str(e)}, ensure_ascii=False)
            self._send(body.encode(), "application/json; charset=utf-8")
        else:
            self.send_response(404); self.end_headers()

    def log_message(self, *a) -> None:
        pass

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    print(f"RACE INTELLIGENCE: http://127.0.0.1:{a.port}  (Mac)")
    try:
        import socket
        s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.connect(("8.8.8.8",80))
        print(f"iPhone（同じWi-Fi）: http://{s.getsockname()[0]}:{a.port}")
        s.close()
    except OSError:
        pass
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()

if __name__ == "__main__":
    main()
