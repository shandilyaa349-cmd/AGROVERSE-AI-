# Phase 4 local embeddings

The opt-in `native` provider supports a local Sentence Transformers snapshot of
`sentence-transformers/paraphrase-multilingual-mpnet-base-v2`. It runs on CPU,
uses normalized 768-dimensional vectors, and loads local safetensors only. The
model card specifies mean pooling and a 128-token maximum. Longer chunks are
truncated by the tokenizer. Evaluate chunk size and retrieval quality on the
target corpus before adoption. This is a symmetric paraphrase model.

## Research

| Option | Assessment |
| --- | --- |
| [Multilingual MPNet](https://huggingface.co/sentence-transformers/paraphrase-multilingual-mpnet-base-v2) | Apache 2.0, 50 languages, 768 dimensions. Selected for the existing symmetric interface and `vector(768)` schema. Approximately 1.1 GB of weights. |
| [Multilingual E5 base](https://huggingface.co/intfloat/multilingual-e5-base) | MIT, 768 dimensions, 94 languages. Retrieval requires distinct query and passage prefixes. A future integration needs role-aware encoding and a separate index identity. |
| [Multilingual E5 small](https://huggingface.co/intfloat/multilingual-e5-small) | Smaller 384-dimensional vectors require a separate schema/index. |
| [Sentence Transformers runtimes](https://sbert.net/docs/sentence_transformer/usage/efficiency.html) | PyTorch CPU is implemented here. ONNX and OpenVINO are additional documented backends. Their artifacts and numerical behavior need separate validation and fingerprints. |
| [pgvector](https://github.com/pgvector/pgvector) | Existing retrieval uses cosine distance on `vector(768)` with tenant and fingerprint filters. Approximate indexes are optional and require separate recall validation. |

## Isolated setup and benchmark

Run from the repository root. Python 3.12 is used for the optional CPU runtime.
These commands create a separate environment and download public model files.
No database, paid inference, or API key is required.

```powershell
uv venv --python 3.12 tmp/phase4-venv
uv pip install --python tmp/phase4-venv/Scripts/python.exe -e backend
uv pip install --python tmp/phase4-venv/Scripts/python.exe torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
uv pip install --python tmp/phase4-venv/Scripts/python.exe sentence-transformers==3.4.1 transformers==4.48.3 numpy==1.26.4 tokenizers==0.21.0
tmp/phase4-venv/Scripts/python.exe scripts/phase4_prepare_embeddings.py tmp/phase4-model --cache-dir tmp/phase4-hf-cache
tmp/phase4-venv/Scripts/python.exe scripts/phase4_embeddings_benchmark.py tmp/phase4-model --digest-only
```

The optional Phase 5 HTTP test also uses this environment. Install its test
client packages at the versions in `backend/uv.lock` before running
`scripts/test_phase5_rag_pgvector.ps1 -RealEmbeddings`:

```powershell
uv pip install --python tmp/phase4-venv/Scripts/python.exe fastapi==0.166.0 starlette==1.10.0 httpx2==2.18.1 pytest==8.4.2
```

The preparation script pins the upstream revision and copies a standalone
snapshot. Review the source and record the printed directory digest in a trusted
manifest. The digest detects subsequent changes. It does not independently
authenticate the initial download. Use the recorded digest for the benchmark.

```powershell
tmp/phase4-venv/Scripts/python.exe scripts/phase4_embeddings_benchmark.py tmp/phase4-model --sha256 <recorded-digest>
```

The benchmark uses eight synthetic English documents and English, Spanish,
French and German queries. It reports exact cosine ranking, recall at 1
and 3, MRR and elapsed times. It does not measure PostgreSQL latency or establish
production quality. No real document content is included.

## Verification status

The focused synthetic tests passed (27) and Ruff passed with the backend
configuration. The public model snapshot was downloaded and its weights
matched the pinned upstream SHA-256. The local directory digest was
`2578089e2307ea9489d5424306c619612fee80b37c0098359780c1ab794ab0c9`.
The [standalone benchmark](evidence/phase4-embedding-benchmark.json) passed
eight synthetic queries against eight documents with recall@1 and recall@3 of
1.0 and MRR of 1.0. It used English, Spanish, French and German queries.
Under concurrent regression testing on Windows with two CPU threads, loading
took 288.78 seconds, embedding the documents took 22.03 seconds and the eight
queries took 1.61 seconds in total. The process peak working set was 983,744,512
bytes. Loading includes artifact verification. This tiny, authored benchmark
does not establish production retrieval quality or Hindi performance.
The HTTP reindex endpoint remains unverified. A disposable PostgreSQL/pgvector
SQL contract test passed with the real local embedding model.

An optional SQL contract test uses the real local model with synthetic vectors
and temporary tables in a disposable pgvector database. Set
`PHASE4_DISPOSABLE_PGVECTOR_URL` to a `postgresql+pg8000` URL for the dedicated
`phase4_embeddings_test` database on loopback port 15432. Set the native manifest
as described below, then run `python -m pytest -q backend/tests/test_phase4_pgvector_local.py`.
The test requires the `vector` extension to be installed in that disposable database.
It exercises SQL fingerprint filtering and an update, and rolls back the transaction.
It does not exercise the HTTP reindex endpoint or tenant RLS.

## Configuration and reindexing

Create an operator-owned JSON manifest outside the model directory with
`backend` set to `sentence_transformers`, `model_path` pointing to the standalone
snapshot, and `artifact_sha256` set to its recorded digest. Relative paths are
resolved from the manifest directory. Set `ASK_EMBEDDING_PROVIDER=native` and
`AGROVERSE_NATIVE_EMBEDDING_MANIFEST` to the manifest path in the isolated API
environment. Install the same runtime versions used for the benchmark. The
fingerprint includes the directory digest, runtime versions and encoding settings.
The existing GGUF manifest format remains supported separately.

Restart the API after changing the manifest or runtime. Existing document vectors
retain their old fingerprint. Reindex each authorized document using
`POST /api/ask/documents/{document_id}/reindex` under its tenant and authorized user.
Confirm the new fingerprint and successful retrieval before relying on semantic
results. Until reindexing, mismatched documents contribute keyword results only.
The reindex endpoint computes all vectors before committing the document and its
fingerprint together. Keep backups and a rollback plan for any later deployment.
No production database was accessed for this work.

Ollama embeddings fail closed when `AGROVERSE_DISABLE_OLLAMA` is `1`, `true` or
`yes`. Local native inference never falls back to Ollama or a paid provider.
The legacy Ollama fingerprint identifies the configured URL and model tag.
Keep that tag immutable while its index is in use. Reindex after any model change.
The content-addressed native path avoids reliance on mutable tags.
