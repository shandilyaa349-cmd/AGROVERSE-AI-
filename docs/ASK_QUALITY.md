# ASK quality and recovery

## Evidence checks

ASK records a versioned, deterministic claim check in the job result. It matches
explicit numbered document citations or Markdown source links to retrieved excerpts.
It checks word overlap, numeric consistency and evidence age. The answer displays
a review notice when checks identify gaps. The answer feedback panel shows counts
and lets the answer owner rate or report an incorrect citation.

These checks are screening signals. They cannot establish entailment, detect every
contradiction, validate a publisher or prove a claim true. A retrieved URL is not
independent verification. Publication dates take precedence over retrieval dates
when supplied; a recent retrieval does not make old facts current. Human review
is required for ambiguous claims. Sources and uploaded text remain untrusted.

## Local evaluation

From `backend` run

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ask --baseline evaluations/ask_baseline.json --format markdown
.\.venv\Scripts\python.exe -m scripts.evaluate_ask --answers path/to/candidates.json --output path/to/report.json
```

The optional candidates file maps case IDs to objects with `answer` and
`sources` fields. A source can contain `citation_numbers`, `url`, `excerpt`,
`published_at` and `retrieved_at`. The default uses reference answers and
synthetic vectors, with no provider calls. It measures lexical and hybrid
precision at one, lexical reciprocal rank, expected text presence and citation
screening. The hybrid vectors deliberately encode the known relevant passage.
They cannot measure real embedding quality. The unknown-buyer case is an
intentional abstention and has no factual claim to cite.

## Monitoring and privacy

Platform admins can open **Admin → AI quality monitoring**. The API returns
aggregate job counts, mean execution duration, citation coverage, recorded model
attempt failures, reported tokens, recorded estimated cost, screening pass/review
counts and feedback counts. Actual billed cost is unavailable. It excludes private
questions, answers and comments. Older jobs may have no quality or provider
counters. Token counts and cost estimates are not provider invoices. Existing
usage records and configured budget limits remain authoritative for enforcement.
Feedback is private to its author and organization and does not automatically
change prompts or ranking.

## Recovery

Research jobs use leased, idempotent dispatch and bounded attempts with backoff.
Failed or cancelled jobs can be retried by their owner. Review the job status
before retrying a remote operation. Local embedding requests may retry one
transient failure within the configured time budget; external embedding calls
are not automatically retried. Keyword retrieval remains available when
semantic retrieval fails. The UI labels the fallback.

## Release criteria

- Require all organization isolation, unauthorized feedback, tool permission,
  private document deletion and approval regression tests to pass. Any failure
  blocks a release recommendation.
- Require all seven reference-answer checks to pass, zero failed security tests,
  and no more than three automatic job attempts. Verify recovery and duplicate
  submission tests before release.
- CI blocks on a decrease from the checked-in baseline. The initial thresholds
  are keyword precision at one ≥ 6/7, hybrid precision at one ≥ 7/7, keyword
  reciprocal rank ≥ 6.5/7 and at least 6/7 citation checks. The remaining case
  deliberately abstains. Investigate decreases before updating the baseline.
- Review source support, missing evidence and conflicting facts on a human
  labeled sample before claiming factual accuracy. Synthetic scores alone do
  not establish accuracy on real trade research.
- Exercise timeout, bounded retry, job recovery and idempotency tests. Confirm
  provider health and usage limits in authorized staging before a live release.
- Do not enable paid evaluation or use private customer content in fixtures.

## Local verification, 2026-12-18

- Isolated PostgreSQL suite passed 393 tests with 3 skipped.
- Frontend lint, TypeScript, two authentication tests and production build passed.
- Ruff passed. The backend type gate reported zero errors beyond its existing baseline.
- Seven synthetic reference answers matched. Keyword precision at one was 6/7
  and reciprocal rank was 6.5/7. Synthetic hybrid precision at one was 7/7.
- Six cited reference answers passed screening. The seventh intentionally
  abstained. No live model accuracy or production provider was measured.
