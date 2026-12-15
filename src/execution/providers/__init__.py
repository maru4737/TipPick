"""Provider adapters. Each adapter is explicit; no automatic fallback is provided."""

from .codex import CodexProvider
from .chat_web import ChatWebProvider
from .local import LocalProvider

__all__ = ["ChatWebProvider", "CodexProvider", "LocalProvider"]
