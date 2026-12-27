"""Token-budgeted CLI log, stacktrace, and JSON tool output compactor."""
from .core import (
    CompactorConfig,
    CompactorError,
    DigestReport,
    compact_tool_output,
)

__version__ = "0.1.0"
__all__ = [
    "CompactorConfig",
    "CompactorError",
    "DigestReport",
    "compact_tool_output",
]
