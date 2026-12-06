# Validation evidence

Captured 2026-12-05. These results describe local validation only; they do not
replace CI or human review.

## Superseding fine-tuning evidence (2026-12-06)

The fine-tuning status below was captured before PR #63's reviewed annotations
and before the official QLoRA run. It is historical, not the current training
status. The approved 384-record dataset, fixed 306/78 idea-level split, 78
reviewed held-out rows, completed QLoRA training, provenance checks, evaluation
metrics, and limitations are documented in
[`submission-evidence-2026-12-06.md`](./submission-evidence-2026-12-06.md).
The official run used only the training split; evaluation used the exact held-out
split. The 300/60 thresholds were not lowered.

## Retrieval measurement status (2026-12-07)

The existing 20-query synthetic benchmark still passes its implementation gate
(Recall@5 1.00, MRR@5 1.00); it is not evidence of quality on the real snapshot.
Running those synthetic labels against `eval/cards.snapshot.json` now fails
explicitly because `card_eval_async_team` is absent from that corpus, rather
than reporting a misleading zero score. The evaluator accepts explicit corpus
and query paths for a separately reviewed real-corpus set.

No source-derived retrieval review CSV or observed user-query set is present in
either checkout. The AI-assisted pilot reuses the 20 existing synthetic
fixture queries verbatim and labels the actual top-five results from the
1,500-card snapshot. The current CSV has 100 populated labels (57/42/1 for
scores 0/1/2): 42 decisions were explicitly approved by the user, while 58
remain AI-assisted and unapproved. The `Hamza Ahmad` reviewer field alone
does not establish human review. Strict validation confirms structural
completeness only; it does not verify human approval. On the combined labels,
macro Precision@5 is 0.43 and macro nDCG@5 is 0.7565; two queries have no
relevant result in their top five. These judgments use captured snapshot text;
URLs were not independently checked live, and query suitability was not
approved. Treat this as a clearly labeled pilot, not source-derived/user-query
quality evidence. Recall@5/MRR@5 are not reported: the top-five-only labels do
not establish exhaustive relevant-source ground truth. See
[`real-corpus-review-guide.md`](../eval/retrieval/real-corpus-review-guide.md)
and
[`real-corpus-review-report-template.md`](../eval/retrieval/real-corpus-review-report-template.md).

## Passed

| Check | Result |
|---|---|
| Experiment branch `experiment/official-qlora-2026-12-06`, commit `0ad4014c10b0019b0b977a2a990dbc8d4d64f720`: `python -m pytest -q` | 253 passed; one existing Starlette deprecation warning |
| Same experiment branch and commit: `python -m ruff check .` | Passed |
| Collector worktree, branch `member2/third-source-snapshot`: `python -m pytest tests\test_snapshot_collection.py -q` | 4 passed |
| Fine-tuning worktree, branch `member2/scorer-finetune`: `python -m pytest tests\test_finetune_dataset.py -q` | 12 passed |
| Scorer worktree after restoring the explicit test-fraction range guard: `python -m pytest -q` and targeted Ruff | 136 passed; Ruff passed |
| Platform worktree, branch `member2/platform`: `python -m pytest tests\test_agentops.py -q` | 9 passed |
| Platform worktree, branch `member2/platform`: `python -m pytest tests\test_platform_manifests.py -q` | 5 passed |
| Platform worktree, branch `member2/platform`: `python -m pytest tests\test_tool_fetcher.py tests\test_tool_api.py -q` and targeted Ruff | 23 passed; Ruff passed |
| Platform worktree, branch `member2/platform`: `python scripts\smoke_test.py`, rerun after containerd recovery | 10 of 10 services passed |
| Platform worktree, branch `member2/platform`: `python scripts\test_network_policy.py`, rerun after containerd recovery | Gateway HTTPS denied; tools HTTPS allowed |
| Controlled failed gateway rollout followed by `kubectl rollout undo deployment/gateway -n idea-validator --to-revision=2` | Prior image `idea-validator/gateway:local-platform-20261204` restored; gateway rollout 2/2 Ready |
| Cluster health at capture | `minikube status` reported host, kubelet, and API server Running; `/readyz` passed; `kubectl top nodes` returned CPU/memory data; gateway was 2/2 Ready |
| HPA metrics after a targeted metrics-server restart | Metrics API briefly became available; node 1701m CPU / 2225Mi memory, gateway 13%/70%, scorer 5%/70%, verdict 4%/70% |
| AgenticOps pod-replacement persistence | Built and deployed `idea-validator/agentops:member2-durable-20261205`; trace `member2-pvc-persistence-d5794a03f2ac4127883c77dd61b57b3b` replayed with the same `trace_id` after a rollout restart; `/ready` passed, the replacement pod was 1/1 Ready, and the 2 GiB `agentops-data` PVC remained Bound |
| Main-repository test suite after PR #54 merge | 155 passed; one existing Starlette deprecation warning |
| PR #40 and PR #54 | Both merged on 2026-12-05; test, Docker, and SonarCloud checks passed |
| Platform branch `member2/platform-completion`, local test and lock validation | 183 Python tests passed, targeted Ruff passed, and the hash-locked dependency dry run passed |
| PR #55 | Merged after test, all 10 Docker builds, and SonarCloud checks passed |

## Local UI demo

- Refreshed the gateway with a responsive navy/teal/blue visual theme, clearer
  section guidance, visible keyboard focus, and a welcome state for restored
  sessions. Captured `idea-generator-home.png` and
  `idea-generator-validation.png` from the local gateway using synthetic demo
  input. The validation run returned
  `INSUFFICIENT EVIDENCE` because its sample fixtures are excluded from scoring
  and no verified sources were available. These images document the UI flow;
  they are not evidence of a successful real-data evaluation or team review.

## Historical read-only status check (2026-12-05)

- A targeted metrics-server restart briefly restored the metrics API and HPA
  samples, but the service later returned to 0/1 with repeated restarts and no
  ready endpoints. Logs show `no metrics to serve` and probe timeouts; the
  Kubernetes control plane also had readiness/liveness restarts. HPA targets
  were unknown at the final 2026-12-05 check, so scale-out was unverified.
- A controlled AgenticOps rollout completed successfully. The replacement pod
  was 1/1 Ready with no restarts, and the uniquely tagged trace replayed from
  persistent storage. The previous pod had 8 historical restarts and probe
  timeouts; their cause remains undiagnosed, so monitor the replacement before
  running additional workloads.
- The final cluster check at that time could not reach Kubernetes: no kubectl
  context was set, the default localhost:8080 endpoint refused connections, and
  the `idea-validator-local` Minikube profile reported a missing SSH key. Host
  free memory was 0.65 GiB. This describes the 2026-12-05 environment only; cluster
  health, metrics-server, and HPA status were not verified after that check, and
  no restart or load test was attempted.
- The canonical collector snapshot at that capture contained 1,500 unique
  cards: 1,302 Product Hunt, 100 GitHub, and 98 Hacker News. The merged
  collector implements per-source quotas, but this snapshot remains highly
  imbalanced; a fresh balanced live collection has not been verified.

## Still blocked or unverified

- Load-induced HPA scale-out was not tested. During the 2026-12-05 checks, host
  free memory fluctuated from about 0.43 to 0.80 GiB, with 4 logical processors
  and 7.9 GiB total RAM; the Minikube node reported about 3.8 GiB total memory.
  This checkout has no `kubectl`, `minikube`, or Docker CLI, so current cluster
  health and scaling cannot be checked here. Do not run a stress test without
  adequate headroom.
- A historical 2026-12-05 run returned results for all 20 written retrieval
  queries, but their synthetic relevance IDs matched 0/20 cards in the real
  snapshot. The reported Recall@5/MRR@5 of 0.00 was not valid quality evidence;
  the evaluator now rejects that corpus/label mismatch. A separate
  AI-assisted pilot CSV now exists, but its queries remain synthetic fixture
  queries and its labels are not independent human judgments. Source-derived
  or observed user queries and any required human confirmation remain
  outstanding.
- Historical at the 2026-12-05 capture: the fine-tuning JSONL then failed
  schema validation and there were no valid human-checked examples or model
  runs. PR #63 and the 2026-12-06 official dataset verification superseded that
  state; the current QLoRA training and base-model comparison are documented in
  the submission evidence. A hosted-model comparison has not been run.
- A fresh balanced live collection has not been verified. On 2026-12-06, no
  `PRODUCTHUNT_ACCESS_TOKEN` environment variable or `.env` file was available
  in this checkout; Docker, `kubectl`, and `minikube` were also unavailable.
  The cluster Secret could not be checked. No credential was exposed and no
  collection was attempted.
- PR #53, PR #40, PR #54, and PR #55 are merged; their test, Docker, and
  SonarCloud checks passed. The PR #40 test-fraction validation fix is included
  in main.
- At the 2026-12-05 capture, the deployed tools image had an older robots
  parser that incorrectly denied Hacker News JSON paths. The current source
  and its regression test honor the live `Allow: /*.json$` rule. The refreshed
  image now serves five sampled Hacker News stories successfully. The
  replacement snapshot collection resumed
  after Product Hunt throttling (HTTP 429 after 61 pages) and completed at 1,500
  cards; it is now the canonical snapshot. Distribution is 1,302 Product Hunt,
  100 GitHub, and 98 Hacker News.
- Real workload AgenticOps telemetry remains unverified; the pod-replacement
  check used one explicitly tagged validation trace. Unit tests cover storage,
  replay, budget, metrics, and drift behavior.
- The local UI home and insufficient-evidence screenshots are captured, but the
  full submission demo evidence, signed contribution confirmation, and final
  team review remain outstanding.

## Completion-branch verification (2026-12-07)

The following checks supersede the earlier 272-test completion-worktree count.
On `completion/verified-handoff-2026-12-07`, `python -m pytest -q` passed 278
tests with two Starlette/AnyIO deprecation warnings, and `python -m ruff check .`
passed. `python -m eval.retrieval.validate_review` reported 100 completed
labels, zero pending labels, and 20 queries; this is structural validation,
not human verification of all candidates. Exactly 42 decisions are explicitly
approved, and 58 labels remain AI-assisted and unapproved.

`python -m eval.retrieval.score_review` reported mixed-label macro Precision@5
0.43 and nDCG@5 0.7565; two queries have no relevant result in their top five.
Recall@5 remains uncomputed. The 58 unapproved candidates were screened from
captured evidence; all were provisionally categorized `obvious_mismatch`, so
the ambiguous/promising human-review shortlist is empty. No provisional result
was promoted to a human decision.

The prepared training data was rechecked: 384 source records match the
combined 306/78 split exactly, with no idea leakage; the prepared test JSONL
hash remains
`0513dabc9693244ebbc42d2b82d9f8377a3333cb8d46eb024100c485e521d3be`. The
current source file's SHA-256 still differs from the historical run's recorded
source hash. Semantic record equality and the matching prepared-test hash
support the dataset-content/split claims, but do not prove byte-identical
historical source provenance. The original adapter and saved run artifacts
remain unavailable in this checkout.

The locked Python dependencies were updated to address the previous
Starlette/pytest advisories. `pip-audit` reports no known vulnerabilities and
`pip check` reports no broken requirements after updating the isolated
environment's pip to 26.3. `npm test` passed 9 tests and `npm audit` reported
zero vulnerabilities. `docker compose config --quiet` passed with a
process-only placeholder password, and all 7 Kubernetes YAML files (36
resource documents) parsed successfully. Docker image builds and live
deployment remain blocked by the unavailable Docker Linux engine; there is no
Kubernetes context, so HPA behavior and live AgenticOps were not reverified.
The hosted evaluator is implemented and tested, but a live comparison remains
blocked by absent provider configuration and the missing historical adapter.
