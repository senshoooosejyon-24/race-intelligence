# ARCHITECTURE
- モジュラーモノリス。Python 3.11+ 標準ライブラリ中心（MacBook Air M2/8GBで無理なく動作）。
- UI: 標準ライブラリHTTPサーバー + 単一HTML（ダークグリーン/ゴールド/ホワイト、モバイルファースト）。
  React/Viteはビルド工程と依存が増えるため不採用。必要になったらAPIを分離して移行可能。
- DB: SQLite（単一ファイル、バックアップ容易）。DuckDBは分析が重くなったら検討。
- ML: まず透明なベースライン（model.py）。Phase 3で scikit-learn / LightGBM を
  時系列分割・Brier・log loss・回収率で比較し、改善が実証されたものだけ採用。
- データ取得は取得元ごとのアダプター（boat.py / 将来 keirin.py）。仕様変更の影響を局所化。
- 確率: Plackett-Luceで1〜3着・3連単全120通りの確率を整合的に算出。
- 期待値: ev.py（期待回収率、◎○▲☆―分類、Kelly上限付き）。
