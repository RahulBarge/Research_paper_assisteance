# Evaluation

`datasets/golden_research.json` is a versioned synthetic corpus with 50 question/reference pairs, relevant chunk IDs, answerability labels, and 15 evidence chunks. The fixture is intentionally synthetic; it is for deterministic regression tests, not scientific benchmarking.

Run the external-service-free BM25 retrieval gate:

```powershell
$env:PYTHONPATH = "backend"
python evaluation/scripts/quality_gate.py
```

The script writes `results/ci_quality.json` and exits nonzero when Recall@6 is below `EVALUATION_RECALL_THRESHOLD` (default 0.80). GitHub Actions runs this gate with the backend suite on every push and pull request.

Run the real retrieval comparison after configuring Gemini, PostgreSQL, and Qdrant:

```powershell
python evaluation/scripts/run_retrieval_experiments.py
```

It records Recall@6, Hit@6, and MRR for vector, hybrid, and hybrid plus cross-encoder pipelines in `results/retrieval_experiments.json`.

Ragas evaluates faithfulness, answer relevancy, context relevance, and context recall, and requires `GEMINI_API_KEY` plus outbound Gemini access. Provide a JSON array with `question`, `answer`, `contexts` (array of strings), and `reference` fields:

```powershell
python evaluation/scripts/run_ragas_eval.py answers.json
```

Ragas output includes faithfulness, answer relevancy, and context recall when supported by the configured Ragas and Gemini packages. External model scores are deliberately not fabricated or run in CI.
