"""Notebook 21: evaluate frozen movie and TV decisions on reserved feedback.

Writes a fingerprinted selection plan before opening either reserved partition.
Uses frozen training profiles and training-only fitted bases throughout. Never
chooses models or parameters using the resulting test scores.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from scipy import sparse
from threadpoolctl import threadpool_limits

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.export_web_model import read_features, score_ratings
from scripts.export_tv_web_model import portable_scores_batch
from scripts.filmaffinity_experiment import ranked_indices, ranking_metrics, sha256_file, write_json
from scripts.filmaffinity_separate_rankers import _load_data
from scripts.filmaffinity_tv_upgrade import fit_ease, weighted_profile, signal_features, _frozen_scores

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path("data/processed/notebook21_final_test")
MOVIE_SPLIT = Path("data/processed/per_user_chronological_60_20_20_v1")


def freeze_plan(path, plan):
    """Allow exact replays; prohibit changing a selection after test disclosure."""
    path = Path(path)
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != plan:
            raise ValueError("Final test plan already frozen. Do not retune against disclosed test results.")
    else:
        write_json(path, plan)


def _selected_tv_scores(bundle, frozen, batch, columns, seen):
    model, name = bundle["model"], bundle["selected_app_compatible"]["model"]
    popularity = model["popularity"][columns]
    tv_likes = model["likes"][:, columns]
    if name.startswith("EASE series reg="):
        reg = float(name.split("=")[-1])
        scores = tv_likes[batch] @ bundle["ease_coefficients"][reg]
    elif name == "Learned percentile blend":
        units = model["catalog"].unit.to_numpy()
        profile = weighted_profile(model["likes"][batch], units, 0.)
        history = np.asarray(tv_likes[batch].sum(axis=1)).ravel()
        features = signal_features(model, profile, columns, seen, history)
        learner = bundle["learner"]
        scores = features @ learner.coef_[0] + learner.intercept_[0]
    elif name.startswith("Softer CF exponent="):
        exponent = float(name.split("=")[-1])
        basis = tv_likes.T.multiply(1 / np.maximum(popularity, 1)[:, None] ** exponent).tocsr()
        scores = (tv_likes[batch] @ basis @ basis.T).toarray()
    elif name == "Popularity":
        scores = np.broadcast_to(popularity, seen.shape).copy()
    elif name == "Frozen series-only 25/75 (app input)":
        scores = _frozen_scores(frozen, batch, 0.)
    else:
        raise ValueError(f"Unsupported frozen app-compatible TV selection: {name}")
    scores = np.asarray(scores, dtype=float).copy()
    empty = np.asarray(tv_likes[batch].sum(axis=1)).ravel() == 0
    scores[empty] = popularity
    scores[seen] = -np.inf
    return scores


def _metrics(records, dataset, name, user, recs, targets):
    metrics = ranking_metrics(recs, targets)
    records.append({"dataset": dataset, "model": name, "user_id": user,
                    "recall_at_10": metrics["recall"], "ndcg_at_10": metrics["ndcg"],
                    "hits": metrics["hits"], "positives": len(targets)})


def _movie_evaluation(root, metadata, features, split):
    directory = root / MOVIE_SPLIT
    train = pd.read_csv(directory / "train_ratings.csv")
    test_path = directory / "test_ratings.csv"
    if sha256_file(test_path) != split["files"][test_path.name]["sha256"]:
        raise ValueError("Reserved MovieLens partition differs from its frozen split.")
    test = pd.read_csv(test_path)
    overlay = json.loads((root / "web/public/catalog/movie-unit-exclusions.json").read_text(encoding="utf-8"))
    excluded = {row["movieId"] for row in overlay["excludedItems"]}
    # Remove confirmed nonmovie labels uniformly, retain unavailable valid titles.
    targets = test.loc[(test.rating >= 4) & ~test.movieId.isin(excluded)].groupby("userId").movieId.agg(set).to_dict()
    ids = np.array([item["movieId"] for item in metadata["movies"]])
    counts = np.array([item["popularity"] for item in metadata["movies"]])
    quality = np.array([item["imdbAdjustment"] for item in metadata["movies"]])
    candidates = ~np.isin(ids, list(excluded))
    users = sorted(train.userId.unique())
    uindex, iindex = pd.Index(users), pd.Index(ids)
    positive = train.loc[train.rating >= 4]
    likes = sparse.csr_matrix((np.ones(len(positive)), (uindex.get_indexer(positive.userId), iindex.get_indexer(positive.movieId))), shape=(len(users), len(ids)))
    print(f"Final movie benchmark: fitting prespecified EASE reg=50 over {len(ids):,} frozen training titles...", flush=True)
    ease = fit_ease(likes, 50.)
    predictions = likes @ ease
    records = []
    for row, user in enumerate(users):
        if user not in targets:
            continue
        past = train.loc[train.userId == user]
        ratings = [{"movieId": int(event.movieId), "rating": float(event.rating)} for event in past.itertuples()]
        scores, seen, empty = score_ratings(metadata, features, ratings)
        if empty:
            # Exact shipped fallback: popularity, quality, then movie ID.
            allowed = np.flatnonzero(candidates & ~seen)
            selected = allowed[np.lexsort((ids[allowed], -quality[allowed], -counts[allowed]))[:10]]
        else:
            scores[seen] = -np.inf
            selected = ranked_indices(scores, candidates, counts, ids)
        _metrics(records, "MovieLens", "Shipped movie hybrid", int(user), ids[selected].tolist(), targets[user])
        scores = predictions[row].copy()
        if empty:
            scores = counts.astype(float)
        scores[seen] = -np.inf
        selected = ranked_indices(scores, candidates, counts, ids)
        _metrics(records, "MovieLens", "EASE reg=50 (frozen validation choice)", int(user), ids[selected].tolist(), targets[user])
    return records


def _tv_evaluation(root, frozen, bundle, metadata, features):
    model = bundle["model"]
    columns = np.flatnonzero(model["catalog"].unit.to_numpy() == "whole_series")
    ids = np.asarray(model["item_ids"])[columns]
    counts = model["popularity"][columns]
    split = json.loads((root / "data/processed/notebook17_filmaffinity/split_manifest.json").read_text(encoding="utf-8"))
    path = root / "data/processed/notebook17_filmaffinity/reserved_test.csv"
    if sha256_file(path) != split["files"][path.name]:
        raise ValueError("Reserved FilmAffinity partition differs from its frozen split.")
    units = pd.read_csv(root / "data/processed/notebook16_dataset_audit/filmaffinity_catalog_units.csv", usecols=["item_id", "unit"])
    test = pd.read_csv(path).merge(units, on="item_id", validate="many_to_one")
    excluded = set(frozen["excluded_item_ids"])
    targets = test.loc[(test.unit == "whole_series") & (test.rating >= 8) & ~test.item_id.isin(excluded)].groupby("user_id").item_id.agg(set).to_dict()
    users = frozen["user_ids"]
    rows = [i for i, user in enumerate(users) if user in targets]
    public_ids = np.array([item["sourceId"] for item in metadata["items"]])
    public_candidates = np.array([item["candidate"] for item in metadata["items"]])
    np.testing.assert_array_equal(ids, public_ids[public_candidates])
    # Public frozen model rows match the regenerated original training namespace.
    np.testing.assert_array_equal(public_ids, frozen["item_ids"])
    records = []
    for start in range(0, len(rows), 64):
        batch = rows[start:start + 64]
        profile = weighted_profile(frozen["likes"][batch], frozen["catalog"].unit.to_numpy(), 0.)
        seen_full = frozen["seen"][batch].toarray().astype(bool)
        seen_full[:, frozen["catalog"].unit.to_numpy() == "movie"] = False
        shipped, public_columns = portable_scores_batch(metadata, features, profile, seen_full)
        np.testing.assert_array_equal(ids, public_ids[public_columns])
        seen = model["seen"][batch][:, columns].toarray().astype(bool)
        selected_scores = _selected_tv_scores(bundle, frozen, batch, columns, seen)
        for name, scores in (("Shipped TV 25/75 (series-only app input)", shipped),
                             ("Selected TV: " + bundle["selected_app_compatible"]["model"], selected_scores)):
            for local, row in enumerate(batch):
                selected = ranked_indices(scores[local], np.ones(len(ids), bool), counts, ids)
                _metrics(records, "FilmAffinity", name, users[row], ids[selected].tolist(), targets[users[row]])
        print(f"Final TV benchmark: {start + len(batch):,}/{len(rows):,} users.", flush=True)
    return records


def run_evaluation(root=ROOT):
    root = Path(root).resolve()
    output = root / OUTPUT
    output.mkdir(parents=True, exist_ok=True)
    upgrade = root / "data/processed/notebook20_tv_upgrades"
    report20 = json.loads((upgrade / "experiment_report.json").read_text(encoding="utf-8"))
    split = json.loads((root / MOVIE_SPLIT / "split_manifest.json").read_text(encoding="utf-8"))
    inputs = [upgrade / "experiment_report.json", upgrade / "experimental_models.joblib",
              root / MOVIE_SPLIT / "train_ratings.csv", root / MOVIE_SPLIT / "split_manifest.json",
              root / "web/public/catalog/movie-unit-exclusions.json"]
    for directory in (root / "web/public/model", root / "web/public/tv-model"):
        inputs.extend(sorted(directory.glob("*.bin")))
        inputs.append(directory / "metadata.json")
    plan = {"experiment": "notebook21_final_frozen_evaluation", "movie_ease_regularization": 50.,
            "tv_choice": report20["selected_app_compatible"],
            "profiles": "Frozen training interactions only; no validation/test profile updates, no refitting using either holdout.",
            "candidates": "Shipped eligible catalogs; metadata-only unit exclusions applied to both models and targets. Unavailable valid positives retained.",
            "selection": "All choices fixed using earlier validation evidence before opening reserved feedback; never tune after this report.",
            "movie_test_history": "MovieLens test partition was previously disclosed for notebook07; this is a frozen follow-up comparison, not a pristine untouched holdout for the whole project.",
            "tv_test_history": "First reserved FilmAffinity evaluation in this repository.",
            "input_sha256": {str(path.relative_to(root)): sha256_file(path) for path in inputs},
            "runner_sha256": sha256_file(__file__)}
    freeze_plan(output / "study_plan.json", plan)
    # An existing complete result is displayed without inspecting test again.
    report_path = output / "experiment_report.json"
    if report_path.exists():
        return json.loads(report_path.read_text(encoding="utf-8"))
    frozen, _, _, _, _, _, _, _, _, _ = _load_data(root)
    bundle = joblib.load(upgrade / "experimental_models.joblib")
    if bundle["selected_app_compatible"] != plan["tv_choice"]:
        raise ValueError("Persisted experimental model differs from frozen selection.")
    movie_dir, tv_dir = root / "web/public/model", root / "web/public/tv-model"
    movie_metadata = json.loads((movie_dir / "metadata.json").read_text(encoding="utf-8"))
    tv_metadata = json.loads((tv_dir / "metadata.json").read_text(encoding="utf-8"))
    movie_features, tv_features = read_features(movie_dir, movie_metadata), read_features(tv_dir, tv_metadata)
    if sha256_file(root / MOVIE_SPLIT / "train_ratings.csv") != split["files"]["train_ratings.csv"]["sha256"]:
        raise ValueError("MovieLens training partition differs from its frozen split.")
    with threadpool_limits(limits=2):
        records = _movie_evaluation(root, movie_metadata, movie_features, split)
        records.extend(_tv_evaluation(root, frozen, bundle, tv_metadata, tv_features))
    per_user = pd.DataFrame(records)
    summary = per_user.groupby(["dataset", "model"], sort=False).agg(users=("user_id", "size"), recall_at_10=("recall_at_10", "mean"), ndcg_at_10=("ndcg_at_10", "mean")).reset_index()
    intervals = []
    for dataset, frame in per_user.groupby("dataset", sort=False):
        names = frame.model.unique()
        control = frame.loc[frame.model == names[0]].set_index("user_id").recall_at_10
        current = frame.loc[frame.model == names[1]].set_index("user_id").recall_at_10.reindex(control.index)
        delta = (current - control).to_numpy()
        random = np.random.default_rng(210)
        boot = [random.choice(delta, len(delta), replace=True).mean() for _ in range(4000)]
        low, high = np.quantile(boot, [.025, .975])
        intervals.append({"dataset": dataset, "model": names[1], "control": names[0], "mean_recall_difference": float(delta.mean()), "lower_95": float(low), "upper_95": float(high)})
    per_user.to_csv(output / "per_user.csv", index=False)
    summary.to_csv(output / "summary.csv", index=False)
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "plan": plan,
              "summary": summary.to_dict("records"), "paired_intervals": intervals,
              "test_feedback_evaluated": True, "parameters_changed_after_test": False,
              "app_artifacts_changed": False,
              "limitations": [plan["movie_test_history"], "Retrospective review-selected TV feedback, current metadata and provisional unit labels remain.",
                              "Training profiles intentionally stay fixed; these numbers do not evaluate live account updates, favorites or group lists.",
                              "Different datasets/cohorts: movie and TV absolute scores are not directly comparable."],
              "files": {name: sha256_file(output / name) for name in ("study_plan.json", "per_user.csv", "summary.csv")}}
    write_json(report_path, report)
    return report


if __name__ == "__main__":
    result = run_evaluation()
    print(pd.DataFrame(result["summary"]).to_string(index=False))
