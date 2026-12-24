"""CLI: python -m race_intelligence.cli <command>
  fetch-boat YYYY-MM-DD     official B file -> SQLite (1 request, cached)
  import-boat FILE DATE     manually downloaded .lzh/.txt -> SQLite
  races YYYY-MM-DD          list stored races with baseline prediction
  ev PROB ODDS [STAKE]      expected-value check
  fetch-history DAYS [END]  past B (program) + K (results) files, resumable
"""
from __future__ import annotations
import json, sys
from datetime import date, timedelta
from pathlib import Path

from . import boat
from .ev import evaluate, kelly_fraction
from .model import Entrant, predict

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "race.db"
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

def _load_and_store(text: str, d: date, source: str) -> bool:
    races = boat.parse_program(text)
    if not races:
        # 診断用に先頭行を保存（実フォーマット確認用）
        RAW.mkdir(parents=True, exist_ok=True)
        (RAW / f"diagnostic_{d}.txt").write_text(
            "\n".join(text.splitlines()[:60]), encoding="utf-8")
        print("ファイルは取得できましたが、レースを読み取れませんでした。")
        print(f"診断用ファイルを保存しました: data/raw/diagnostic_{d}.txt")
        return False
    db = boat.init_db(DB)
    n = boat.store_program(db, d, races, source)
    print(f"Stored {n} races / {sum(len(r.entrants) for r in races)} entrants for {d}.")
    return True

sys.stdout.reconfigure(line_buffering=True)

def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__); return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "fetch-boat":
        d = date.fromisoformat(args[0])
        try:
            path = boat.fetch_day("B", d, RAW)
        except boat.FetchBlocked as e:
            print(e); return 1
        if not _load_and_store(boat.extract_text(path), d, boat.file_url("B", d)):
            return 1
    elif cmd == "import-boat":
        p, d = Path(args[0]), date.fromisoformat(args[1])
        text = (boat.extract_text(p) if p.suffix.lower() == ".lzh"
                else p.read_bytes().decode("cp932", errors="replace"))
        if not _load_and_store(text, d, f"manual import: {p.name}"):
            return 1
    elif cmd == "races":
        d = args[0]
        db = boat.init_db(DB)
        rows = db.execute(
            "SELECT venue_code, venue, race_no, title, deadline FROM races "
            "WHERE race_date=? ORDER BY venue_code, race_no", (d,)).fetchall()
        if not rows:
            print(f"No stored races for {d}. Run fetch-boat or import-boat first.")
            return 1
        for vc, venue, rno, title, deadline in rows:
            ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                            national_win_rate=r[4], national_top2_rate=r[5],
                            local_win_rate=r[6], motor_top2_rate=r[7],
                            boat_top2_rate=r[8])
                    for r in db.execute(
                        "SELECT frame,reg_no,name,grade,national_win_rate,"
                        "national_top2_rate,local_win_rate,motor_top2_rate,"
                        "boat_top2_rate FROM entrants WHERE race_date=? AND "
                        "venue_code=? AND race_no=? ORDER BY frame", (d, vc, rno))]
            pred = predict(ents, vc)
            top = max(pred["entrants"], key=lambda x: x["p1"])
            tri = pred["trifecta_top"][0]
            print(f"{venue} {rno}R {deadline} {title} | 本命候補 "
                  f"{top['frame']}号艇 {top['name']} P1={top['p1']:.1%} | "
                  f"3連単最上位 {tri['combination']} {tri['probability']:.2%}")
    elif cmd == "fetch-history":
        days = int(args[0])
        end = date.fromisoformat(args[1]) if len(args) > 1 else date.today() - timedelta(days=1)
        ok = fail = 0
        for i in range(days):
            d = end - timedelta(days=i)
            try:
                bp = boat.fetch_day("B", d, RAW)
                races = boat.parse_program(boat.extract_text(bp))
                if races:
                    boat.store_program(boat.init_db(DB), d, races, boat.file_url("B", d))
                kp = boat.fetch_day("K", d, RAW)
                boat.store_results(boat.init_db(DB), d,
                                   boat.parse_results(boat.extract_text(kp)))
                ok += 1
                print(f"[{i+1}/{days}] {d} 番組表{len(races)}レース + 結果ファイル保存", flush=True)
            except Exception as e:  # 1日失敗しても全体は止めない
                fail += 1
                print(f"[{i+1}/{days}] {d} 取得できず: {e}", flush=True)
        print(f"完了: 成功{ok}日 / 失敗{fail}日。再実行すると続きから取得します。")
    elif cmd == "import-results":
        # 保存済みのKファイルを全部読み直してDBへ（取得し直し不要）
        import re as _re
        total = 0
        for kp in sorted(RAW.glob("k*.lzh")):
            m = _re.match(r"k(\d{2})(\d{2})(\d{2})", kp.stem)
            if not m: continue
            d = date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
            n = boat.store_results(boat.init_db(DB), d,
                                   boat.parse_results(boat.extract_text(kp)))
            total += n
            print(d, n, "レース")
        print(f"競走成績 合計{total}レースを取り込みました。")
    elif cmd == "backtest":
        from .backtest import run_backtest
        print(run_backtest(DB))
        from .learn import run_learn
        print(run_learn(DB))
    elif cmd == "ev":
        prob, odds = float(args[0]), float(args[1])
        stake = int(args[2]) if len(args) > 2 else 100
        print(json.dumps({**evaluate(prob, odds, stake).__dict__,
                          "kelly_capped": kelly_fraction(prob, odds)},
                         ensure_ascii=False, indent=2))
    else:
        print(__doc__); return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
