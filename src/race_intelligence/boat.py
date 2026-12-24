"""BOAT RACE official data adapter (番組表 B / 競走成績 K).

Source: official download page, one LZH file per day covering all 24 venues.
Personal use only, low frequency (>=3s between requests), cached on disk.
If the server refuses (e.g. 403), we stop and report; manual import of a
file downloaded in a browser is supported instead. No access-control bypass.
"""
from __future__ import annotations
import re, sqlite3, time, urllib.error, urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .model import Entrant

BASE = "https://www1.mbrace.or.jp/od2"
VENUES = {1:"桐生",2:"戸田",3:"江戸川",4:"平和島",5:"多摩川",6:"浜名湖",
          7:"蒲郡",8:"常滑",9:"津",10:"三国",11:"びわこ",12:"住之江",
          13:"尼崎",14:"鳴門",15:"丸亀",16:"児島",17:"宮島",18:"徳山",
          19:"下関",20:"若松",21:"芦屋",22:"福岡",23:"唐津",24:"大村"}

class FetchBlocked(RuntimeError):
    pass

def file_url(kind: str, d: date) -> str:
    return f"{BASE}/{kind}/{d:%Y%m}/{kind.lower()}{d:%y%m%d}.lzh"

def fetch_day(kind: str, d: date, raw_dir: Path, min_interval: float = 3.0) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    dest = raw_dir / f"{kind.lower()}{d:%y%m%d}.lzh"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    time.sleep(min_interval)
    req = urllib.request.Request(file_url(kind, d), headers={
        "User-Agent": "RACE-INTELLIGENCE personal research (1 file/day)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        raise FetchBlocked(
            f"{kind} {d} fetch refused: HTTP {e.code}. "
            "Download manually from the official page and use `import`.") from e
    dest.write_bytes(data)
    return dest

def extract_text(lzh_path: Path) -> str:
    import lhafile  # free OSS, only non-stdlib dependency of the core
    lf = lhafile.Lhafile(str(lzh_path))
    raw = lf.read(lf.namelist()[0])
    return raw.decode("cp932", errors="replace")

@dataclass
class Race:
    venue_code: int
    venue: str
    race_no: int
    title: str = ""
    deadline: str = ""
    entrants: list[Entrant] = field(default_factory=list)

# 実フォーマット（2026-12-23 実ファイルで確認）:
# "1 5084末永和也27佐賀53A1 6.98 46.59 7.44 58.99 42 24.14 56 35.39 ..."
_ENTRANT = re.compile(
    r"^([1-6]) (\d{4})(.{4})(\d{2})(.{2})(\d{2})([AB][12])\s+(.*)$")
_RACE_HEAD = re.compile(r"^([０-９\d]+)Ｒ\s+(.*?)(?:電話投票締切予定\s*([０-９:：]+))?\s*$")
_VENUE_HEAD = re.compile(r"^(\d{2})BBGN")
_FW = str.maketrans("０１２３４５６７８９：", "0123456789:")

def parse_program(text: str) -> list[Race]:
    """Parse a 番組表 (B) text. Tolerant: unparseable lines are skipped."""
    races: list[Race] = []
    venue_code, current = 0, None
    for line in text.splitlines():
        m = _VENUE_HEAD.match(line)
        if m:
            venue_code = int(m.group(1)); continue
        m = _RACE_HEAD.match(line.strip())
        if m:
            current = Race(venue_code, VENUES.get(venue_code, str(venue_code)),
                           int(m.group(1).translate(_FW)),
                           m.group(2).replace("\u3000", " ").strip(),
                           (m.group(3) or "").translate(_FW))
            races.append(current); continue
        m = _ENTRANT.match(line.rstrip())
        if m and current is not None:
            g = m.groups()
            # ボートNOが3桁だとモーター2率とくっつく（例 "25.68148"）ため
            # 空白区切りではなく桁数で読む
            tm = re.match(
                r"(\d\.\d{2})\s+(\d+\.\d{2})\s+(\d\.\d{2})\s+"
                r"(\d+\.\d{2})\s+(\d+)\s+(\d+\.\d{2})\s*(\d+?)\s*"
                r"(100\.00|\d{1,2}\.\d{2})(?=\s|$)", g[7])
            if not tm:
                continue
            vals = [float(x) for x in tm.groups()]
            current.entrants.append(Entrant(
                frame=int(g[0]), reg_no=int(g[1]),
                name=g[2].replace("\u3000", "").strip(),
                age=int(g[3]), branch=g[4].strip(), weight=float(g[5]),
                grade=g[6],
                national_win_rate=vals[0], national_top2_rate=vals[1],
                local_win_rate=vals[2], local_top2_rate=vals[3],
                motor_no=int(vals[4]), motor_top2_rate=vals[5],
                boat_no=int(vals[6]), boat_top2_rate=vals[7]))
    return [r for r in races if r.entrants]

_PAYOUT = re.compile(
    r"(３連単|3連単|３連複|3連複|２連単|2連単|２連複|2連複|単勝|複勝|拡連複)"
    r"\s+([\d\-]+)\s+([\d,]+)円(?:\s+人気\s*(\d+))?")

def parse_payouts(text: str) -> list[dict]:
    """Extract payout lines from a 競走成績 (K) text."""
    out = []
    for line in text.splitlines():
        for m in _PAYOUT.finditer(line.translate(_FW)):
            out.append({"bet_type": m.group(1), "combination": m.group(2),
                        "payout_yen": int(m.group(3).replace(",", "")),
                        "popularity": int(m.group(4)) if m.group(4) else None})
    return out

def init_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS races(
      race_date TEXT, sport TEXT, venue_code INT, venue TEXT, race_no INT,
      title TEXT, deadline TEXT, source TEXT, fetched_at TEXT,
      PRIMARY KEY(race_date, sport, venue_code, race_no));
    CREATE TABLE IF NOT EXISTS entrants(
      race_date TEXT, sport TEXT, venue_code INT, race_no INT, frame INT,
      reg_no INT, name TEXT, grade TEXT, national_win_rate REAL,
      national_top2_rate REAL, local_win_rate REAL, motor_top2_rate REAL,
      boat_top2_rate REAL,
      PRIMARY KEY(race_date, sport, venue_code, race_no, frame));
    CREATE TABLE IF NOT EXISTS predictions(
      id INTEGER PRIMARY KEY, created_at TEXT, race_date TEXT, sport TEXT,
      venue_code INT, race_no INT, model TEXT, payload_json TEXT);
    CREATE TABLE IF NOT EXISTS bets(
      id INTEGER PRIMARY KEY, created_at TEXT, race_date TEXT, sport TEXT,
      venue TEXT, race_no INT, bet_type TEXT, combination TEXT,
      stake INT, odds REAL, probability REAL, result TEXT, payout INT);
    """)
    return db

def store_program(db: sqlite3.Connection, d: date, races: list[Race],
                  source: str) -> int:
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    for r in races:
        db.execute("INSERT OR REPLACE INTO races VALUES (?,?,?,?,?,?,?,?,?)",
                   (str(d), "boat", r.venue_code, r.venue, r.race_no,
                    r.title, r.deadline, source, now))
        for e in r.entrants:
            db.execute("INSERT OR REPLACE INTO entrants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (str(d), "boat", r.venue_code, r.race_no, e.frame,
                        e.reg_no, e.name, e.grade, e.national_win_rate,
                        e.national_top2_rate, e.local_win_rate,
                        e.motor_top2_rate, e.boat_top2_rate))
    db.commit()
    return len(races)


# --- 競走成績（K）: 実ファイル 2026-12-22 で形式確認済み ---
_K_VENUE = re.compile(r"^(\d{2})KBGN")
_K_RACE = re.compile(
    r"^\s*(\d{1,2})R\s+(.*?)\s+H(\d+)m\s+(\S+)\s+風\s+(\S+)\s*(\d+)m\s+波\s*(\d+)cm")
_K_FINISH = re.compile(
    r"^\s*(\d{2}|S\d|F|L\d?)\s+([1-6])\s+(\d{4})\s+(.*?)\s+(\d+)\s+(\d+)\s+"
    r"([\d.]+)\s+([1-6])\s+([\d.]+)")
_K_PAYOUT = re.compile(
    r"(３連単|３連複|２連単|２連複|拡連複|単勝|複勝)\s+([\d\-]+)\s+(\d+)"
    r"(?:\s+人気\s*(\d+))?")

def parse_results(text: str) -> list[dict]:
    """着順・展示・進入・スタート・天候・払戻をレース単位で返す。"""
    races, venue_code, cur = [], None, None
    for line in text.splitlines():
        m = _K_VENUE.match(line)
        if m:
            venue_code = int(m.group(1)); cur = None; continue
        m = _K_RACE.match(line)
        if m and venue_code is not None:
            cur = {"venue_code": venue_code,
                   "venue": VENUES.get(venue_code, str(venue_code)),
                   "race_no": int(m.group(1)),
                   "title": m.group(2).replace("\u3000", " ").strip(),
                   "weather": m.group(4), "wind_dir": m.group(5),
                   "wind_m": int(m.group(6)), "wave_cm": int(m.group(7)),
                   "finish": [], "payouts": []}
            races.append(cur); continue
        if cur is None:
            continue
        m = _K_FINISH.match(line)
        if m:
            pos = m.group(1)
            cur["finish"].append({
                "position": int(pos) if pos.isdigit() else None,
                "status": None if pos.isdigit() else pos,
                "frame": int(m.group(2)), "reg_no": int(m.group(3)),
                "name": m.group(4).replace("\u3000", "").strip(),
                "motor_no": int(m.group(5)), "boat_no": int(m.group(6)),
                "exhibition": float(m.group(7)),
                "course": int(m.group(8)),
                "start_timing": float(m.group(9))})
            continue
        for m in _K_PAYOUT.finditer(line):
            cur["payouts"].append({
                "bet_type": m.group(1), "combination": m.group(2),
                "payout_yen": int(m.group(3)),
                "popularity": int(m.group(4)) if m.group(4) else None})
    return [r for r in races if r["finish"]]

def store_results(db: sqlite3.Connection, d: date, results: list[dict]) -> int:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS results(
      race_date TEXT, venue_code INT, race_no INT, weather TEXT,
      wind_dir TEXT, wind_m INT, wave_cm INT,
      PRIMARY KEY(race_date, venue_code, race_no));
    CREATE TABLE IF NOT EXISTS finishes(
      race_date TEXT, venue_code INT, race_no INT, frame INT,
      position INT, status TEXT, reg_no INT, exhibition REAL,
      course INT, start_timing REAL,
      PRIMARY KEY(race_date, venue_code, race_no, frame));
    CREATE TABLE IF NOT EXISTS payouts(
      race_date TEXT, venue_code INT, race_no INT, bet_type TEXT,
      combination TEXT, payout_yen INT, popularity INT,
      PRIMARY KEY(race_date, venue_code, race_no, bet_type, combination));
    """)
    for r in results:
        db.execute("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?)",
                   (str(d), r["venue_code"], r["race_no"], r["weather"],
                    r["wind_dir"], r["wind_m"], r["wave_cm"]))
        for f in r["finish"]:
            db.execute("INSERT OR REPLACE INTO finishes VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (str(d), r["venue_code"], r["race_no"], f["frame"],
                        f["position"], f["status"], f["reg_no"],
                        f["exhibition"], f["course"], f["start_timing"]))
        for pay in r["payouts"]:
            db.execute("INSERT OR REPLACE INTO payouts VALUES (?,?,?,?,?,?,?)",
                       (str(d), r["venue_code"], r["race_no"], pay["bet_type"],
                        pay["combination"], pay["payout_yen"], pay["popularity"]))
    db.commit()
    return len(results)

# --- 直前情報（展示タイム・風・波）公式ページから低頻度取得 ---
import re as _re, time as _time, urllib.request as _urlreq
_before_cache: dict = {}
_last_before_fetch = 0.0

def parse_beforeinfo(html: str) -> dict:
    text = _re.sub(r"<[^>]+>", " ", html)
    exh = [float(x) for x in _re.findall(r"\d+\.\d\s*kg\s+(\d\.\d\d)\b", text)][:6]
    wind = _re.search(r"風速\s*(\d+)\s*m", text)
    wave = _re.search(r"波高\s*(\d+)\s*cm", text)
    return {"exhibition": exh,
            "wind_m": int(wind.group(1)) if wind else None,
            "wave_cm": int(wave.group(1)) if wave else None}

def fetch_beforeinfo(day, venue_code: int, race_no: int) -> dict:
    """公式直前情報ページを1レース分だけ取得（60秒キャッシュ、3秒間隔）。"""
    global _last_before_fetch
    key = (str(day), venue_code, race_no)
    hit = _before_cache.get(key)
    if hit and _time.time() - hit[0] < 60:
        return hit[1]
    wait = 3.0 - (_time.time() - _last_before_fetch)
    if wait > 0:
        _time.sleep(wait)
    hd = str(day).replace("-", "")
    url = (f"https://www.boatrace.jp/owpc/pc/race/beforeinfo"
           f"?hd={hd}&jcd={venue_code:02d}&rno={race_no}")
    req = _urlreq.Request(url, headers={
        "User-Agent": "RACE-INTELLIGENCE personal research (low frequency)"})
    _last_before_fetch = _time.time()
    with _urlreq.urlopen(req, timeout=20) as r:
        html = r.read().decode("utf-8", "ignore")
    result = parse_beforeinfo(html)
    _before_cache[key] = (_time.time(), result)
    return result
