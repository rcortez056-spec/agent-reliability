"""schema-drift: see how the shape of a JSON payload changed between two samples."""

from .infer import infer, load_documents
from .diff import diff, summarize

__all__ = ["infer", "diff", "summarize", "load_documents"]
__version__ = "0.1.0"
