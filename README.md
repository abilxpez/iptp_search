# IPTP Hybrid Policy Search

I built and evaluated a hybrid search engine for the Immigration Policy Tracking Project (IPTP), where a query can mix precise legal terminology with broader concepts. The engine combines BM25 keyword search with BGE embeddings and FAISS semantic search, then uses reciprocal rank fusion (RRF) to rank policies and surface the passages that support each match.

I tested whether cross-encoder reranking justified its inference cost and trained a lightweight logistic regression classifier on 300 relevance judgments across 60 queries. The classifier turns ranks and scores already available from retrieval into relevance estimates that the interface uses to group results by confidence.

I moved index loading and model warmup into a persistent search service, with per-stage timing to measure where queries spent time. In local prototype testing, search latency fell from approximately eight seconds to one second per query after warmup.

## Code Highlights

- [Hybrid retrieval and rank fusion](scripts/hybrid/search_rrf.py) combines ranked results and preserves source evidence for each policy.
- [Search service](scripts/hybrid/search_service.py) handles resource reuse, startup warmup, timing, and relevance scoring.
- [Relevance features](scripts/hybrid/logistic_regression/relevance_features.py) turns retrieval ranks, scores, and judgments into model inputs and labels.
- [Classifier cross-validation and threshold analysis](scripts/hybrid/logistic_regression/evaluate_relevance_model.py) compares feature sets and measures precision and recall on held-out queries.
- [Search ranking metrics](tests/eval_ir_metrics.py) compares ranked result lists using nDCG@5, MRR@5, Success@5, and P@5.

## Running the Prototype

The public snapshot contains the standalone backend, tests, and documentation. It omits the original policy corpus, private AWS configuration, generated chunks and indexes, labeled datasets, and trained model. You can inspect the API options without those assets:

```bash
python -m scripts.api --help
```

To try the bundled search and policy detail UI, run these commands from the repository root:

```bash
python -m pip install -r requirements.txt
python -m scripts.demo
```

Open [the local demo](http://127.0.0.1:8010/). One process serves both the UI and the API. On startup it builds temporary BM25 and FAISS indexes from four fictional policy records. The first run may download the BGE embedding model from Hugging Face. The demo leaves the optional trained relevance classifier disabled. Press Ctrl+C to stop it, or pass `--port` to use a different port.

For API-only use with your own compatible artifacts, run `python -m scripts.api` with the appropriate paths.

## How the Search Works

**Retrieval and fusion.** The original corpus pipeline turns policy titles, summaries, and extracted PDF passages into chunks. BM25 indexes exact terms, while BGE embeds each chunk into a vector that FAISS can search by similarity. Each retriever groups chunk matches by policy and retains supporting text. RRF combines the policy rankings by adding `1 / (k + rank)` for each source that retrieved the policy. This avoids comparing raw BM25 and FAISS scores on different scales. [Text preparation](docs/text_preparation.md) · [BM25](docs/bm25_doc.md) · [FAISS](docs/search_faiss.md)

**Search service.** The service loads its indexes and models at startup. A warmup query runs the semantic embedder before the first interactive request. Per-stage timings help separate embedding, retrieval, fusion, and relevance scoring costs. [Service implementation](scripts/hybrid/search_service.py)

**Relevance classification.** Logistic regression learns a weighted combination of six features: the rank and score from each of BM25, FAISS, and RRF. Graded judgments of 2 or 3 count as relevant. The model is trained offline and can assign a relevance probability at query time using features already computed by retrieval. The UI groups results at thresholds of 0.70 (high) and 0.40 (medium), with lower-scoring results available in an expandable section. [Model and feature sets](docs/relevance_filter_logistic_regression.md)

## Evaluation

### Search Ranking

The retrieval evaluator computes metrics per query and averages them over the judged set. Results from the original 15-query experiment:

| Method | nDCG@5 | MRR@5 | Success@5 | P@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0.9773 | 0.9667 | 1.0000 | 0.3733 |
| Semantic | 0.9679 | 0.9467 | 1.0000 | 0.4400 |
| RRF | 0.9740 | 0.9333 | 0.9333 | 0.3867 |
| RRF + cross-encoder | 0.9715 | 0.9000 | 0.9333 | 0.3867 |

BM25 placed the first relevant result highest on average, while semantic search returned the highest fraction of relevant results in the top five. Cross-encoder reranking added inference time without improving the measured ranking metrics over RRF on this set. [Search ranking metrics script](tests/eval_ir_metrics.py)

### Relevance Classification

Query-grouped cross-validation kept all candidates for a query in the same fold. At the 0.40 threshold, the retrieval-only classifier retained 87 of 103 relevant results (84.5% recall) with 52.7% precision. At 0.70, 47 of 61 results in the high-confidence band were relevant (77.0% precision). These results motivated a tiered interface that surfaces the strongest matches first and keeps broader coverage available. [Classifier cross-validation and threshold analysis script](scripts/hybrid/logistic_regression/evaluate_relevance_model.py)

## Reproducing the Research

The bundled demo exercises indexing, retrieval, and the UI with fictional records. Reproducing the reported metrics requires the original corpus and judgments. The AWS ingestion commands require authorized access to source exports and documents. Index builders can use compatible chunks from another corpus, and the evaluation and training commands accept compatible judged CSVs.

See the [retrieval design and commands](docs/retrieval_design_doc.md), [relevance training and evaluation commands](docs/relevance_filter_logistic_regression.md), and [test notes](docs/tests.md).

For a more in-depth explanation of the pipeline, design choices, and evaluation, see the [complete original README](docs/full-readme.md).
