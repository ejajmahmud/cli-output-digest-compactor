"""Core log folding, traceback/error anchoring, deep JSON pruning, and strict token budgeting."""
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


TIMESTAMP_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
HEX_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")
NUM_RE = re.compile(r"\b\d+\b")

ERROR_LINE_RE = re.compile(
    r"(?:^|\b)(?:traceback|exception|error|fatal|panic|critical|failed|failure|assertionerror|valueerror|typeerror|keyerror|runtimeerror|exit code\s+[1-9]\d*|errno\s+\d+)\b",
    re.IGNORECASE,
)
TRACE_FRAME_RE = re.compile(r'^\s*File ".*", line \d+')
PRIORITY_JSON_KEYS = {"error", "errors", "message", "msg", "status", "code", "detail", "reason", "traceback", "failed"}


class CompactorError(ValueError):
    """Raised when compactor inputs or configuration are invalid."""


@dataclass(frozen=True)
class CompactorConfig:
    """Configuration for CLI / JSON / stacktrace output compaction."""

    max_tokens: int = 300
    chars_per_token: float = 4.0
    mode: str = "auto"  # "auto", "json", "text"
    max_json_depth: int = 4
    max_json_array_items: int = 3
    max_json_string_chars: int = 160

    def __post_init__(self) -> None:
        if self.max_tokens < 16:
            raise CompactorError("max_tokens must be at least 16.")
        if self.chars_per_token <= 0:
            raise CompactorError("chars_per_token must be positive.")
        if self.mode not in ("auto", "json", "text"):
            raise CompactorError("mode must be 'auto', 'json', or 'text'.")
        if self.max_json_depth <= 0 or self.max_json_array_items <= 0:
            raise CompactorError("JSON depth and array limits must be positive.")


@dataclass
class DigestReport:
    """Result of compacting oversized tool output."""

    detected_mode: str
    original_tokens: int
    compacted_tokens: int
    compression_ratio: float
    folded_line_groups: int
    anchor_lines_preserved: int
    compacted_text: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "detected_mode": self.detected_mode,
            "original_tokens": self.original_tokens,
            "compacted_tokens": self.compacted_tokens,
            "compression_ratio": round(self.compression_ratio, 6),
            "folded_line_groups": self.folded_line_groups,
            "anchor_lines_preserved": self.anchor_lines_preserved,
            "compacted_text": self.compacted_text,
        }


def _estimate_tokens(text: str, chars_per_token: float) -> int:
    if not text:
        return 0
    return max(1, math.ceil(len(text) / chars_per_token))


def _normalize_log_template(line: str) -> str:
    s = TIMESTAMP_RE.sub("<TS>", line.strip())
    s = UUID_RE.sub("<UUID>", s)
    s = HEX_RE.sub("<HEX>", s)
    s = NUM_RE.sub("<N>", s)
    return s


def _fold_repetitive_lines(lines: Sequence[str]) -> Tuple[List[str], int]:
    """Fold consecutive or repeated boilerplate lines sharing a normalized template."""
    if not lines:
        return [], 0

    templates = [_normalize_log_template(ln) for ln in lines]
    is_anchor = [bool(ERROR_LINE_RE.search(ln) or TRACE_FRAME_RE.match(ln)) for ln in lines]

    out: List[str] = []
    folded_groups = 0
    i = 0
    n = len(lines)
    while i < n:
        if is_anchor[i] or not lines[i].strip():
            out.append(lines[i])
            i += 1
            continue
        tpl = templates[i]
        j = i + 1
        while j < n and not is_anchor[j] and templates[j] == tpl:
            j += 1
        run_len = j - i
        if run_len >= 3:
            out.append(lines[i])
            out.append(f"... [{run_len - 1} similar lines folded: {tpl[:80]}]")
            folded_groups += 1
        else:
            for k in range(i, j):
                out.append(lines[k])
        i = j

    return out, folded_groups


def _prune_json_value(
    val: Any,
    depth: int,
    max_depth: int,
    max_array: int,
    max_str: int,
) -> Any:
    if isinstance(val, dict):
        if depth >= max_depth:
            kept_keys = [k for k in val.keys() if str(k).lower() in PRIORITY_JSON_KEYS]
            if not kept_keys:
                return f"<dict:{len(val)} keys omitted>"
            return {
                k: _prune_json_value(val[k], depth + 1, max_depth, max_array, max_str)
                for k in kept_keys
            }
        # Put priority keys first so tight budgets keep them
        ordered_keys = sorted(val.keys(), key=lambda k: (0 if str(k).lower() in PRIORITY_JSON_KEYS else 1, str(k)))
        return {
            k: _prune_json_value(val[k], depth + 1, max_depth, max_array, max_str)
            for k in ordered_keys
        }
    if isinstance(val, list):
        if depth >= max_depth:
            return f"<list:{len(val)} items omitted>"
        if len(val) > max_array:
            head_n = max(1, max_array - 1)
            head = [_prune_json_value(x, depth + 1, max_depth, max_array, max_str) for x in val[:head_n]]
            tail = _prune_json_value(val[-1], depth + 1, max_depth, max_array, max_str)
            omitted = len(val) - head_n - 1
            return head + [f"... {omitted} items omitted ..."] + [tail]
        return [_prune_json_value(x, depth + 1, max_depth, max_array, max_str) for x in val]
    if isinstance(val, str) and len(val) > max_str:
        return val[: max_str - 18] + f"... <+{len(val) - (max_str - 18)} chars>"
    return val


def _hard_trim_to_budget(text: str, max_tokens: int, chars_per_token: float) -> str:
    if _estimate_tokens(text, chars_per_token) <= max_tokens:
        return text
    max_chars = max(16, int(max_tokens * chars_per_token))
    marker = "\n... [truncated to token budget]"
    keep = max(4, max_chars - len(marker))
    return text[:keep].rstrip() + marker


def _compact_json(raw_text: str, cfg: CompactorConfig) -> Tuple[str, int]:
    parsed = json.loads(raw_text)
    anchors = 0
    if isinstance(parsed, dict):
        anchors = sum(1 for k in parsed.keys() if str(k).lower() in PRIORITY_JSON_KEYS)

    for depth in range(cfg.max_json_depth, 0, -1):
        for arr_lim in (cfg.max_json_array_items, 2, 1):
            pruned = _prune_json_value(parsed, 0, depth, arr_lim, cfg.max_json_string_chars)
            rendered = json.dumps(pruned, indent=2, ensure_ascii=False)
            if _estimate_tokens(rendered, cfg.chars_per_token) <= cfg.max_tokens:
                return rendered, anchors
            compact_rendered = json.dumps(pruned, separators=(",", ":"), ensure_ascii=False)
            if _estimate_tokens(compact_rendered, cfg.chars_per_token) <= cfg.max_tokens:
                return compact_rendered, anchors

    pruned_min = _prune_json_value(parsed, 0, 1, 1, 64)
    fallback = json.dumps(pruned_min, separators=(",", ":"), ensure_ascii=False)
    return _hard_trim_to_budget(fallback, cfg.max_tokens, cfg.chars_per_token), anchors


def _compact_text_or_traceback(raw_text: str, cfg: CompactorConfig) -> Tuple[str, int, int]:
    lines = raw_text.splitlines()
    folded_lines, folded_groups = _fold_repetitive_lines(lines)

    # Identify anchor indices (traceback headers, frames, error/exit lines)
    anchor_indices: List[int] = []
    for idx, ln in enumerate(folded_lines):
        if ERROR_LINE_RE.search(ln) or TRACE_FRAME_RE.match(ln):
            anchor_indices.append(idx)

    full_folded = "\n".join(folded_lines)
    if _estimate_tokens(full_folded, cfg.chars_per_token) <= cfg.max_tokens:
        return full_folded, folded_groups, len(anchor_indices)

    # Prioritized assembly: error anchors (plus 1 context line) + head + tail
    selected_indices: set = set()
    for idx in anchor_indices:
        selected_indices.add(idx)
        if idx + 1 < len(folded_lines) and folded_lines[idx + 1].strip():
            selected_indices.add(idx + 1)
    if folded_lines:
        selected_indices.add(0)
        selected_indices.add(len(folded_lines) - 1)

    ordered = sorted(selected_indices)
    # Greedily add anchors first, then remaining context until budget full
    picked: List[int] = []
    used_tokens = 0
    budget_reserve = 10  # room for omission markers

    # Priority 1: actual error/anchor lines
    anchor_set = set(anchor_indices)
    for idx in ordered:
        if idx in anchor_set:
            cost = _estimate_tokens(folded_lines[idx] + "\n", cfg.chars_per_token)
            if used_tokens + cost <= cfg.max_tokens - budget_reserve:
                picked.append(idx)
                used_tokens += cost

    # Priority 2: head, tail, and anchor-adjacent context
    for idx in ordered:
        if idx not in picked:
            cost = _estimate_tokens(folded_lines[idx] + "\n", cfg.chars_per_token)
            if used_tokens + cost <= cfg.max_tokens - budget_reserve:
                picked.append(idx)
                used_tokens += cost

    picked.sort()
    rendered_parts: List[str] = []
    prev_idx = -1
    for idx in picked:
        if prev_idx != -1 and idx > prev_idx + 1:
            rendered_parts.append(f"... [{idx - prev_idx - 1} lines omitted]")
        elif prev_idx == -1 and idx > 0:
            rendered_parts.append(f"... [{idx} leading lines omitted]")
        rendered_parts.append(folded_lines[idx])
        prev_idx = idx
    if picked and picked[-1] < len(folded_lines) - 1:
        rendered_parts.append(f"... [{len(folded_lines) - 1 - picked[-1]} trailing lines omitted]")

    if not rendered_parts:
        rendered = _hard_trim_to_budget(full_folded, cfg.max_tokens, cfg.chars_per_token)
    else:
        rendered = _hard_trim_to_budget("\n".join(rendered_parts), cfg.max_tokens, cfg.chars_per_token)
    return rendered, folded_groups, len([i for i in picked if i in anchor_set])


def compact_tool_output(raw_output: str, config: Optional[CompactorConfig] = None) -> DigestReport:
    """Compact an oversized CLI log, stacktrace, or JSON payload to a strict token budget."""
    if not isinstance(raw_output, str) or not raw_output.strip():
        raise CompactorError("Tool output must be a non-empty string.")
    cfg = config or CompactorConfig()
    orig_tokens = _estimate_tokens(raw_output, cfg.chars_per_token)

    detected = cfg.mode
    if detected == "auto":
        stripped = raw_output.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                json.loads(raw_output)
                detected = "json"
            except json.JSONDecodeError:
                detected = "text"
        else:
            detected = "text"

    if detected == "json":
        try:
            compacted, anchors = _compact_json(raw_output, cfg)
            folded_groups = 0
        except json.JSONDecodeError as exc:
            raise CompactorError(f"Invalid JSON input: {exc}") from exc
    else:
        compacted, folded_groups, anchors = _compact_text_or_traceback(raw_output, cfg)

    comp_tokens = _estimate_tokens(compacted, cfg.chars_per_token)
    ratio = 1.0 - (comp_tokens / orig_tokens) if orig_tokens > 0 else 0.0

    return DigestReport(
        detected_mode=detected,
        original_tokens=orig_tokens,
        compacted_tokens=comp_tokens,
        compression_ratio=max(0.0, ratio),
        folded_line_groups=folded_groups,
        anchor_lines_preserved=anchors,
        compacted_text=compacted,
    )
