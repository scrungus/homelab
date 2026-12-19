# Private Obsidian mirror

See the personal knowledge section of ../CLAUDE.md for SSH commands.
ArgoCD watches helm/apps/knowledge.yaml on main. Both deployments use Recreate.
There are no Services or Ingresses. The index pod denies network ingress and
egress. Only loopback connects JEV to Ollaya (11435) and llama.cpp (11436).
The sync pod connects to Obsidian. The SSH account has broader cluster rights,
so the read-only mount protects normal use, not an administrator.

## Setup and recovery

Run only in an interactive SSH terminal without recording or shell tracing.
Never supply secrets as flags. Use the official [Headless instructions](https://obsidian.md/help/sync/headless).

```sh
kubectl -n knowledge exec -it deploy/obsidian -- sh /app/login
```

Choose an existing vault. Setup enforces pull-only and disables configuration
sync before releasing the sync process. Initial download precedes continuous
sync. The separate auth, vault, ready and index local-path PVCs are retained on
Argo deletion. They reside on the one k3s node. They are not backups. Protect
them as sensitive plaintext. Do not reuse the ready marker for a different
vault. The auth claim includes the decryption state.

## Index

Every 30 seconds after a completed scan, hash nonempty Markdown files outside
dot directories. Keep the database, progress, span checkpoints and all
metadata under /data on the index claim. Use exact path for edits and unique
unchanged content hashes for renames within a scan. Simultaneous rename and
edit or ambiguous duplicates may receive a new identity. Backlinks resolve
unique paths, names and aliases. Unparseable frontmatter remains raw.
Increment SCHEMA in cards.py when generation changes. The engine validates
card digests and UTF-8 spans transactionally. No relationship warm-up runs.
On failures check the count and opaque IDs in index logs. Interrupted work
resumes from committed spans on restart. Use notes status for current pass
counts, documents/minute and estimated remaining seconds.

The production adapter pins the Winnow worker after its first request
(keep_alive -1). Ollaya 0.18 retained CUDA memory after the previous
three-minute expiry. Budget about 9 GiB VRAM with both models active.

Local Qwen and Winnow share one GPU slot. Eight workers submit bounded
requests over pod loopback. Adjacent blocks within a section share one
citation up to 1600 bytes, and longer blocks split at UTF-8 boundaries.

The first successful nonempty ingestion starts benchmark.py. It compares
the branch's unmodified built-in generator, a structured control and enriched cards in isolated
temporary databases on the private claim. Up to 16 source passages are used
to generate local paraphrases, plus available aliases or headings. Measures
are expected-document shortlist recall at 8, verified hit rate at 5 and
reciprocal rank at 5. These are proxy relevance judgments. Alias and heading
search can favor the enriched pipeline. The structured control holds the Obsidian fields and
passage spans fixed, using the engine's deterministic topics and entities
and the first 16 words of each passage as labels. Generated paraphrases
may favor the model that produced them. Results are in notes benchmark.
Run a fresh comparison manually with python3 /code/benchmark.py in the index
container. Run synthetic checks there with python3 /code/verify.py.

## Build

Run bash build /path/to/jev-engine from a clean knowledge directory with
Podman and the pinned Git object locally available. The Rust build uses
Cargo.lock and the official CLI uses npm ci. Publish both images to the
internal registry and update helm/knowledge/values.yaml by digest.
Debian packages are version locked. Use a Debian archive if packages have been superseded. The build checks the release binary digest.
The separate read-only model directory on high-end-machine contains the
existing Winnow models directory and runtime extracted from winnow-art
(runtime.tar.zst then cuda-check/pack.tar.zst), plus qwen.gguf from
Qwen/Qwen2.5-3B-Instruct-GGUF, qwen2.5-3b-instruct-q4_k_m.gguf.
Verify SHA-256 before staging.

```text
9d1d13cc16437a2748e1cc7af7e98cc31a5dea23a9cd82705f374abf49d7b084  runtime.tar.zst
b0aae9ee60769d93990e42e2d06baf29d3fa13a2301604ed717240901c47302a  cuda-check/pack.tar.zst
626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d  qwen.gguf
dd4bf88aa50bebb02e7a26fbebed14682befd037e3e89789ee22b9793f82d226  models/manifests/ollaya.dev/library/winnow/e4b
```
