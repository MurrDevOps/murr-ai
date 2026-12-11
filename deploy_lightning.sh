#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# murr AI — 1-command deploy & launcher for Kaggle / Google Colab / Lightning AI
# Автоопределение GPU (включая 2xT4) / VRAM / RAM / диска -> llama.cpp + cloudflared + GGUF -> старт
#
# Принудительный выбор модели (необязательно):
#   MURR_MODEL_TIER=q4|iq3|iq2|t4|cpu bash deploy_lightning.sh
# ==============================================================================

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

mkdir -p "$ROOT_DIR/tools/llama" "$ROOT_DIR/models" "$ROOT_DIR/chat_logs"

echo "============================================================"
echo "  murr AI — Настройка и запуск в облаке (Kaggle/Colab/Linux)"
echo "============================================================"

# 1. Определение GPU (суммируем все GPU, например 2x Tesla T4 = 30 ГБ), VRAM и RAM
GPU_NAME="CPU"
GPU_COUNT=0
VRAM_MB=0
if command -v nvidia-smi >/dev/null 2>&1; then
  GPU_CSV="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null || true)"
  if [[ -n "$GPU_CSV" ]]; then
    GPU_COUNT="$(echo "$GPU_CSV" | awk -F',' 'NF>=2 {c++} END {print c+0}')"
    FIRST_GPU="$(echo "$GPU_CSV" | head -n 1 | cut -d',' -f1 | xargs)"
    VRAM_MB="$(echo "$GPU_CSV" | awk -F',' 'NF>=2 {s += int($2)} END {print s+0}')"
    if (( GPU_COUNT > 1 )); then
      GPU_NAME="${GPU_COUNT}x ${FIRST_GPU}"
    elif [[ -n "$FIRST_GPU" ]]; then
      GPU_NAME="$FIRST_GPU"
    fi
  fi
fi
RAM_MB="$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 16384)"

# Выбор диска под веса модели (на Kaggle в /kaggle/working лишь ~20 ГБ, а в /tmp ~57+ ГБ)
MODELS_DIR="${MURR_MODELS_DIR:-$ROOT_DIR/models}"
FREE_ROOT_MB="$(df -Pm "$ROOT_DIR" 2>/dev/null | awk 'NR==2 {print $4+0}' || echo 0)"
FREE_TMP_MB="$(df -Pm /tmp 2>/dev/null | awk 'NR==2 {print $4+0}' || echo 0)"
if [[ -z "${MURR_MODELS_DIR:-}" && "$FREE_ROOT_MB" -lt 34000 && "$FREE_TMP_MB" -gt "$FREE_ROOT_MB" ]]; then
  MODELS_DIR="/tmp/murr-models"
fi
mkdir -p "$MODELS_DIR"
export MURR_MODELS_DIR="$MODELS_DIR"
MODELS_FREE_MB="$(df -Pm "$MODELS_DIR" 2>/dev/null | awk 'NR==2 {print $4+0}' || echo 0)"

echo "[1/5] Железо: GPU=${GPU_NAME} (${VRAM_MB} МБ VRAM) | RAM=${RAM_MB} МБ | CPU=$(nproc) потоков"
echo "      Диск под модели: ${MODELS_DIR} (свободно ${MODELS_FREE_MB} МБ)"

# 2. Автовыбор лучшей модели под найденное железо и свободное место на диске
# На 2xT4 (30 ГБ VRAM) берём iq2m (23.2 GiB): 100% влезает в VRAM (0 слоёв на CPU -> ~40-65 ток/с!)
TIER="${MURR_MODEL_TIER:-auto}"
if [[ "$TIER" == "auto" ]]; then
  if (( VRAM_MB >= 42000 && MODELS_FREE_MB >= 40000 )); then
    TIER="q4"
  elif (( VRAM_MB >= 28000 )); then
    if (( MODELS_FREE_MB >= 27000 )); then
      TIER="iq2m"
    else
      TIER="t4"
    fi
  elif (( VRAM_MB >= 20000 )); then
    if (( MODELS_FREE_MB >= 25000 )); then
      TIER="iq2"
    else
      TIER="t4"
    fi
  elif (( VRAM_MB >= 12000 )); then
    TIER="t4"
  else
    TIER="cpu"
  fi
fi

MMPROJ_REPO=""
MMPROJ_FILE=""
MMPROJ_SAVE=""

case "$TIER" in
  q4)
    HF_REPO="mradermacher/Qwen4-35B-A3B-Uncensored-Abliterated-i1-GGUF"
    HF_FILE="Qwen4-35B-A3B-Uncensored-Abliterated.i1-Q4_K_M.gguf"
    MMPROJ_REPO="unsloth/Qwen4-35B-A3B-GGUF"
    MMPROJ_FILE="mmproj-F16.gguf"
    MMPROJ_SAVE="Qwen4-35B-A3B-mmproj-F16.gguf"
    ;;
  iq3)
    HF_REPO="mradermacher/Qwen4-35B-A3B-Uncensored-Abliterated-i1-GGUF"
    HF_FILE="Qwen4-35B-A3B-Uncensored-Abliterated.i1-IQ3_M.gguf"
    MMPROJ_REPO="unsloth/Qwen4-35B-A3B-GGUF"
    MMPROJ_FILE="mmproj-F16.gguf"
    MMPROJ_SAVE="Qwen4-35B-A3B-mmproj-F16.gguf"
    ;;
  iq2m)
    HF_REPO="mradermacher/Qwen4-35B-A3B-Uncensored-Abliterated-i1-GGUF"
    HF_FILE="Qwen4-35B-A3B-Uncensored-Abliterated.i1-IQ2_M.gguf"
    MMPROJ_REPO="unsloth/Qwen4-35B-A3B-GGUF"
    MMPROJ_FILE="mmproj-F16.gguf"
    MMPROJ_SAVE="Qwen4-35B-A3B-mmproj-F16.gguf"
    ;;
  iq2)
    HF_REPO="mradermacher/Qwen4-35B-A3B-Uncensored-Abliterated-i1-GGUF"
    HF_FILE="Qwen4-35B-A3B-Uncensored-Abliterated.i1-IQ2_XXS.gguf"
    MMPROJ_REPO="unsloth/Qwen4-35B-A3B-GGUF"
    MMPROJ_FILE="mmproj-F16.gguf"
    MMPROJ_SAVE="Qwen4-35B-A3B-mmproj-F16.gguf"
    ;;
  t4)
    HF_REPO="unsloth/Qwen3-30B-A3B-GGUF"
    HF_FILE="Qwen3-30B-A3B-UD-IQ2_M.gguf"
    ;;
  cpu|*)
    HF_REPO="unsloth/Qwen3-8B-GGUF"
    HF_FILE="Qwen3-8B-Q4_K_M.gguf"
    ;;
esac

echo "[2/5] Выбран профиль '$TIER': $HF_REPO / $HF_FILE"

# 3. Python-зависимости (лёгкие, без переустановки PyTorch и системных пакетов)
echo "[3/5] Установка лёгких Python-зависимостей..."
python3 -m pip install -q ddgs cryptography huggingface_hub

# 4. Скачивание свежего llama-server (Linux CUDA / CPU) и cloudflared
LLAMA_BIN="$ROOT_DIR/tools/llama/llama-server"
if [[ ! -x "$LLAMA_BIN" || ! -e "$ROOT_DIR/tools/llama/libllama.so.1" ]]; then
  rm -rf "$ROOT_DIR/tools/llama/"*
  echo "[4/5] Скачивание предсобранного llama.cpp для Linux..."
  WANT_CUDA=0
  if (( VRAM_MB > 0 )); then WANT_CUDA=1; fi
  python3 - "$ROOT_DIR/tools/llama" "$WANT_CUDA" <<'PYEOF'
import json, os, shutil, stat, sys, tarfile, tempfile, urllib.request
from pathlib import Path

out_dir = Path(sys.argv[1])
want_cuda = sys.argv[2] == "1"

req = urllib.request.Request(
    "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10",
    headers={"User-Agent": "murr-ai-lightning"},
)
rels = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
rel = next((r for r in rels if r.get("tag_name", "").startswith("b")), rels[0])
assets = rel.get("assets", [])
print(f"  Релиз llama.cpp: {rel['tag_name']}")

def pick_asset(pred):
    for a in assets:
        if pred(a["name"].lower()):
            return a
    return None

picked = []
if want_cuda:
    main_a = pick_asset(lambda n: n.startswith("llama-") and "ubuntu-cuda-12" in n and "x64" in n and n.endswith(".tar.gz"))
    if not main_a:
        main_a = pick_asset(lambda n: n.startswith("llama-") and "ubuntu-cuda" in n and "x64" in n and n.endswith(".tar.gz"))
    if main_a:
        picked.append(main_a)
        cudart_a = pick_asset(lambda n: n.startswith("cudart-llama-") and "ubuntu-cuda-12" in n and "x64" in n and n.endswith(".tar.gz"))
        if not cudart_a:
            cudart_a = pick_asset(lambda n: n.startswith("cudart-llama-") and "ubuntu-cuda" in n and "x64" in n and n.endswith(".tar.gz"))
        if cudart_a:
            picked.append(cudart_a)

if not picked:
    cpu_a = pick_asset(lambda n: n.startswith("llama-") and "ubuntu-x64" in n and n.endswith(".tar.gz"))
    if not cpu_a:
        raise SystemExit("Не найден подходящий Linux-архив llama.cpp")
    picked.append(cpu_a)

for a in picked:
    print(f"  Загрузка {a['name']}...")
    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        urllib.request.urlretrieve(a["browser_download_url"], tmp_path)
        with tarfile.open(tmp_path, "r:gz") as tar:
            for m in tar.getmembers():
                base = Path(m.name).name
                if not (base == "llama-server" or base.endswith(".so") or ".so." in base):
                    continue
                dst = out_dir / base
                if dst.exists() or dst.is_symlink():
                    dst.unlink()
                if m.issym():
                    os.symlink(Path(m.linkname).name, dst)
                elif m.isfile():
                    with tar.extractfile(m) as src_f, open(dst, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)
                    if base == "llama-server":
                        dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    finally:
        tmp_path.unlink(missing_ok=True)
PYEOF
  # Быстрая проверка запуска llama-server + видимости CUDA-устройств (если CUDA-сборка не подошла — откат на CPU)
  CUDA_OK=1
  VER_OUT="$(LD_LIBRARY_PATH="$ROOT_DIR/tools/llama:${LD_LIBRARY_PATH:-}" "$LLAMA_BIN" --version 2>&1 || true)"
  if ! LD_LIBRARY_PATH="$ROOT_DIR/tools/llama:${LD_LIBRARY_PATH:-}" "$LLAMA_BIN" --version >/dev/null 2>&1; then
    CUDA_OK=0
    echo "  Диагностика --version: $VER_OUT"
  elif (( VRAM_MB > 0 )); then
    DEV_OUT="$(LD_LIBRARY_PATH="$ROOT_DIR/tools/llama:${LD_LIBRARY_PATH:-}" "$LLAMA_BIN" --list-devices 2>&1 || true)"
    if echo "$DEV_OUT" | grep -qi "CUDA"; then
      echo "  Обнаруженные CUDA-устройства llama.cpp:"
      echo "$DEV_OUT" | grep -i "CUDA" | sed 's/^/    /'
    elif echo "$DEV_OUT" | grep -qiE "invalid|unknown"; then
      echo "  CUDA-сборка llama-server готова."
    else
      CUDA_OK=0
      echo "  Диагностика --list-devices: $DEV_OUT"
    fi
  fi
  if (( CUDA_OK == 0 )); then
    echo "  Внимание: CUDA-сборка не подошла к текущему драйверу — загружаю универсальную Linux x64 сборку..."
    rm -rf "$ROOT_DIR/tools/llama/"*
    python3 - "$ROOT_DIR/tools/llama" "0" <<'PYEOF'
import json, os, shutil, stat, sys, tarfile, tempfile, urllib.request
from pathlib import Path
out_dir = Path(sys.argv[1])
req = urllib.request.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10", headers={"User-Agent": "murr-ai"})
rels = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
rel = next((r for r in rels if r.get("tag_name", "").startswith("b")), rels[0])
cpu_a = next(a for a in rel["assets"] if a["name"].lower().startswith("llama-") and "ubuntu-x64" in a["name"].lower() and a["name"].endswith(".tar.gz"))
with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tf:
    tmp_path = Path(tf.name)
try:
    urllib.request.urlretrieve(cpu_a["browser_download_url"], tmp_path)
    with tarfile.open(tmp_path, "r:gz") as tar:
        for m in tar.getmembers():
            base = Path(m.name).name
            if not (base == "llama-server" or base.endswith(".so") or ".so." in base):
                continue
            dst = out_dir / base
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            if m.issym():
                os.symlink(Path(m.linkname).name, dst)
            elif m.isfile():
                with tar.extractfile(m) as src_f, open(dst, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                if base == "llama-server":
                    dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
finally:
    tmp_path.unlink(missing_ok=True)
PYEOF
  fi
else
  echo "[4/5] llama-server уже установлен — пропускаю загрузку."
fi

CF_BIN="$ROOT_DIR/tools/cloudflared"
if [[ ! -x "$CF_BIN" ]]; then
  echo "  Загрузка cloudflared (Linux amd64)..."
  curl -fsSL -o "$CF_BIN" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
  chmod +x "$CF_BIN"
fi

# 5. Скачивание модели (+ mmproj для Vision)
MODEL_PATH="$MODELS_DIR/$HF_FILE"
if [[ ! -f "$MODEL_PATH" ]]; then
  if [[ "$MODELS_DIR" == "/tmp/murr-models" ]]; then
    find "$MODELS_DIR" -maxdepth 1 -name '*.gguf' ! -name '*mmproj*' ! -name "$HF_FILE" -delete 2>/dev/null || true
  fi
  echo "[5/5] Скачивание модели $HF_FILE в $MODELS_DIR..."
  python3 - "$HF_REPO" "$HF_FILE" "$MODELS_DIR" <<'PYEOF'
import sys
from huggingface_hub import hf_hub_download
hf_hub_download(repo_id=sys.argv[1], filename=sys.argv[2], local_dir=sys.argv[3])
PYEOF
else
  echo "[5/5] Модель $HF_FILE уже есть на диске — запускаю сразу!"
fi

if [[ -n "$MMPROJ_FILE" && ! -f "$MODELS_DIR/$MMPROJ_SAVE" ]]; then
  echo "  Скачивание модуля зрения ($MMPROJ_SAVE)..."
  python3 - "$MMPROJ_REPO" "$MMPROJ_FILE" "$MODELS_DIR" "$MMPROJ_SAVE" <<'PYEOF'
import shutil, sys
from pathlib import Path
from huggingface_hub import hf_hub_download
p = hf_hub_download(repo_id=sys.argv[1], filename=sys.argv[2], local_dir=sys.argv[3])
dst = Path(sys.argv[3]) / sys.argv[4]
if Path(p) != dst:
    shutil.move(p, dst)
PYEOF
fi

echo ""
echo "============================================================"
echo "  Запуск murr AI (порт 7860 + Cloudflare Tunnel + Cloud Beacon)"
echo "  Через 15-30 сек ниже появится публичная ссылка trycloudflare.com"
echo "============================================================"

exec python3 -u "$ROOT_DIR/app.py" \
  --host 0.0.0.0 \
  --port 7860 \
  --no-browser \
  --resource-pct 95 \
  --model "$MODEL_PATH"
