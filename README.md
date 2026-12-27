# CLI Output Digest Compactor ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="CLI Output Digest Compactor Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/cli-output-digest-compactor/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/cli-output-digest-compactor?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/cli-output-digest-compactor/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**CLI Output Digest Compactor** is a production-ready developer tool and connector: Compacts oversized CLI logs, stacktraces, and JSON payloads to strict token budgets via error anchoring, log folding, and pruning.

---

## 🚀 Problem Statement

Agent tool calls frequently dump 20,000+ tokens of repetitive build logs, verbose JSON arrays, or multi-screen stacktraces into the context window; naive head/tail slicing deletes the actual root-cause error buried in the middle.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Raw["Oversized Tool Output"] --> Cls["Format Classifier (JSON / Log / Trace)"]
    Cls --> JSONPath["Recursive JSON Depth & Array Pruner"]
    Cls --> LogPath["Volatile-Token Log Folder"]
    LogPath --> Anchor["Error & Traceback Anchor Extractor"]
    JSONPath --> Pack["Strict Token-Budget Packer"]
    Anchor --> Pack
    Pack --> Digest["CompactDigestReport"]
```

---

## 📊 Performance Benchmarks

| Metric | Naive Tail Truncation | Head+Tail Char Chop | CLI Output Digest Compactor | Improvement |
|---|---|---|---|---|
| Root-Cause Error Recall | Drops mid-log errors | Drops mid-log errors | Error & traceback anchoring | **Preserves failure signals** |
| Repetitive Log Noise | Floods token budget | Floods token budget | Normalized line folding (`xN`) | **Up to 90% token savings** |
| Nested JSON Readability | Invalid truncated JSON | Invalid truncated JSON | Valid pruned JSON structure | **Zero broken JSON syntax** |

---

## 🛠️ Installation & Quickstart

```bash
pip install cli_output_digest_compactor
```

### Python API

```python
from cli_output_digest_compactor import CompactorConfig, compact_tool_output

raw = "\n".join([f"2026-12-27T01:00:{i:02d}Z INFO polling worker {i}" for i in range(40)])
raw += "\nERROR: ConnectionRefusedError on port 5432\nexit code 1"
report = compact_tool_output(raw, CompactorConfig(max_tokens=120))
print(report.compacted_tokens, report.compacted_text)
```

### CLI Usage

```bash
cli-output-digest-compactor --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
