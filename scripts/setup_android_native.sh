#!/usr/bin/env bash
# Fetch pinned OpenBMB/MiniCPM-V-Apps + tc-mb/llama.cpp-omni for standalone Android C++ JNI build.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$ROOT_DIR/thirdparty/MiniCPM-V-Apps"
MINICPM_APPS_COMMIT="${MINICPM_APPS_COMMIT:-cd51d084fefa261870ba4f5cef5711f2faf14890}"
LLAMA_OMNI_COMMIT="${LLAMA_OMNI_COMMIT:-eefebf4e399a3cc99119cb097d6f4c9e8f329365}"

if [ -d "$TARGET/llama.cpp-omni" ] && [ -f "$TARGET/llama.cpp-omni/CMakeLists.txt" ]; then
  echo "thirdparty/MiniCPM-V-Apps + llama.cpp-omni already ready."
  exit 0
fi

mkdir -p "$ROOT_DIR/thirdparty"
git clone https://github.com/OpenBMB/MiniCPM-V-Apps.git "$TARGET"
git -C "$TARGET" checkout "$MINICPM_APPS_COMMIT" || true
git -C "$TARGET" submodule update --init --depth 1 llama.cpp-omni
git -C "$TARGET/llama.cpp-omni" fetch --depth 1 origin "$LLAMA_OMNI_COMMIT" && git -C "$TARGET/llama.cpp-omni" checkout "$LLAMA_OMNI_COMMIT" || true
echo "Pinned MiniCPM-V-Apps & llama.cpp-omni ready."
