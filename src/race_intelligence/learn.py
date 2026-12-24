"""過去データで重みを学習し、時系列分割の検証期間で評価する。

- 学習: Plackett-Luce（1〜3着の順序）の対数尤度を勾配上昇で最大化、L2正則化つき。
- 分割: 日付順に前80%を学習、後20%を検証。検証期間は学習に使わない。
- 保存: 検証で現行ベースラインのLog Lossを上回った場合のみ data/model_weights.json へ。
"""
from __future__ import annotations
import json, math, sqlite3
from pathlib import Path
from .model import Entrant, FEATURE_NAMES, features, strength
from .probability import plackett_luce_top3, softmax

def _load(db):
    keys = db.execute(
        "SELECT r.race_date,r.venue_code,r.race_no FROM races r JOIN results x "
        "ON x.race_date=r.race_date AND x.venue_code=r.venue_code AND x.race_no=r.race_no "
        "ORDER BY r.race_date,r.venue_code,r.race_no").fetchall()
    races = []
    stats, fstats, recent, vfstats = {}, {}, {}, {}
    for d, vc, rno in keys:
        ents = [Entrant(frame=r[0], reg_no=r[1], name=r[2], grade=r[3],
                        national_win_rate=r[4], national_top2_rate=r[5],
                        local_win_rate=r[6], motor_top2_rate=r[7], boat_top2_rate=r[8])
                for r in db.execute(
                    "SELECT frame,reg_no,name,grade,national_win_rate,national_top2_rate,"
                    "local_win_rate,motor_top2_rate,boat_top2_rate FROM entrants "
                    "WHERE race_date=? AND venue_code=? AND race_no=? ORDER BY frame",
                    (d, vc, rno))]
        fin = {r[0]: r[1] for r in db.execute(
            "SELECT frame,position FROM finishes WHERE race_date=? AND venue_code=? AND race_no=?",
            (d, vc, rno))}
        exh = {r[0]: r[1] for r in db.execute(
            "SELECT frame,exhibition FROM finishes WHERE race_date=? AND venue_code=? AND race_no=?",
            (d, vc, rno))}
        wx = db.execute("SELECT wind_m,wave_cm FROM results WHERE race_date=? AND venue_code=? AND race_no=?",
                        (d, vc, rno)).fetchone() or (0, 0)
        order = [i for i, e in enumerate(ents) if fin.get(e.frame) in (1, 2, 3)]
        order.sort(key=lambda i: fin[ents[i].frame])
        if len(ents) == 6 and len(order) == 3:
            pay = db.execute(
                "SELECT combination,payout_yen FROM payouts WHERE race_date=? AND venue_code=? "
                "AND race_no=? AND bet_type='３連単'", (d, vc, rno)).fetchone()
            times=[exh.get(e.frame) for e in ents]
            ok=[x for x in times if x]
            mean=sum(ok)/len(ok) if ok else 0
            ranked=sorted([x for x in times if x])
            extra=[]
            for e,x in zip(ents,times):
                st=stats.get(e.reg_no,[0,0,0]); fst=fstats.get((e.reg_no,e.frame),[0,0])
                extra.append([
                    (st[1]+3)/(st[0]+18)-1/6,          # 選手の過去勝率（平滑化）
                    (st[2]+9)/(st[0]+18)-1/3,          # 過去2連対率
                    (fst[1]+2)/(fst[0]+12)-1/6,        # その枠での過去勝率
                    (mean-x)/0.1 if x and mean else 0.0,  # 展示タイム（速いほど+）
                    (wx[0] or 0)/5.0 if e.frame==1 else 0.0,   # 風×1号艇
                    (wx[1] or 0)/10.0 if e.frame==1 else 0.0,  # 波×1号艇
                    (3.5-(ranked.index(x)+1))/2.5 if x else 0.0,  # 展示順位
                    -(x-ranked[0])/0.1 if x and ranked else 0.0,   # 最速展示との差
                    ((mean-x)/0.1 if x and mean else 0.0) if e.frame==1 else 0.0,  # 展示×1号艇
                    (recent.get(e.reg_no,[0.0,0.0])[0]+1)/(recent.get(e.reg_no,[0.0,0.0])[1]+6)-1/6,  # 直近の調子（減衰）
                    (lambda s:(s[1]+10)/(s[0]+60)-1/6)(vfstats.get((vc,e.frame),[0,0])),  # 場×枠の過去勝率
                    (1.0 if e.grade=="A1" else 0.0) if e.frame==1 else 0.0,  # A1×1号艇
                ])
            races.append((d, vc, ents, order, pay, extra))
            for e in ents:
                pos=fin.get(e.frame)
                if pos:
                    st=stats.setdefault(e.reg_no,[0,0,0]); st[0]+=1; st[1]+=pos==1; st[2]+=pos<=2
                    fst=fstats.setdefault((e.reg_no,e.frame),[0,0]); fst[0]+=1; fst[1]+=pos==1
                    rc=recent.setdefault(e.reg_no,[0.0,0.0]); rc[0]=rc[0]*0.95+(pos==1); rc[1]=rc[1]*0.95+1
                    vf=vfstats.setdefault((vc,e.frame),[0,0]); vf[0]+=1; vf[1]+=pos==1
    return races

def _train(races, lr=0.3, extra_dim=0):
    epochs = max(60, min(300, 400000 // max(len(races),1)))
    dim = len(FEATURE_NAMES) + extra_dim
    w = [0.0] * dim
    # 非ゼロ特徴だけ保持して高速化（枠ダミー+数値5+場別1号艇）
    X = [[[(j, v) for j, v in enumerate(features(e, vc) + (ex[:extra_dim] if extra_dim else [])) if v]
          for e, ex in zip(ents, extra)] for _, vc, ents, _, _, extra in races]
    orders = [order for _, _, _, order, _, _ in races]
    n = len(races)
    for ep in range(epochs):
        grad = [0.0] * dim
        for xs, order in zip(X, orders):
            s = [sum(w[j] * v for j, v in x) for x in xs]
            remaining = list(range(len(xs)))
            for idx in order:
                m = max(s[i] for i in remaining)
                ex = {i: math.exp(s[i] - m) for i in remaining}
                tot = sum(ex.values())
                for i in remaining:
                    coef = (1.0 if i == idx else 0.0) - ex[i] / tot
                    if coef:
                        for j, v in xs[i]:
                            grad[j] += coef * v
                remaining.remove(idx)
        step = lr / (1 + ep * 0.02)
        for j in range(dim):
            reg = 0.01 if j >= 11 else 0.001
            w[j] += step * (grad[j] / n - reg * w[j])
    return w

def _evaluate(races, strength_fn):
    hit = frame1 = 0; ll = 0.0; tri_stake = tri_pay = tri5_pay = 0
    for d, vc, ents, order, pay, extra in races:
        s = [strength_fn(e, vc) for e in ents]
        p = softmax(s)
        top = max(range(len(ents)), key=lambda i: p[i])
        hit += top == order[0]
        f1 = next((i for i, e in enumerate(ents) if e.frame == 1), None)
        frame1 += f1 == order[0]
        ll += -math.log(max(p[order[0]], 1e-12))
        if pay:
            triples = sorted(plackett_luce_top3(s).items(), key=lambda kv: -kv[1])
            combos = ["-".join(str(ents[i].frame) for i in c) for c, _ in triples]
            tri_stake += 100
            if combos[0] == pay[0]:
                tri_pay += pay[1]
            if pay[0] in combos[:5]:
                tri5_pay += pay[1]
    n = len(races)
    return {"n": n, "hit": hit / n, "frame1": frame1 / n, "logloss": ll / n,
            "roi1": tri_pay / tri_stake if tri_stake else 0,
            "roi5": tri5_pay / (tri_stake * 5) if tri_stake else 0}


def _segments(races, w):
    """見送り条件の材料: ◎の確率帯ごとに3連単◎1点の回収率を見る。"""
    bands = [(0.3,0.4),(0.4,0.5),(0.5,0.6),(0.6,0.7),(0.7,1.01)]
    agg = {b:[0,0,0] for b in bands}  # races, hits, payout
    for d, vc, ents, order, pay, extra in races:
        if not pay: continue
        s=[sum(wi*fi for wi,fi in zip(w,features(e,vc))) for e in ents]
        triples=sorted(plackett_luce_top3(s).items(), key=lambda kv:-kv[1])
        combo="-".join(str(ents[i].frame) for i in triples[0][0])
        p1=max(softmax(s))
        for b in bands:
            if b[0] <= p1 < b[1]:
                agg[b][0]+=1
                if combo==pay[0]:
                    agg[b][1]+=1; agg[b][2]+=pay[1]
    lines=["  ◎確率帯ごとの3連単◎1点回収率（見送り条件の材料）:"]
    for (lo,hi),(n,hit,payout) in agg.items():
        if n:
            lines.append(f"    {int(lo*100)}〜{int(min(hi,1)*100)}%: {n}レース 的中{hit}回 回収率{payout/(n*100)*100:.1f}%")
    return lines

def run_learn(db_path) -> str:
    db = sqlite3.connect(db_path)
    try:
        races = _load(db)
    except sqlite3.OperationalError:
        return "学習: データがまだありません。"
    if len(races) < 500:
        return f"学習: レース数{len(races)}件では少なすぎます（最低500件、目安は1年分以上）。"
    cut = int(len(races) * 0.8)
    train, valid = races[:cut], races[cut:]
    w = _train(train)
    base = _evaluate(valid, lambda e, vc: strength(e))
    learned = _evaluate(valid, lambda e, vc: sum(wi * fi for wi, fi in zip(w, features(e, vc))))
    lines = [
        f"学習: {len(train)}レースで学習し、後の{len(valid)}レース"
        f"（{valid[0][0]}〜{valid[-1][0]}）で検証しました。",
        f"  現行ベースライン: ◎的中率{base['hit']*100:.1f}% / Log Loss {base['logloss']:.4f} / "
        f"3連単回収率 ◎1点{base['roi1']*100:.1f}%・上位5点{base['roi5']*100:.1f}%",
        f"  学習モデル      : ◎的中率{learned['hit']*100:.1f}% / Log Loss {learned['logloss']:.4f} / "
        f"3連単回収率 ◎1点{learned['roi1']*100:.1f}%・上位5点{learned['roi5']*100:.1f}%",
        f"  参考 1号艇固定  : 的中率{base['frame1']*100:.1f}%",
    ]
    lines += _segments(valid, w)
    w2 = _train(train, extra_dim=6)
    v2 = _evaluate(valid, lambda e, vc, ex=None: 0) if False else None
    # v2はextra込みで評価する
    def _eval2(races, w):
        hit=0; ll=0.0; stake=pay1=pay5=0
        for d,vc,ents,order,pay,extra in races:
            s=[sum(wi*fi for wi,fi in zip(w, features(e,vc)+ex)) for e,ex in zip(ents,extra)]
            p=softmax(s); top=max(range(6),key=lambda i:p[i]); hit+=top==order[0]
            ll+=-math.log(max(p[order[0]],1e-12))
            if pay:
                triples=sorted(plackett_luce_top3(s).items(),key=lambda kv:-kv[1])
                combos=["-".join(str(ents[i].frame) for i in c) for c,_ in triples]
                stake+=100
                if combos[0]==pay[0]: pay1+=pay[1]
                if pay[0] in combos[:5]: pay5+=pay[1]
        n=len(races)
        return hit/n, ll/n, (pay1/stake if stake else 0), (pay5/(stake*5) if stake else 0)
    h2,l2,r21,r25=_eval2(valid,w2)
    lines.append(f"  学習v2（選手過去成績・展示・風波追加）: ◎的中率{h2*100:.1f}% / Log Loss {l2:.4f} / "
                 f"3連単回収率 ◎1点{r21*100:.1f}%・上位5点{r25*100:.1f}%")
    # 展示なし版（画面で展示未入力のときの実力）
    def _eval2_mask(races, w, mask=(3,)):
        hit=0; ll=0.0
        for d,vc,ents,order,pay,extra in races:
            s=[]
            for e,ex in zip(ents,extra):
                ex2=list(ex)
                for i in mask:
                    if i < len(ex2): ex2[i]=0.0
                s.append(sum(wi*fi for wi,fi in zip(w, features(e,vc)+ex2)))
            p=softmax(s); hit+=max(range(6),key=lambda i:p[i])==order[0]
            ll+=-math.log(max(p[order[0]],1e-12))
        return hit/len(races), ll/len(races)
    hm,lm=_eval2_mask(valid,w2)
    lines.append(f"  学習v2・展示なし: ◎的中率{hm*100:.1f}% / Log Loss {lm:.4f}")
    w3 = _train(train, extra_dim=12)
    h3,l3,r31,r35=_eval2(valid,w3)
    lines.append(f"  学習v3（展示順位・直近調子・場×枠追加）: ◎的中率{h3*100:.1f}% / Log Loss {l3:.4f} / "
                 f"3連単回収率 ◎1点{r31*100:.1f}%・上位5点{r35*100:.1f}%")
    hm3,lm3=_eval2_mask(valid,w3,mask=(3,6,7,8))
    lines.append(f"  学習v3・展示なし（展示取得前の画面予測）: ◎的中率{hm3*100:.1f}% / Log Loss {lm3:.4f}")
    if l3 < l2:
        out3 = Path(db_path).parent / "model_weights_v3.json"
        out3.write_text(json.dumps({"weights": w3, "valid_logloss": l3}, ensure_ascii=False))
        lines.append("  → v3がv2に勝ったため保存しました。")
    if l2 < learned["logloss"]:
        out = Path(db_path).parent / "model_weights_v2.json"
        out.write_text(json.dumps({"weights": w2, "valid_logloss": l2}, ensure_ascii=False))
        lines.append("  → v2が勝ったため保存しました。画面の予測は選手過去成績込みのv2になります（展示入力は次段階）。")
    if learned["logloss"] < base["logloss"]:
        out = Path(db_path).parent / "model_weights.json"
        out.write_text(json.dumps({"weights": w, "features": FEATURE_NAMES,
                                   "valid_logloss": learned["logloss"],
                                   "base_logloss": base["logloss"]}, ensure_ascii=False))
        lines.append("  → 学習モデルが検証で勝ったため保存しました。次回起動から画面の予測に使われます。")
    else:
        lines.append("  → 学習モデルは検証で勝てなかったため保存しません（現行のまま）。")
    return "\n".join(lines)
