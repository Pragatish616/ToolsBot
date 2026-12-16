"""Task detector: decides whether a Slack message is a task, and which kind.

Two classic models are trained and compared (TF-IDF + Logistic Regression,
TF-IDF + Naive Bayes); the better one on the hand-written held-out set is
saved. An optional zero-shot LLM baseline can be scored on the same set.
"""
from __future__ import annotations

import json
import time
from functools import lru_cache

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline

from ..config import DATA_DIR
from .dataset import HELDOUT, INTENTS, generate

MODEL_PATH = DATA_DIR / "detector.joblib"
REPORT_PATH = DATA_DIR / "detector_report.json"


def _features() -> FeatureUnion:
    return FeatureUnion([
        ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, lowercase=True)),
        ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, lowercase=True)),
    ])


def candidates() -> dict[str, Pipeline]:
    return {
        "tfidf_logreg": Pipeline([("feat", _features()),
                                  ("clf", LogisticRegression(max_iter=3000, alpha=0.125, class_weight="balanced"))]),
        "tfidf_naive_bayes": Pipeline([("feat", _features()), ("clf", ComplementNB(alpha=0.3))]),
    }


def _scores(y_true, y_pred) -> dict:
    return {
        "accuracy": round(accuracy_score(y_true, y_pred), 4),
        "macro_f1": round(f1_score(y_true, y_pred, average="macro", zero_division=0), 4),
        "per_class": classification_report(y_true, y_pred, labels=INTENTS, output_dict=True, zero_division=0),
    }


def train(with_llm_baseline: bool = False, verbose: bool = True) -> dict:
    rows = generate()
    X, y = [r[0] for r in rows], [r[1] for r in rows]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    hx, hy = [r[0] for r in HELDOUT], [r[1] for r in HELDOUT]

    report: dict = {"trained_at": time.strftime("%Y-%m-%d %H:%M"), "train_size": len(Xtr),
                    "split_test_size": len(Xte), "heldout_size": len(hx), "models": {}}
    best_name, best_f1, best_model = "", -1.0, None
    for name, pipe in candidates().items():
        pipe.fit(Xtr, ytr)
        split = _scores(yte, pipe.predict(Xte))
        held = _scores(hy, pipe.predict(hx))
        report["models"][name] = {"split": {k: split[k] for k in ("accuracy", "macro_f1")},
                                  "heldout": {k: held[k] for k in ("accuracy", "macro_f1")},
                                  "heldout_per_class": {c: {m: round(v, 3) for m, v in held["per_class"][c].items()}
                                                        for c in INTENTS}}
        if held["macro_f1"] > best_f1:
            best_name, best_f1, best_model = name, held["macro_f1"], pipe
        if verbose:
            print(f"{name:20s} split macro-F1={split['macro_f1']:.3f}  held-out macro-F1={held['macro_f1']:.3f}"
                  f"  held-out acc={held['accuracy']:.3f}")

    # Refit the winner on all generated data, keep held-out untouched.
    final = candidates()[best_name]
    final.fit(X, y)
    joblib.dump(final, MODEL_PATH)
    report["selected"] = best_name

    if with_llm_baseline:
        report["models"]["llm_zero_shot"] = llm_baseline(hx, hy, verbose)

    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    predict.cache_clear()
    _load.cache_clear()
    if verbose:
        print(f"selected: {best_name}  ->  {MODEL_PATH}")
    return report


def llm_baseline(hx: list[str], hy: list[str], verbose: bool = True) -> dict:
    from ..llm.providers import complete

    schema = {"type": "object", "properties": {"intent": {"type": "string", "enum": INTENTS}},
              "required": ["intent"], "additionalProperties": False}
    preds, t0 = [], time.time()
    for text in hx:
        try:
            out = complete(f"Classify this Slack message into one intent.\nIntents: {', '.join(INTENTS)}\n"
                           f"Message: {text}", schema=schema, max_tokens=50)
            preds.append(out.get("intent", "chat"))
        except Exception:  # noqa: BLE001
            preds.append("chat")
    s = _scores(hy, preds)
    res = {"heldout": {k: s[k] for k in ("accuracy", "macro_f1")},
           "seconds_per_message": round((time.time() - t0) / max(1, len(hx)), 2)}
    if verbose:
        print(f"{'llm_zero_shot':20s} held-out macro-F1={s['macro_f1']:.3f}  "
              f"({res['seconds_per_message']}s per message)")
    return res


@lru_cache(maxsize=1)
def _load():
    if not MODEL_PATH.exists():
        train(verbose=False)
    return joblib.load(MODEL_PATH)


@lru_cache(maxsize=512)
def predict(text: str) -> tuple[str, float]:
    model = _load()
    proba = model.predict_proba([text])[0]
    idx = int(proba.argmax())
    return str(model.classes_[idx]), float(proba[idx])
