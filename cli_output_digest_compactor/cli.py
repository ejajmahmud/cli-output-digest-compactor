"""CLI entrypoint for cli-output-digest-compactor."""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .core import CompactorConfig, CompactorError, compact_tool_output


def _demo_output() -> str:
    noise = "\n".join(
        f"2026-12-27T01:02:{i:02d}Z INFO heartbeat worker_id={i} status=ok"
        for i in range(30)
    )
    return (
        "Starting integration suite...\n"
        f"{noise}\n"
        "Traceback (most recent call last):\n"
        '  File "app/db.py", line 42, in connect\n'
        "    raise ConnectionError('database unreachable on port 5432')\n"
        "ConnectionError: database unreachable on port 5432\n"
        "exit code 1\n"
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cli-output-digest-compactor",
        description="Compact oversized CLI logs, stacktraces, and JSON payloads to strict token budgets.",
    )
    parser.add_argument("--demo", action="store_true", help="Run built-in noisy traceback compaction demo")
    parser.add_argument("--input", type=str, help="Path to raw log/JSON file or JSON {output, max_tokens}")
    parser.add_argument("--max-tokens", type=int, default=160, help="Maximum compacted output tokens")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON report")
    args = parser.parse_args(argv)

    if not args.demo and not args.input:
        parser.error("Provide --input <path> or --demo")

    try:
        max_tokens = args.max_tokens
        if args.demo:
            raw_text = _demo_output()
        else:
            p = Path(args.input)
            raw = p.read_text(encoding="utf-8")
            if p.suffix.lower() == ".json":
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and "output" in parsed:
                        raw_text = str(parsed["output"])
                        max_tokens = int(parsed.get("max_tokens", max_tokens))
                    else:
                        raw_text = raw
                except json.JSONDecodeError:
                    raw_text = raw
            else:
                raw_text = raw

        report = compact_tool_output(raw_text, config=CompactorConfig(max_tokens=max_tokens))
    except (OSError, TypeError, ValueError, CompactorError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(report.compacted_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
