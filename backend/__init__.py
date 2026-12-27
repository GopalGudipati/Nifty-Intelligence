"""Backend package entrypoint and layer exports (non-breaking facade)."""

from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_ROOT.parent

__all__ = ["BACKEND_ROOT", "REPO_ROOT"]
