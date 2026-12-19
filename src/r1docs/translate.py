"""Optional Chinese -> English translation of chunks.

Only the Chinese spans of a line are translated, so code, numbers and
identifiers around them stay exactly as written:

    int mode = 0;  // 0 为阻尼模式       ->   int mode = 0;  // 0 is damping mode

Translations are cached in translations.jsonl, so re-running is cheap.
Install the backend with:  pip install "unitree-r1-docs[translate]"
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from .store import read_jsonl, write_jsonl
from .textproc import _CJK

# A span starts and ends on a Chinese character; it may contain anything
# except code-ish characters in between.
_SPAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff][^`{};=<>\n]*[\u3400-\u9fff\uf900-\ufaff。！？）」]|[\u3400-\u9fff]")

TranslateFn = Callable[[List[str]], List[str]]


def _key(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:20]


class TranslationCache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: Dict[str, str] = {r["k"]: r["en"] for r in read_jsonl(self.path)}
        self.dirty = False

    def get(self, s: str) -> Optional[str]:
        return self.data.get(_key(s))

    def put(self, s: str, en: str) -> None:
        self.data[_key(s)] = en
        self.dirty = True

    def save(self) -> None:
        if self.dirty:
            write_jsonl(self.path, ({"k": k, "en": v} for k, v in self.data.items()))
            self.dirty = False


def spans(text: str) -> List[str]:
    return [m.group(0) for m in _SPAN.finditer(text)]


def translate_chunks(chunks: Iterable[dict], fn: Optional[TranslateFn], cache: TranslationCache,
                     batch_size: int = 16, log: Callable[[str], None] = print) -> int:
    """Translate Chinese spans in-place. Returns number of chunks changed.

    With fn=None only translations already in the cache are applied.
    """
    chunks = [c for c in chunks if _CJK.search(c.get("text", "") + c.get("title", ""))]
    todo: List[str] = []
    seen = set()
    for c in (chunks if fn is not None else []):
        for field in ("text", "title", "heading"):
            for s in spans(c.get(field, "")):
                if cache.get(s) is None and s not in seen:
                    seen.add(s)
                    todo.append(s)
    if todo:
        log(f"  translating {len(todo)} Chinese passages (cached ones are skipped)")
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        for s, en in zip(batch, fn(batch)):
            cache.put(s, en.strip())
        if (i // batch_size) % 20 == 19:
            cache.save()
            log(f"    {i + len(batch)}/{len(todo)}")
    cache.save()

    changed = 0
    for c in chunks:
        for field in ("text", "title", "heading"):
            orig = c.get(field, "")
            new = _SPAN.sub(lambda m: cache.get(m.group(0)) or m.group(0), orig)
            if new != orig:
                c[field + "_orig"] = orig
                c[field] = new
        if "text_orig" in c or "title_orig" in c:
            c["translated"] = True
            c["section_path"] = [_SPAN.sub(lambda m: cache.get(m.group(0)) or m.group(0), p)
                                 for p in c.get("section_path", [])]
            changed += 1
    return changed


def marian_backend(model_name: str = "Helsinki-NLP/opus-mt-zh-en") -> TranslateFn:
    """Offline MarianMT translator. Uses the GPU when one is available."""
    try:
        import torch  # type: ignore
        from transformers import MarianMTModel, MarianTokenizer  # type: ignore
    except ImportError as e:  # pragma: no cover - depends on optional extra
        raise SystemExit(
            "Translation needs extra packages:\n"
            '  pip install "unitree-r1-docs[translate]"\n'
            f"({e})"
        )
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = MarianTokenizer.from_pretrained(model_name)
    model = MarianMTModel.from_pretrained(model_name).to(device).eval()

    def run(texts: List[str]) -> List[str]:
        with torch.no_grad():
            enc = tok(texts, return_tensors="pt", padding=True, truncation=True,
                      max_length=512).to(device)
            out = model.generate(**enc, max_new_tokens=512, num_beams=2)
        return tok.batch_decode(out, skip_special_tokens=True)

    return run
