#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "最新版を確認しています..."
if curl -fsSL --max-time 20 -o update.zip https://codeload.github.com/senshoooosejyon-24/race-intelligence/zip/refs/heads/main; then
  rm -rf update_tmp && mkdir update_tmp && unzip -qo update.zip -d update_tmp && cp -R update_tmp/race-intelligence-main/src/. src/ && cp update_tmp/race-intelligence-main/requirements.txt requirements.txt && echo "最新版に更新しました。"
  rm -rf update_tmp update.zip
else
  echo "更新確認をスキップしました（オフライン？）。今の版で起動します。"
fi
if [ ! -d .venv ]; then python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
PYTHONPATH=src .venv/bin/python -m race_intelligence.cli import-results
PYTHONPATH=src .venv/bin/python -m race_intelligence.cli backtest | tee "検証結果.txt"
read -n 1 -p "何かキーを押すと閉じます"
