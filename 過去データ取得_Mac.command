#!/bin/bash
# RACE INTELLIGENCE 過去データ取得（ダブルクリック用）
cd "$(dirname "$0")" || exit 1
echo "最新版を確認しています..."
if curl -fsSL --max-time 20 -o update.zip https://codeload.github.com/senshoooosejyon-24/race-intelligence/zip/refs/heads/main; then
  rm -rf update_tmp && mkdir update_tmp && unzip -qo update.zip -d update_tmp && cp -R update_tmp/race-intelligence-main/src/. src/ && cp update_tmp/race-intelligence-main/requirements.txt requirements.txt && echo "最新版に更新しました。"
  rm -rf update_tmp update.zip
else
  echo "更新確認をスキップしました（オフライン？）。今の版で起動します。"
fi
echo "過去の番組表と競走成績を取得します。途中で止めても、再実行すれば続きから取得します。"
echo "  1) まず30日（数分）"
echo "  2) 過去1年（30〜40分ほど）"
echo "  3) 過去2年（1時間ほど）"
read -n 1 -p "番号を押してください: " choice; echo
case "$choice" in
  1) DAYS=30 ;;
  3) DAYS=730 ;;
  *) DAYS=365 ;;
esac
if [ ! -d .venv ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
PYTHONPATH=src .venv/bin/python -m race_intelligence.cli fetch-history "$DAYS" 2>&1 | tee -a "過去データ取得ログ.txt"
echo "終わりました。この画面は閉じて大丈夫です。"
read -n 1 -p "何かキーを押すと閉じます"
