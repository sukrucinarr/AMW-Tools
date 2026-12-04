"""DocPilot: End-to-End Agentic RAG Assistant over SEC 10-K Filings.

This package provides a hybrid retrieval pipeline (FAISS + BM25 + Cross-Encoder),
a LangGraph corrective RAG agent with safe AST math evaluation, and streaming
interfaces (FastAPI Server-Sent Events and Streamlit UI) for high-precision
financial analysis of corporate disclosures.
"""

__version__: str = "0.1.0"
__author__: str = "DocPilot Team"

__all__: list[str] = [
    "__version__",
    "__author__",
]
