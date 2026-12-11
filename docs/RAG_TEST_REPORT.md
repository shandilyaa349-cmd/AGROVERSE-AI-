# RAG and document report — 2026-12-12

Status: **LOCAL LEXICAL RAG IMPLEMENTED**.

The ASK document path is tenant-scoped, extracts/chunks uploaded content, ranks lexical matches, and attaches source/page metadata where available. Regression tests cover isolation, extraction/limit handling, and citation behavior.

Gap: no pgvector/embedding index was verified. The ASK document migration must be included and applied to the target database before release. Production storage and PDF dependencies remain deployment prerequisites.
