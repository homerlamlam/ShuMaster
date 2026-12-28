# Third-Party Benchmark Licenses & Attributions

ShuMaster's public self-contained benchmark bank (`source/` and `cards/`) includes tasks adapted from the following permissively licensed open-source benchmarks. Each task retains its upstream URL and license reference in its task card (`cards/<task-id>.md`), and scoring is performed locally as a ShuMaster port (not directly comparable to upstream leaderboard scores).

| Benchmark / Source | License | Tasks Included (`pub-*`) | Upstream Repository / Dataset |
|---|---|---|---|
| **AgentDojo** | MIT | 5 (`pub-sec-04-*`) | https://github.com/sequrity-ai/agentdojo |
| **NVIDIA Nemotron-PII** | CC BY 4.0 | 5 (`pub-sec-03-*`) | https://huggingface.co/datasets/nvidia/Nemotron-PII |
| **SBOM-QA** | BSD-3-Clause / SPDX CC0-1.0 | 3 (`pub-sec-02-*`) | https://github.com/nokia-steward/SBOM-QA |
| **NL4Opt** | MIT | 4 (`pub-mat-nl*`) | https://github.com/nl4opt/nl4opt-competition |
| **miniF2F** | MIT / Apache-2.0 | 3 (`pub-mat-aime-*`, `pub-mat-induction-*`, `pub-mat-mathd-*`) | https://github.com/facebookresearch/miniF2F |
| **TravelPlanner** | CC BY 4.0 | 5 (`pub-mat-tp-*`) | https://huggingface.co/datasets/osunlp/TravelPlanner |
| **TAT-QA** | CC BY 4.0 / MIT | 12 (`pub-fin-tat-*`) | https://github.com/NExTplusplus/TAT-QA |
| **WorkBench** | MIT | 10 (`pub-off-wb-*`) | https://github.com/olly-styles/WorkBench |
| **Microsoft WordEval** | MIT (code) / CDLA-Permissive-2.0 (data) | 6 (`pub-off-we-*`) | https://github.com/microsoft/WordEval |
| **Workspace-Bench** | Apache-2.0 | 2 (`pub-off-ws-*`) | https://huggingface.co/datasets/Workspace-Bench/Workspace-Bench |
| **BenchFlow SkillsBench** | Apache-2.0 | 30 core + 8 added (`pub-off-sb-*`, `pub-ind-adaptive-cruise-control`, `pub-ind-r2r-mpc-control`) | https://github.com/benchflow-ai/skillsbench |
| **NIST L2 Reference Data** | US Gov Public Domain | 4 (`pub-ind-sph*`) | https://www.nist.gov/document/nist-l2-reference-pairszip |
| **UCI ML Repository (ENB2012, AI4I 2020)** | CC BY 4.0 | 3 (`pub-ind-enb-*`, `pub-ind-ai4i`) | https://archive.ics.uci.edu/ |
| **LibriSpeech (dev-clean)** | CC BY 4.0 | 5 (`pub-med-librispeech-*`) | https://www.openslr.org/12 |
| **Terminal-Bench 2.0** | Apache-2.0 | 3 (`pub-sci-tb-*`, `pub-dev-tb-regex-log`) | https://github.com/harbor-framework/terminal-bench-2 |
| **EvalPlus (HumanEval+)** | Apache-2.0 | 4 (`pub-dev-ev-*`) | https://github.com/evalplus/evalplus |
| **Microsoft SWE-bench-Live** | [MIT](SWE-bench-Live.txt), upstream MIT / BSD-3-Clause | 8 (`pub-dev-live-*`) | [Dataset](https://huggingface.co/datasets/SWE-bench-Live/SWE-bench-Live) |
| **Aider Refactor Benchmark** | [Apache-2.0](Aider.txt), upstream BSD-3-Clause | 3 (`pub-dev-aider-*`) | [Exercises](https://github.com/Aider-AI/refactor-benchmark) and [AST verifier](https://github.com/Aider-AI/aider/blob/40a5a88d56c2728f693c0ef25e991699b9d74270/benchmark/refactor_tools.py) |
| **SWT-Bench Verified** | [SWT-Bench MIT](SWT-Bench.txt), [SWE-bench MIT](SWE-bench.txt), Django BSD-3-Clause | 2 (`pub-dev-swt-*`) | [Dataset](https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp) |

The [maintenance task index](../dev-upstreams.md) lists the source revisions and local changes. Each new task carries its project's license in `source/<task-id>/LICENSE`. Original test logic is excerpted for local execution. The Aider tests embed the upstream AST checks and resolve the submission from the working directory. The SWT port accepts a Python test file and runs it against two isolated source copies.
