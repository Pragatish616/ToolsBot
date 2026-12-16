"""Knowledge (RAG): answers grounded in your project and institution documents.

Chunks the knowledge folder by heading and paragraph, embeds each chunk with
bge-m3 through Ollama and ranks by cosine similarity. If the embedding model
is unavailable it falls back to TF-IDF, so answers still have sources.
The index rebuilds itself when a file in the folder changes.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import DATA_DIR, settings
from ..llm.providers import embed

log = logging.getLogger("toolsbot.rag")
INDEX_DIR = DATA_DIR / "rag"
TEXT_EXT = {".md", ".txt", ".rst", ".csv", ".json", ".yaml", ".yml"}


@dataclass
class Hit:
    text: str
    source: str
    score: float


def _folder() -> Path:
    return Path(settings()["knowledge"]["folder"])


def _read(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
            return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001
            return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def _files() -> list[Path]:
    folder = _folder()
    if not folder.exists():
        return []
    return sorted(p for p in folder.rglob("*")
                  if p.is_file() and p != folder / "README.md"
                  and (p.suffix.lower() in TEXT_EXT or p.suffix.lower() == ".pdf"))


def _fingerprint(files: list[Path]) -> str:
    h = hashlib.sha1()
    for p in files:
        h.update(str(p).encode())
        h.update(str(p.stat().st_mtime_ns).encode())
    return h.hexdigest()


def chunk(text: str, size: int) -> list[str]:
    """Split on headings/paragraphs, keep each heading with its section."""
    blocks = re.split(r"\n\s*\n", text)
    chunks, cur, heading = [], "", ""
    for b in blocks:
        b = b.strip()
        if not b:
            continue
        if b.startswith("#"):
            heading = b.splitlines()[0].lstrip("# ").strip()
        if len(cur) + len(b) > size and cur:
            chunks.append(cur.strip())
            cur = (f"[{heading}]\n" if heading and not b.startswith("#") else "")
        cur += b + "\n\n"
    if cur.strip():
        chunks.append(cur.strip())
    return chunks


class VectorIndex:
    def __init__(self) -> None:
        self.chunks: list[dict] = []
        self.vectors: np.ndarray | None = None
        self.fp = ""
        self.mode = "empty"

    def build(self, force: bool = False) -> dict:
        files = _files()
        fp = _fingerprint(files)
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        meta_path, vec_path = INDEX_DIR / "chunks.json", INDEX_DIR / "vectors.npy"
        if not force and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            upgrade = meta.get("mode") == "tfidf" and embed(["ping"])   # embeddings came online
            if meta.get("fingerprint") == fp and not upgrade:
                self.chunks, self.fp, self.mode = meta["chunks"], fp, meta["mode"]
                self.vectors = np.load(vec_path) if vec_path.exists() else None
                return self.stats()
        size = settings()["knowledge"]["chunk_chars"]
        chunks = []
        for p in files:
            rel = str(p.relative_to(_folder()))
            for i, c in enumerate(chunk(_read(p), size)):
                chunks.append({"text": c, "source": rel, "n": i})
        vecs = embed([c["text"] for c in chunks]) if chunks else []
        if vecs:
            arr = np.asarray(vecs, dtype=np.float32)
            arr /= np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9
            np.save(vec_path, arr)
            self.vectors, self.mode = arr, "embeddings"
        else:
            self.vectors, self.mode = None, "tfidf" if chunks else "empty"
            if vec_path.exists():
                vec_path.unlink()
        self.chunks, self.fp = chunks, fp
        meta_path.write_text(json.dumps({"fingerprint": fp, "mode": self.mode, "chunks": chunks}), encoding="utf-8")
        log.info("knowledge index: %d chunks from %d files (%s)", len(chunks), len(files), self.mode)
        return self.stats()

    def stats(self) -> dict:
        return {"chunks": len(self.chunks), "files": len({c["source"] for c in self.chunks}), "mode": self.mode,
                "folder": str(_folder())}

    def search(self, query: str, k: int) -> list[Hit]:
        if _fingerprint(_files()) != self.fp:
            self.build()
        if not self.chunks:
            return []
        if self.vectors is not None:
            q = embed([query])
            if q:
                qv = np.asarray(q[0], dtype=np.float32)
                qv /= np.linalg.norm(qv) + 1e-9
                sims = self.vectors @ qv
                order = np.argsort(-sims)[:k]
                return [Hit(self.chunks[i]["text"], self.chunks[i]["source"], float(sims[i])) for i in order]
        from sklearn.feature_extraction.text import TfidfVectorizer
        texts = [c["text"] for c in self.chunks]
        vec = TfidfVectorizer(stop_words="english").fit(texts + [query])
        m = vec.transform(texts)
        sims = (m @ vec.transform([query]).T).toarray().ravel()
        order = np.argsort(-sims)[:k]
        return [Hit(self.chunks[i]["text"], self.chunks[i]["source"], float(sims[i])) for i in order if sims[i] > 0]


_index: VectorIndex | None = None


def index() -> VectorIndex:
    global _index
    if _index is None:
        _index = VectorIndex()
        _index.build()
    return _index


def search(query: str, k: int | None = None) -> list[Hit]:
    return index().search(query, k or settings()["knowledge"]["top_k"])


def format_context(hits: list[Hit], max_chars: int = 3500) -> str:
    out, used = [], 0
    for i, h in enumerate(hits, 1):
        block = f"[K{i}] (source: {h.source})\n{h.text}"
        if used + len(block) > max_chars:
            break
        out.append(block)
        used += len(block)
    return "\n\n".join(out)
