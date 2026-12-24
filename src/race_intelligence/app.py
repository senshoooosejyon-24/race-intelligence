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

PAGE = (Path(__file__).parent / "page.html").read_text(encoding="utf-8")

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
