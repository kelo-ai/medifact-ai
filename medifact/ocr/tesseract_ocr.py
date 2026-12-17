"""Tesseract wrapper: per-word confidence, eng+urd, raw vs processed selection."""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from medifact.config import get_settings

TESS_CONFIG = "--psm 6"


@dataclass
class OCRResult:
    text: str
    mean_confidence: float  # 0..100
    words: list[tuple[str, float]]
    variant: str = "processed"

    @property
    def char_count(self) -> int:
        return len(self.text.strip())


def _configure() -> bool:
    import pytesseract

    cmd = get_settings().tesseract_cmd
    resolved = shutil.which(cmd) or cmd
    pytesseract.pytesseract.tesseract_cmd = resolved
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _available_cached(cmd: str) -> bool:
    return _configure()


def tesseract_available() -> bool:
    return _available_cached(get_settings().tesseract_cmd)


@lru_cache(maxsize=1)
def available_langs(cmd: str) -> tuple[str, ...]:
    import pytesseract

    try:
        return tuple(pytesseract.get_languages(config=""))
    except Exception:
        return ("eng",)


def ocr_lang() -> str:
    langs = available_langs(get_settings().tesseract_cmd)
    return "eng+urd" if "urd" in langs else "eng"


def ocr_array(img: np.ndarray, variant: str = "processed", lang: str | None = None) -> OCRResult:
    import pytesseract

    if not tesseract_available():
        raise RuntimeError("Tesseract is not installed")
    lang = lang or ocr_lang()
    data = pytesseract.image_to_data(img, lang=lang, config=TESS_CONFIG, output_type=pytesseract.Output.DICT)
    words: list[tuple[str, float]] = []
    lines: dict[tuple[int, int, int], list[str]] = {}
    for i, word in enumerate(data["text"]):
        conf = float(data["conf"][i])
        if conf < 0 or not word.strip():
            continue
        words.append((word, conf))
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    mean = float(np.mean([c for _, c in words])) if words else 0.0
    return OCRResult(text=text, mean_confidence=mean, words=words, variant=f"{variant}/{lang}")


_URDU = re.compile(r"[\u0600-\u06FF]")
_LATIN = re.compile(r"[A-Za-z]")


def score(r: OCRResult) -> float:
    """Mean confidence, minus a penalty for stray Urdu glyphs inside a mostly-English document
    (the eng+urd model sometimes turns Latin digits into Urdu ones)."""
    urdu, latin = len(_URDU.findall(r.text)), len(_LATIN.findall(r.text))
    penalty = 3.0 * urdu if latin and urdu / (urdu + latin) < 0.2 else 0.0
    return r.mean_confidence - penalty


def ocr_best(img: np.ndarray) -> OCRResult:
    """OCR the raw (grayscale) and the preprocessed image and keep the higher score.

    Primary language is eng+urd. If the best read shows stray Urdu glyphs in a mostly-English document,
    eng-only passes are added and compared too."""
    from medifact.ocr.preprocess import preprocess, raw_gray

    primary = ocr_lang()
    images = [("raw", raw_gray(img))]
    try:
        images.append(("processed", preprocess(img)))
    except Exception:
        pass
    results = [ocr_array(im, name, primary) for name, im in images]
    best = max(results, key=lambda r: (round(score(r), 1), r.char_count))
    if primary != "eng" and score(best) < best.mean_confidence:  # contamination penalty applied
        results += [ocr_array(im, name, "eng") for name, im in images]
    return max(results, key=lambda r: (round(score(r), 1), r.char_count))
