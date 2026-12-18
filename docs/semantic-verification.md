# Phase 2 local semantic verification

The atomic ledger remains the source of truth. Semantic retrieval selects evidence; NLI assesses the direction of support. Exact factual and polarity conflicts take precedence over NLI. Neither model generates requirements or calls Gemini.

NLI outputs are raw model scores, not calibrated probabilities of correctness. The default entailment and contradiction cutoffs are configurable review thresholds and need validation against labelled client requests. Conflicting high-scoring evidence yields `uncertain`; it cannot be averaged away. Claims marked `unsupported` or `contradicted` move to the brief's review section while retaining their original client classification in requirement cards.

## Selected assets

| Role | Selected model | License | ONNX file | Reason |
| --- | --- | --- | --- | --- |
| Retrieval | `sentence-transformers/all-MiniLM-L6-v2` | Apache 2.0 | quantized AVX2, 23 MB | Smaller than BGE small's 133 MB standard ONNX file; 384-dimensional BERT embeddings. |
| NLI | `cross-encoder/nli-MiniLM2-L6-H768` | Apache 2.0 | quantized AVX2, 82.8 MB | Smaller than DeBERTa v3 small's 568 MB standard ONNX file. Six-layer RoBERTa sequence classifier. Its config supplies the label mapping; code validates it at load time. |

Alternative `BAAI/bge-small-en-v1.5` is MIT licensed but its published standard ONNX graph is 133 MB. `cross-encoder/nli-deberta-v3-small` is Apache 2.0 licensed but its standard ONNX graph is 568 MB. The selected quantized files total about 106 MB before tokenizers, runtime libraries, and process overhead. These are download sizes, **not measured resident memory**. The selected files require an x86 CPU with AVX2 support. Use `SEMANTIC_MODE=off` if the host cannot support them.

Sources: [MiniLM embedding model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), [quantized embedding file](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/blob/main/onnx/model_quint8_avx2.onnx), [BGE model](https://huggingface.co/BAAI/bge-small-en-v1.5), [NLI model and label config](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/blob/main/config.json), [quantized NLI file](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/blob/main/onnx/model_quint8_avx2.onnx), [DeBERTa ONNX file](https://huggingface.co/cross-encoder/nli-deberta-v3-small/blob/main/onnx/model.onnx).

## Deployment

From `backend/`:

```powershell
pip install -r requirements-semantic.txt
python scripts/provision_semantic_models.py
python scripts/evaluate_semantic.py
```

Provision models at build time or mount a persistent model directory. Runtime inference never downloads assets. Set `SEMANTIC_MODEL_ROOT` to the model directory. `SEMANTIC_MODE=auto` (default) runs the hybrid path when assets are present and reports a degraded result if they are not. `SEMANTIC_MODE=off` is the lightweight mode. Model IDs, retrieval `top_k`, deadlines, input limits, and NLI decision thresholds are configurable through the environment variables in `backend/.env.example`. Changing these values changes the response cache key.

`requirements-semantic.txt` adds NumPy, ONNX Runtime, and Hugging Face Tokenizers but no PyTorch. Runtime dependency download size, cold start, warm latency, and peak memory have **not been measured on the deployment host**. The evaluation script prints cold first-case latency, mean warm latency, and peak process RSS when `psutil` is available, along with labelled-case accuracy. Install `psutil` only for that optional measurement. These numbers must be collected on the actual target CPU before choosing a memory plan or latency target. No real-model benchmark was run in the Phase 2 unit test environment because the ONNX assets and runtime packages are absent there.

The service uses one process-local model instance and one CPU worker per model. Source embeddings are cached by model ID and source text. Inference requests have deadlines and bounded concurrency. A timed-out native inference may continue in its worker; the worker permit is held until it completes. Requests that arrive while that worker is busy return an incomplete semantic result instead of opening an unbounded queue.

## Live Gemini extraction diagnostic

From `backend/`, run the diagnostic only when you intend to send your local input file to Gemini:

```powershell
.\.venv\Scripts\python.exe scripts/diagnose_gemini_extraction.py --live --input-file .\my-request.txt --model gemini-3.8-flash
```

Repeat `--model` to compare model IDs available to your account. The script reports each model ID, elapsed time, success or failure category, returned input and output token counts, and whether the response parsed as `AtomicExtraction`. It prints neither the document nor API keys. A timeout records a timeout; it does not establish that a model ID is invalid. Each model choice makes one live extraction call and can incur provider charges.
