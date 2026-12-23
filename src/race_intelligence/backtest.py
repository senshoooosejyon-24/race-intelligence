"""Backtest / calibration metrics. Feed only time-split, out-of-sample
predictions: training data must end before the first evaluated race."""
from __future__ import annotations
import math
from .probability import brier_score, log_loss

def evaluate_win_predictions(records: list[dict]) -> dict:
    """records: [{probs: [p1..p6] by frame, winner_frame: int}]"""
    if not records:
        return {"races": 0}
    n = len(records)
    hits = sum(1 for r in records
               if max(range(len(r["probs"])), key=lambda i: r["probs"][i]) + 1
               == r["winner_frame"])
    return {
        "races": n,
        "top_pick_hit_rate": hits / n,
        "brier": sum(brier_score(r["probs"], r["winner_frame"] - 1)
                     for r in records) / n,
        "log_loss": sum(log_loss(r["probs"], r["winner_frame"] - 1)
                        for r in records) / n,
    }

def calibration_bins(records: list[dict], bins: int = 10) -> list[dict]:
    """Predicted probability vs actual win frequency, per probability bin."""
    buckets: list[list[int]] = [[] for _ in range(bins)]
    for r in records:
        for i, p in enumerate(r["probs"]):
            b = min(int(p * bins), bins - 1)
            buckets[b].append(1 if i + 1 == r["winner_frame"] else 0)
    return [{"bin": f"{i/bins:.1f}-{(i+1)/bins:.1f}", "count": len(v),
             "actual_rate": (sum(v) / len(v)) if v else None}
            for i, v in enumerate(buckets)]

def strategy_roi(bets: list[dict]) -> dict:
    """bets: [{stake, payout}] payout=0 when missed. Works with historical
    payouts from 競走成績(K) even when historical odds are unavailable."""
    stake = sum(b["stake"] for b in bets)
    payout = sum(b["payout"] for b in bets)
    hits = sum(1 for b in bets if b["payout"] > 0)
    return {"bets": len(bets), "hits": hits,
            "hit_rate": hits / len(bets) if bets else 0.0,
            "total_stake": stake, "total_payout": payout,
            "roi": payout / stake if stake else 0.0,
            "profit": payout - stake}


def run_backtest(db_path) -> str:
    """番組表(B)と競走成績(K)が両方あるレースで現行モデルを評価する。
    学習は行わない（重み固定のまま過去に当てる）ので未来情報は混ざらない。"""
    import math, sqlite3
    from .model import Entrant, predict
    db = sqlite3.connect(db_path)
    try:
        keys = db.execute(
            "SELECT r.race_date, r.venue_code, r.venue, r.race_no FROM races r "
            "JOIN results x ON x.race_date=r.race_date AND x.venue_code=r.venue_code "
            "AND x.race_no=r.race_no ORDER BY r.race_date").fetchall()
    except sqlite3.OperationalError:
        return "競走成績がまだ取り込まれていません。先に import-results を実行してください。"
    if not keys:
        return "番組表と競走成績がそろったレースがありません。"
    n = top1_hit = frame1_hit = 0
    brier = logloss = 0.0
    tri_stake = tri_pay = tri5_stake = tri5_pay = 0
    bins = {}
    for d, vc, venue, rno in keys:
        ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                        national_win_rate=r[4], national_top2_rate=r[5],
                        local_win_rate=r[6], motor_top2_rate=r[7],
                        boat_top2_rate=r[8])
                for r in db.execute(
                    "SELECT frame,reg_no,name,grade,national_win_rate,"
                    "national_top2_rate,local_win_rate,motor_top2_rate,"
                    "boat_top2_rate FROM entrants WHERE race_date=? AND "
                    "venue_code=? AND race_no=? ORDER BY frame", (d, vc, rno))]
        fin = {r[0]: r[1] for r in db.execute(
            "SELECT frame, position FROM finishes WHERE race_date=? AND "
            "venue_code=? AND race_no=?", (d, vc, rno))}
        winner = next((f for f, pos in fin.items() if pos == 1), None)
        if winner is None or len(ents) < 3:
            continue
        pred = predict(ents, vc, use_learned=False)
        n += 1
        top = max(pred["entrants"], key=lambda x: x["p1"])
        top1_hit += top["frame"] == winner
        frame1_hit += winner == 1
        for e in pred["entrants"]:
            y = 1.0 if e["frame"] == winner else 0.0
            brier += (e["p1"] - y) ** 2
            if y:
                logloss += -math.log(max(e["p1"], 1e-12))
            b = min(int(e["p1"] * 10), 9)
            c, h = bins.get(b, (0, 0))
            bins[b] = (c + 1, h + y)
        pay = db.execute(
            "SELECT combination, payout_yen FROM payouts WHERE race_date=? AND "
            "venue_code=? AND race_no=? AND bet_type='３連単'",
            (d, vc, rno)).fetchone()
        if pay:
            combos = [x["combination"] for x in pred["trifecta_top"]]
            tri_stake += 100
            tri_pay += pay[1] if combos and combos[0] == pay[0] else 0
            tri5_stake += 100 * min(5, len(combos))
            tri5_pay += pay[1] if pay[0] in combos[:5] else 0
    if not n:
        return "評価できるレースがありませんでした。"
    lines = [f"評価レース数: {n}（{keys[0][0]} 〜 {keys[-1][0]}）",
             f"◎1着的中率: {top1_hit/n:.1%}（比較: 1号艇固定 {frame1_hit/n:.1%}）",
             f"Brier Score: {brier/n:.4f}（小さいほど良い）",
             f"Log Loss: {logloss/n:.4f}（小さいほど良い）",
             f"3連単 ◎1点買い回収率: {tri_pay/tri_stake:.1%}" if tri_stake else "",
             f"3連単 上位5点買い回収率: {tri5_pay/tri5_stake:.1%}" if tri5_stake else "",
             "確率の当たり具合（予測%帯 → 実際に1着になった割合）:"]
    for b in sorted(bins):
        c, h = bins[b]
        if c >= 30:
            lines.append(f"  {b*10}〜{b*10+10}%帯: 実際 {h/c:.1%}（{c}件）")
    lines.append("※30日分は目安。学習・調整には1年分以上が必要です。")
    return "\n".join(x for x in lines if x)
