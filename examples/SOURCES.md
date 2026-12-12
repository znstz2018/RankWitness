# Upstream scoring slices

The two small adapters in this directory isolate scoring operations for analysis. Both derive from Apache-2.0 projects and retain the [Apache 2.0 license](LICENSE-Apache-2.0). RankWitness is independent of these projects. The experiments use generated data only.

## FastChat

- [LMSYS FastChat, show_result.py, lines 18–36](https://github.com/lm-sys/FastChat/blob/587d5cfa1609a43d192cedb8441cac3c17db105d/fastchat/llm_judge/show_result.py#L18-L36) and [upstream license](https://github.com/lm-sys/FastChat/blob/587d5cfa1609a43d192cedb8441cac3c17db105d/LICENSE).
- [fastchat.py](fastchat.py) retains the `score != -1` filter and the final single-judge MT-Bench average over the selected rows. It replaces file loading, model selection, per-turn printing and sorting with a function argument and a return. One synthetic task represents one judgment slot. The `-1` sentinel models a missing judgment for this experiment. It does not imply any particular reason for a real missing judgment.

## MTEB

- [MTEB, _create_table.py, lines 514–527](https://github.com/embeddings-benchmark/mteb/blob/b5ae8513b93e43710c629f080e4fbce38d9ca484/mteb/benchmarks/_create_table.py#L514-L527) and [upstream license](https://github.com/embeddings-benchmark/mteb/blob/b5ae8513b93e43710c629f080e4fbce38d9ca484/LICENSE).
- [mteb.py](mteb.py) isolates the historical **Mean (Subset)** operation at line 519. It renames `model_name` to `model` and returns the score instead of building the display table. One synthetic task represents a task–subset pair. The original code builds several other metrics. This slice does not model those metrics, eligibility checks or upstream missing-data handling.

From the repository root, run `python examples/verify_sources.py` to retrieve the pinned sources, verify both SHA-256 hashes and compare the extracted assignments with the local function bodies using Python's AST. These examples do not establish that a published leaderboard has ranked any pair of real models incorrectly.
