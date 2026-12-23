#!/bin/bash
# RACE INTELLIGENCE Mac起動（ダブルクリック用）
cd "$(dirname "$0")" || exit 1
echo "最新版を確認しています..."
if curl -fsSL --max-time 20 -o update.zip https://codeload.github.com/senshoooosejyon-24/race-intelligence/zip/refs/heads/main; then
  rm -rf update_tmp && mkdir update_tmp && unzip -qo update.zip -d update_tmp && cp -R update_tmp/race-intelligence-main/src/. src/ && cp update_tmp/race-intelligence-main/requirements.txt requirements.txt && echo "最新版に更新しました。"
  rm -rf update_tmp update.zip
else
  echo "更新確認をスキップしました（オフライン？）。今の版で起動します。"
fi
shopt -s nullglob
LOG="結果ログ.txt"
exec > >(tee "$LOG") 2>&1
echo "======================================"
echo " RACE INTELLIGENCE を起動します"
echo "======================================"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python3 が見つかりません。表示される案内に従ってインストールしてください。"
  xcode-select --install 2>/dev/null
  echo "終わったら、このファイルをもう一度ダブルクリックしてください。"
  read -n 1 -p "何かキーを押すと閉じます"; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "初回準備中です（数十秒かかります）..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || {
    echo "準備に失敗しました。この画面を写真で送ってください。"; read -n 1; exit 1; }
fi
export PYTHONPATH=src
VERSION=$(.venv/bin/python -c 'import race_intelligence; print(race_intelligence.__version__)' 2>/dev/null || echo "不明")
echo "版: $VERSION"
# 前回の画面プログラムが残っていると古い画面が表示されるため、このアプリのものだけ止める
STOPPED_OLD=0
if command -v lsof >/dev/null 2>&1; then
  for pid in $(lsof -tiTCP:8765 -sTCP:LISTEN 2>/dev/null); do
    cmd=$(ps -p "$pid" -o command= 2>/dev/null)
    case "$cmd" in
      *race_intelligence.app*)
        echo "前回の画面プログラムを止めます（古い画面が残らないようにします）。"
        kill "$pid" 2>/dev/null && STOPPED_OLD=1
        ;;
    esac
  done
fi
[ "$STOPPED_OLD" = "1" ] && sleep 1
# 手動ダウンロードした番組表ファイルがあれば自動で取り込む
for f in ./b[0-9]*.lzh ./b[0-9]*.txt ~/Downloads/b[0-9]*.lzh ~/Downloads/b[0-9]*.txt; do
  [ -f "$f" ] || continue
  base=$(basename "$f"); yymmdd=${base:1:6}
  echo "見つけた番組表ファイルを取り込みます: $base"
  .venv/bin/python -m race_intelligence.cli import-boat "$f" "20${yymmdd:0:2}-${yymmdd:2:2}-${yymmdd:4:2}"
done
TODAY=$(date +%F)
echo ""
echo "今日（$TODAY）の番組表を公式サイトから取得します..."
if .venv/bin/python -m race_intelligence.cli fetch-boat "$TODAY"; then
  echo "取得できました。"
  .venv/bin/python -m race_intelligence.cli races "$TODAY" | head -30
else
  echo ""
  echo "自動取得できませんでした。公式ダウンロードページを開きます。"
  echo "『番組表ダウンロード』で今日の日付を選んでダウンロードし、"
  echo "ダウンロードしたファイルをこのフォルダに入れて、もう一度この起動ファイルを開いてください。"
  echo "（うまくいかない場合は、この黒い画面を写真で送ってください）"
  open "https://www.boatrace.jp/owpc/pc/extra/data/download.html"
fi
echo ""
echo "ブラウザで画面を開きます。終わるときはこの黒い画面で Ctrl+C を押してください。"
(sleep 1; open "http://127.0.0.1:8765/?v=$VERSION") &
.venv/bin/python -m race_intelligence.app
