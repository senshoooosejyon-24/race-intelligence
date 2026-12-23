# RACE INTELLIGENCE

競艇のAI予測・期待値分析プラットフォーム（個人利用、追加費用0円）。
実際の投票は自動実行しない。分析・予測・シミュレーション専用。

## Macでの起動（最短）
ZIPを展開して **「起動_Mac.command」をダブルクリック**。初回準備・今日の番組表取得・ブラウザ表示まで自動で行う。
「開発元を確認できません」と出たら、右クリック→「開く」を選ぶ。

### コマンドで起動する場合
```sh
cd race-intelligence
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m race_intelligence.cli fetch-boat 2026-12-23
PYTHONPATH=src .venv/bin/python -m race_intelligence.cli races 2026-12-23
PYTHONPATH=src .venv/bin/python -m race_intelligence.app   # http://127.0.0.1:8765
```
公式サーバーに取得を拒否された場合は、公式ダウンロードページからブラウザで
番組表LZHを落とし、`import-boat <ファイル> <日付>` で取り込む。

## 現在の状態
Phase 0完了、Phase 1（競艇）基盤実装済み。詳細は PROGRESS.md / TASKS.md。
予測は未校正ベースラインv0。精度検証が済むまで確率を鵜呑みにしない。
