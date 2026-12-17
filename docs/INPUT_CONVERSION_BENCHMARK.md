# Conversion hardening benchmark record

Executed 2026-12-17 from `backend` with `scripts/benchmark_conversion.py --repeats 2`, Python 3.14.3 on Windows 10 (64-bit), Intel64 Family 6 Model 142 Stepping 9. These are local development measurements, not Render capacity claims. Latencies are seconds; peak memory is Python allocation peak.

| workload | run 1 | run 2 |
| --- | ---: | ---: |
| text | 0.00494 | 0.00141 |
| CSV | 0.00098 | 0.00100 |
| PDF, 1 page | 0.02003 | 0.01531 |
| PDF, 5 pages | 0.05355 | 0.04813 |
| PDF, 10 pages | 0.10804 | 0.08742 |

PDF latency increased with page count in this run. Audio 1/5/10 second latency, real-time factor, Whisper cold start, Whisper warm start, and process-memory samples were **unexecuted** because `faster-whisper` is not installed in the current environment. OCR and LibreOffice were not benchmarked. These measurements must be rerun on the target deployment class before sizing resources; Python allocation peak is not total process resident memory.
