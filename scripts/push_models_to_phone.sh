#!/usr/bin/env bash
# Push on-device MiniCPM-V 4.7 1B + MiniCPM-OCR 1.0 GGUF weights to an unrooted Android phone
# for Closing Guard v0.2.0 standalone mode (/sdcard/Android/data/com.closingguard.app/files/models/).
set -euo pipefail

SERIAL="${1:-}"
ADB_CMD=(adb)
if [[ -n "$SERIAL" ]]; then
  ADB_CMD=(adb -s "$SERIAL")
fi

DEST_ROOT="/sdcard/Android/data/com.closingguard.app/files/models"
"${ADB_CMD[@]}" shell "mkdir -p $DEST_ROOT/minicpm-v-4_7-1b $DEST_ROOT/minicpm-ocr-1.0"

find_first_existing() {
  for p in "$@"; do
    if [[ -f "$p" ]]; then
      echo "$p"
      return 0
    fi
  done
  return 1
}

VLM_GGUF=$(find_first_existing \
  "$HOME/.cache/closing-guard/models/MiniCPM-V-4_7-1B-Q4_K_M.gguf" \
  "$HOME/.cache/field-spark-models/MiniCPM-V-4_7-1B-Q4_K_M.gguf" \
  "$HOME/.cache/chempair/models/minicpm-v-4_7/MiniCPM-V-4_7-1B-Q4_K_M.gguf")

VLM_MMPROJ=$(find_first_existing \
  "$HOME/.cache/closing-guard/models/mmproj-model-f16-4x.gguf" \
  "$HOME/.cache/field-spark-models/mmproj-model-f16-4x.gguf" \
  "$HOME/.cache/closing-guard/models/mmproj-v47-f16.gguf" \
  "$HOME/.cache/field-spark-models/mmproj-model-f16.gguf")

echo "[1/2] Pushing MiniCPM-V 4.7 1B -> $DEST_ROOT/minicpm-v-4_7-1b/"
"${ADB_CMD[@]}" push "$VLM_GGUF" "$DEST_ROOT/minicpm-v-4_7-1b/MiniCPM-V-4_7-1B-Q4_K_M.gguf"
"${ADB_CMD[@]}" push "$VLM_MMPROJ" "$DEST_ROOT/minicpm-v-4_7-1b/$(basename "$VLM_MMPROJ")"

if OCR_GGUF=$(find_first_existing \
  "$HOME/.cache/closing-guard/models/MiniCPM-OCR-1_0-Q4_K_M.gguf" \
  "$HOME/.cache/chempair/models/minicpm-ocr-1.0/MiniCPM-OCR-1_0-Q4_K_M.gguf" \
  "$HOME/.cache/closing-guard/models/MiniCPM-OCR-1_0-Q8_0.gguf"); then
  OCR_MMPROJ=$(find_first_existing \
    "$HOME/.cache/closing-guard/models/MiniCPM-OCR-1_0-mmproj-F16-4x.gguf" \
    "$HOME/.cache/chempair/models/minicpm-ocr-1.0/MiniCPM-OCR-1_0-mmproj-F16-4x.gguf" \
    "$HOME/.cache/closing-guard/models/mmproj-ocr-4x.gguf")
  echo "[2/2] Pushing MiniCPM-OCR 1.0 -> $DEST_ROOT/minicpm-ocr-1.0/"
  "${ADB_CMD[@]}" push "$OCR_GGUF" "$DEST_ROOT/minicpm-ocr-1.0/$(basename "$OCR_GGUF")"
  "${ADB_CMD[@]}" push "$OCR_MMPROJ" "$DEST_ROOT/minicpm-ocr-1.0/$(basename "$OCR_MMPROJ")"
else
  echo "[2/2] MiniCPM-OCR 1.0 GGUF not found in local cache; VLM 4.7 1B will cover meter reading."
fi

"${ADB_CMD[@]}" shell "ls -lh $DEST_ROOT/minicpm-v-4_7-1b $DEST_ROOT/minicpm-ocr-1.0"
echo "Done! Launch 打烊 · Closing Guard on your phone for 100% offline inference."
