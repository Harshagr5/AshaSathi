#!/usr/bin/env bash
set -euo pipefail

# Serve the AWQ model from a CUDA-enabled Linux environment.
MODEL_PATH="${ASHA_MODEL_PATH:-$HOME/models/Qwen2.5-32B-Instruct-AWQ}"
if [[ ! -f "$MODEL_PATH/config.json" ]]; then
  echo 'Set ASHA_MODEL_PATH to the downloaded model directory.' >&2
  exit 1
fi
if [[ -z "${ASHA_LLM_API_KEY:-}" ]]; then
  echo 'ASHA_LLM_API_KEY is required for authenticated model serving.' >&2
  exit 1
fi
export VLLM_NO_USAGE_STATS=1
export DO_NOT_TRACK=1
export HF_HUB_OFFLINE=1
# Use vLLM's native sampler to avoid FlashInfer sampling-kernel JIT compilation.
export VLLM_USE_FLASHINFER_SAMPLER=0
exec vllm serve "$MODEL_PATH" \
  --served-model-name ashasathi-qwen \
  --quantization awq \
  --dtype half \
  --max-model-len 8192 \
  --max-num-seqs 2 \
  --gpu-memory-utilization 0.85 \
  --generation-config vllm \
  --host 127.0.0.1 \
  --port 8001 \
  --api-key "$ASHA_LLM_API_KEY"
