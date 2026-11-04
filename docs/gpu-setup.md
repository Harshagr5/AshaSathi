# Local Qwen serving

The prototype connects to Qwen2.5-32B-Instruct-AWQ through an authenticated,
OpenAI-compatible HTTP endpoint. Model weights are downloaded separately and are
not included in this repository.

The demonstrated configuration uses an NVIDIA RTX A6000 and a CUDA-enabled Linux
or WSL environment. The launcher uses half precision, AWQ quantization, an
8,192-token context and a maximum of two concurrent sequences.

## Environment

```bash
python3 -m venv ~/venvs/ashasathi-llm
source ~/venvs/ashasathi-llm/bin/activate
python -m pip install 'vllm==0.32.0' huggingface_hub
hf download Qwen/Qwen2.5-32B-Instruct-AWQ --local-dir ~/models/Qwen2.5-32B-Instruct-AWQ
export ASHA_MODEL_PATH=~/models/Qwen2.5-32B-Instruct-AWQ
```

Package and CUDA-driver compatibility depend on the serving environment.

## Start the model endpoint

Set `ASHA_LLM_API_KEY` privately in the serving shell, then run:

```bash
bash scripts/serve_qwen.sh
```

The launcher binds to `127.0.0.1:8001`, sets the served model name to
`ashasathi-qwen`, and uses vLLM's native sampler to avoid FlashInfer sampling-kernel
JIT compilation. API authentication remains enabled.

## Connect the application

A remote GPU can be reached through a local SSH tunnel:

```bash
ssh -N -L 127.0.0.1:8001:127.0.0.1:8001 USERNAME@GPU_HOST
```

Configure the application locally:

```dotenv
ASHA_LLM_MODE=openai
ASHA_LLM_BASE_URL=http://127.0.0.1:8001/v1
ASHA_LLM_MODEL=ashasathi-qwen
ASHA_LLM_API_KEY=
```

Set the key to the same private value used by the model server. AshaSathi sends
requests only to the configured endpoint; it does not require an OpenAI-hosted
reasoning model. Run `python scripts/check_qwen.py` to check the endpoint.

## References

- [Qwen model](https://huggingface.co/Qwen/Qwen2.5-32B-Instruct-AWQ)
- [Qwen vLLM deployment](https://qwen.readthedocs.io/en/v2.5/deployment/vllm.html)
- [vLLM environment settings](https://docs.vllm.ai/en/latest/configuration/env_vars/)
