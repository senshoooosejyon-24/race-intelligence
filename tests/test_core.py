import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from race_intelligence import boat
from race_intelligence.ev import evaluate, kelly_fraction
from race_intelligence.model import Entrant, predict
from race_intelligence.probability import (
    brier_score, log_loss, place_probabilities, plackett_luce_top3)

# Synthetic fixture in the official B-file layout (NOT real race data).
SAMPLE_B = """STARTB
23BBGN
\u3000１Ｒ  朝１戦\u3000\u3000\u3000          Ｈ１８００ｍ  電話投票締切予定０８：３５
1 5084末永和也27佐賀53A1 6.98 46.59 7.44 58.99 42 24.14 56 35.39 2113S       10
2 4568廣瀬真也38東京52B1 5.21 32.58 5.16 31.58 18 43.40 27 27.53 515 61
3 3838伊藤啓三51埼玉53B1 5.06 34.34 6.28 50.00 10 31.75 49 34.46 5 565        5
4 4979中野夢斗30愛知52B1 4.44 26.80 5.73 40.00 11 26.23 29 34.43 566 3        6
5 5008羽野\u3000諒29福岡53B1 4.97 28.45 4.55 25.00  9 18.87 35 32.02 4 314        7
6 4625渡邊裕貴40静岡53B1 5.24 32.65 5.05 35.00 44 36.84 43 34.46 6 614        8
23BEND
"""

class TestEV(unittest.TestCase):
    def test_positive_ev(self):
        ev = evaluate(0.10, 15.0, 1000)
        self.assertAlmostEqual(ev.expected_return, 1500)
        self.assertAlmostEqual(ev.expected_profit, 500)
        self.assertAlmostEqual(ev.expected_roi, 1.5)
    def test_skip_when_low_ev(self):
        self.assertEqual(evaluate(0.01, 10.0).category, "―")
    def test_kelly(self):
        self.assertEqual(kelly_fraction(0.01, 2.0), 0.0)
        self.assertLessEqual(kelly_fraction(0.9, 3.0), 0.05)

class TestProbability(unittest.TestCase):
    def test_triples_sum_to_one(self):
        t = plackett_luce_top3([1.0, 0.5, 0.0, -0.5, -1.0, -1.5])
        self.assertEqual(len(t), 120)
        self.assertAlmostEqual(sum(t.values()), 1.0, places=9)
    def test_place_sums(self):
        places = place_probabilities([1.0, 0.0, -1.0])
        self.assertAlmostEqual(sum(p["p1"] for p in places), 1.0, places=9)
        self.assertGreater(places[0]["p1"], places[2]["p1"])
    def test_scores(self):
        self.assertAlmostEqual(brier_score([1.0, 0.0], 0), 0.0)
        self.assertAlmostEqual(log_loss([1.0, 0.0], 0), 0.0, places=9)

class TestBoatParser(unittest.TestCase):
    def test_parse_program(self):
        races = boat.parse_program(SAMPLE_B)
        self.assertEqual(len(races), 1)
        r = races[0]
        self.assertEqual((r.venue, r.race_no, r.deadline), ("唐津", 1, "08:35"))
        self.assertEqual(len(r.entrants), 6)
        e = r.entrants[0]
        self.assertEqual((e.frame, e.reg_no, e.grade), (1, 5084, "A1"))
        self.assertAlmostEqual(e.national_win_rate, 6.98)
        self.assertEqual(e.motor_no, 42)
    def test_predict_shape(self):
        races = boat.parse_program(SAMPLE_B)
        pred = predict(races[0].entrants)
        self.assertAlmostEqual(
            sum(e["p1"] for e in pred["entrants"]), 1.0, places=9)
        self.assertEqual(len(pred["trifecta_top"]), 20)

if __name__ == "__main__":
    unittest.main()

from race_intelligence.analysis import rank_by_ev, race_verdict
from race_intelligence.backtest import (
    calibration_bins, evaluate_win_predictions, strategy_roi)

class TestBoatOnlyAnalysis(unittest.TestCase):
    def test_rank_and_skip(self):
        tri = [{"combination": "1-2-3", "probability": 0.10},
               {"combination": "1-3-2", "probability": 0.05}]
        ranked = rank_by_ev(tri, {"1-2-3": 8.0, "1-3-2": 30.0})
        self.assertEqual(ranked[0]["combination"], "1-3-2")  # ROI 1.5 > 0.8
        self.assertEqual(race_verdict(ranked)["verdict"], "▲")
        low = rank_by_ev(tri, {"1-2-3": 8.0})
        self.assertEqual(race_verdict(low)["verdict"], "―")
        self.assertEqual(race_verdict([])["verdict"], "―")
    def test_backtest_metrics(self):
        recs = [{"probs": [0.5, 0.3, 0.2], "winner_frame": 1},
                {"probs": [0.2, 0.3, 0.5], "winner_frame": 2}]
        m = evaluate_win_predictions(recs)
        self.assertEqual(m["races"], 2)
        self.assertAlmostEqual(m["top_pick_hit_rate"], 0.5)
        self.assertEqual(len(calibration_bins(recs)), 10)
        roi = strategy_roi([{"stake": 100, "payout": 1500},
                            {"stake": 100, "payout": 0}])
        self.assertAlmostEqual(roi["roi"], 7.5)
