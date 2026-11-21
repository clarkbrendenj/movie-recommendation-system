"""Notebook 20: train-only TV model upgrades with fixed validation cohorts.

Compares the shipped policy, app-compatible series-only profiles, EASE,
popularity-preserving CF and a small learned blend. Learned weights use an
inner chronological split of training feedback; validation never fits them.
Run notebooks 16--19 first. No app artifacts or reserved feedback are changed.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import joblib
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.linalg import cho_factor, cho_solve
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.filmaffinity_domain_models import fit_training_basis
from scripts.filmaffinity_experiment import (
    blend_scores, component_scores, ranked_indices, ranking_metrics,
    sha256_file, write_json,
)
from scripts.filmaffinity_ranking_policy import tv_history_bin
from scripts.filmaffinity_separate_rankers import blend_personal_popularity, _load_data

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path("data/processed/notebook20_tv_upgrades")
FEATURES = ("cf_percentile", "synopsis_percentile", "genre_percentile",
            "cast_percentile", "quality_percentile", "log_popularity_percentile",
            "cf_x_history", "popularity_x_history")
EASE_REGULARIZATION = (10., 50., 100., 500.)


def inner_chronological_split(training, fraction=.8):
    """Hold out complete final review days, determined without looking at scores."""
    if not 0 < fraction < 1:
        raise ValueError("Inner training fraction must be strictly between zero and one.")
    frame = training.copy()
    frame["rated_at"] = pd.to_datetime(frame.rated_at, utc=True).dt.normalize()
    fit, labels = [], []
    for _, group in frame.sort_values(["user_id", "rated_at", "item_id"]).groupby("user_id", sort=True):
        counts = group.groupby("rated_at", sort=True).size().cumsum()
        if len(counts) < 2:
            fit.append(group)
            continue
        boundary = counts.index[int(np.argmin(np.abs(counts.iloc[:-1].to_numpy() - fraction * len(group))))]
        fit.append(group.loc[group.rated_at <= boundary])
        labels.append(group.loc[group.rated_at > boundary])
    if not labels:
        raise ValueError("At least one user needs two distinct training review dates.")
    return pd.concat(fit, ignore_index=True), pd.concat(labels, ignore_index=True)


def fit_ease(likes, regularization):
    """Closed-form EASE with zero self coefficients and an SPD linear solve."""
    if not sparse.issparse(likes) or not np.isfinite(regularization) or regularization <= 0:
        raise ValueError("EASE requires a sparse interaction matrix and positive regularization.")
    if not np.isfinite(likes.data).all() or (likes.data < 0).any():
        raise ValueError("EASE interactions must be finite and nonnegative.")
    gram = (likes.T @ likes).toarray().astype(np.float64)
    gram.flat[::len(gram) + 1] += regularization
    inverse = cho_solve(cho_factor(gram, lower=True), np.eye(len(gram)), check_finite=False)
    coefficients = -inverse / np.diag(inverse)[None, :]
    np.fill_diagonal(coefficients, 0.)
    return coefficients


def weighted_profile(likes, units, movie_weight):
    if not np.isfinite(movie_weight) or not 0 <= movie_weight <= 1:
        raise ValueError("Cross-domain weight must be between zero and one.")
    if likes.shape[1] != len(units):
        raise ValueError("Profile and unit columns must align.")
    weights = np.where(np.asarray(units) == "whole_series", 1., movie_weight)
    result = likes.multiply(weights).tocsr()
    result.eliminate_zeros()
    return result


def percentile_rows(values, seen):
    """Tie-aware percentiles over unseen items, leaving excluded items at zero."""
    values, seen = np.asarray(values), np.asarray(seen, dtype=bool)
    if values.shape != seen.shape or values.ndim != 2 or not np.isfinite(values[~seen]).all():
        raise ValueError("Finite scores and an aligned seen mask are required.")
    result = np.zeros_like(values, dtype=np.float32)
    for row in range(len(values)):
        available = ~seen[row]
        count = int(available.sum())
        if count:
            ranks = rankdata(values[row, available], method="average")
            result[row, available] = (ranks - 1) / max(count - 1, 1)
    return result


def signal_features(model, profile, columns, seen, history):
    parts = []
    for name in ("cf", "synopsis", "genres", "cast"):
        basis = model["features"][name]
        preferences = (profile @ basis).tocsr()
        if name != "cf":
            preferences = normalize(preferences)
        score = (preferences @ basis[columns].T).toarray()
        parts.append(percentile_rows(score, seen))
    shape = seen.shape
    parts.append(percentile_rows(np.broadcast_to(model["quality"][columns], shape), seen))
    parts.append(percentile_rows(np.broadcast_to(np.log1p(model["popularity"][columns]), shape), seen))
    strength = np.minimum(np.log1p(np.asarray(history)) / np.log(6), 1.)[:, None]
    parts.extend((parts[0] * strength, parts[5] * strength))
    return np.stack(parts, axis=-1)


def fit_learned_blend(training, catalog, users):
    early, future = inner_chronological_split(training)
    inner_catalog = catalog.loc[catalog.item_id.isin(early.item_id)].reset_index(drop=True)
    model = fit_training_basis(early, inner_catalog, users)
    units = model["catalog"].unit.to_numpy()
    columns = np.flatnonzero(units == "whole_series")
    ids = np.asarray(model["item_ids"])[columns]
    user_index = {user: i for i, user in enumerate(users)}
    item_index = {item: i for i, item in enumerate(ids)}
    labels = future.loc[future.item_id.isin(item_index)].copy()
    labels["row"] = labels.user_id.map(user_index)
    labels["column"] = labels.item_id.map(item_index)
    histories = np.asarray(model["likes"][:, columns].sum(axis=1)).ravel()
    inputs, outputs = [], []
    for start in range(0, len(users), 128):
        batch = np.arange(start, min(start + 128, len(users)))
        current = labels.loc[labels.row.isin(batch)]
        if current.empty:
            continue
        profile = weighted_profile(model["likes"][batch], units, 0.)
        seen = model["seen"][batch][:, columns].toarray().astype(bool)
        features = signal_features(model, profile, columns, seen, histories[batch])
        local = current.row.to_numpy(dtype=int) - start
        cols = current.column.to_numpy(dtype=int)
        if seen[local, cols].any():
            raise AssertionError("Inner future labels must be unseen in earlier training.")
        inputs.append(features[local, cols])
        outputs.append((current.rating.to_numpy() >= 8).astype(int))
    x, y = np.concatenate(inputs), np.concatenate(outputs)
    if len(np.unique(y)) != 2:
        raise ValueError("The inner TV observations require both positive and lower ratings.")
    learner = LogisticRegression(C=1., class_weight="balanced", max_iter=2000, random_state=42)
    learner.fit(x, y)
    return learner, {
        "inner_early_rows": len(early), "inner_future_rows": len(future),
        "observed_series_labels": len(y), "positive_labels": int(y.sum()),
        "features": list(FEATURES), "coefficients": learner.coef_[0].tolist(),
        "intercept": float(learner.intercept_[0]),
        "method": "Last approximately 20% of complete training review days; all feature/prior fitting on earlier training only. Fixed C=1; observed later scores >=8 are positives, lower observed scores are negatives; no unobserved negative sampling.",
        "limitation": "Conditional on reviewed titles, not an exposure/propensity or causal preference model.",
    }


def _max_scale(values, seen):
    current = np.where(seen, 0., values)
    maximum = current.max(axis=1, keepdims=True, initial=0.)
    return np.divide(current, maximum, out=np.zeros_like(current), where=maximum > 0)


def _frozen_scores(frozen, batch, movie_weight):
    units = frozen["catalog"].unit.to_numpy()
    columns = np.flatnonzero((units == "whole_series") & frozen["eligible_mask"])
    profile = weighted_profile(frozen["likes"][batch], units, movie_weight)
    seen_full = frozen["seen"][batch].toarray().astype(bool)
    if movie_weight == 0:
        # The deployed app cannot supply FilmAffinity movie interactions. Its
        # hidden movie-context rows remain unseen during full-catalog scaling.
        seen_full[:, units == "movie"] = False
    empty = np.asarray(profile.sum(axis=1)).ravel() == 0
    components = component_scores(frozen, profile, seen_full)
    personal = blend_scores(frozen, components, frozen["best_personalized_variant"], seen_full, empty)
    return blend_personal_popularity(personal[:, columns], frozen["popularity"][columns], seen_full[:, columns], .25, empty)


def _summarize(per_user, predictions, ids, popularity):
    popular_ids = set(ids[np.lexsort((ids, -popularity))[:100]])
    rows = []
    for model, frame in per_user.groupby("model", sort=False):
        recommended = [item for values in predictions[model].values() for item in values]
        personalized = frame.loc[frame.tv_likes > 0]
        rows.append({"model": model, "users": len(frame),
                     "recall_at_10": float(frame.recall_at_10.mean()),
                     "ndcg_at_10": float(frame.ndcg_at_10.mean()),
                     "personalized_users": len(personalized),
                     "personalized_recall_at_10": float(personalized.recall_at_10.mean()),
                     "personalized_ndcg_at_10": float(personalized.ndcg_at_10.mean()),
                     "catalog_coverage": len(set(recommended)) / len(ids),
                     "distinct_recommended_titles": len(set(recommended)),
                     "share_outside_top100": float(np.mean([item not in popular_ids for item in recommended])),
                     "inverse_log_popularity_recall": float(frame.inverse_log_popularity_recall.mean())})
    return pd.DataFrame(rows)


def paired_interval(per_user, model, control, bootstrap=4000):
    left = per_user.loc[per_user.model == model].set_index("user_id").recall_at_10
    right = per_user.loc[per_user.model == control].set_index("user_id").recall_at_10.reindex(left.index)
    delta = (left - right).to_numpy()
    if not np.isfinite(delta).all():
        raise ValueError("Paired model cohorts differ.")
    random = np.random.default_rng(200)
    means = np.array([random.choice(delta, len(delta), replace=True).mean() for _ in range(bootstrap)])
    lower, upper = np.quantile(means, [.025, .975])
    return {"model": model, "control": control, "mean_recall_difference": float(delta.mean()),
            "lower_95": float(lower), "upper_95": float(upper), "users": len(delta)}


def run_experiment(root=ROOT):
    root, started = Path(root).resolve(), time.perf_counter()
    output = root / OUTPUT
    output.mkdir(parents=True, exist_ok=True)
    frozen, training, catalog, validation, _, _, protected, _, _, corrections = _load_data(root)
    variants = ["Frozen shared 25/75 (published benchmark)", "Frozen series-only 25/75 (app input)", "Popularity"]
    variants += [f"EASE series reg={reg:g}" for reg in EASE_REGULARIZATION]
    variants += [f"Softer CF exponent={exponent:g}" for exponent in (0., .25)]
    variants += ["Learned percentile blend"]
    variants += [f"Cross-domain movie weight={weight:g}" for weight in (.1, .25)]
    plan = {"models": variants, "ease_regularization": list(EASE_REGULARIZATION),
            "selection": "Validation Recall@10 on fixed users with >=1 training TV like, then NDCG, then model name; all users and history bins also reported.",
            "learned_fitting": "Inner chronological training split only; fixed C=1 logistic, observed labels only; no validation fitting.",
            "reserved_test_read": False, "app_artifacts_changed": False,
            "cross_domain": "FilmAffinity-only study. App MovieLens IDs have no verified crosswalk, so cross-domain variants cannot be deployed.",
            "inverse_popularity": "Sensitivity diagnostic weighted by 1/log2(2+training likes); NOT propensity-corrected recall: exposure propensities are unknown.",
            "input_sha256": {str(Path(path).relative_to(root)): digest for path, digest in protected.items()},
            "unit_exclusions": corrections["excluded_item_ids"]}
    write_json(output / "study_plan.json", plan)
    users = frozen["user_ids"]
    with threadpool_limits(limits=2):
        print("Fitting inner chronological learned blend...", flush=True)
        learner, learning = fit_learned_blend(training, catalog, users)
        print(f"Learned from {learning['observed_series_labels']:,} observed inner TV labels. Refitting full training features...", flush=True)
        model = fit_training_basis(training, catalog, users)
        units = catalog.unit.to_numpy()
        columns = np.flatnonzero(units == "whole_series")
        ids = np.asarray(model["item_ids"])[columns]
        frozen_ids = np.asarray(frozen["item_ids"])[(frozen["catalog"].unit.to_numpy() == "whole_series") & frozen["eligible_mask"]]
        np.testing.assert_array_equal(ids, frozen_ids)
        tv_likes = model["likes"][:, columns]
        histories = np.asarray(tv_likes.sum(axis=1)).ravel().astype(int)
        popularity = model["popularity"][columns]
        coefficients = {}
        for reg in EASE_REGULARIZATION:
            print(f"Fitting EASE over {len(ids):,} series, regularization={reg:g}...", flush=True)
            coefficients[reg] = fit_ease(tv_likes, reg)
        soft = {}
        for exponent in (0., .25):
            degree = np.asarray(tv_likes.sum(axis=0)).ravel()
            soft[exponent] = tv_likes.T.multiply(1 / np.maximum(degree, 1)[:, None] ** exponent).tocsr()
        targets = validation.loc[(validation.unit == "whole_series") & (validation.rating >= 8)].groupby("user_id").item_id.agg(set).to_dict()
        rows = [i for i, user in enumerate(users) if user in targets]
        predictions = {name: {} for name in variants}
        records = []
        weights = {item: 1 / np.log2(2 + count) for item, count in zip(ids, popularity)}
        for start in range(0, len(rows), 64):
            batch = rows[start:start + 64]
            seen = model["seen"][batch][:, columns].toarray().astype(bool)
            empty = histories[batch] == 0
            profile = weighted_profile(model["likes"][batch], units, 0.)
            features = signal_features(model, profile, columns, seen, histories[batch])
            scores = {
                variants[0]: _frozen_scores(frozen, batch, 1.),
                variants[1]: _frozen_scores(frozen, batch, 0.),
                "Popularity": np.broadcast_to(popularity, seen.shape).copy(),
                "Learned percentile blend": features @ learner.coef_[0] + learner.intercept_[0],
            }
            for reg, coefs in coefficients.items():
                scores[f"EASE series reg={reg:g}"] = tv_likes[batch] @ coefs
            for exponent, basis in soft.items():
                raw = (tv_likes[batch] @ basis @ basis.T).toarray()
                scores[f"Softer CF exponent={exponent:g}"] = raw
            for weight in (.1, .25):
                scores[f"Cross-domain movie weight={weight:g}"] = _frozen_scores(frozen, batch, weight)
            for name, values in scores.items():
                values = np.asarray(values, dtype=float).copy()
                # App-compatible models share exactly the same empty-TV fallback.
                if not name.startswith(("Frozen shared", "Cross-domain")):
                    values[empty] = popularity
                values[seen] = -np.inf
                for local, user_row in enumerate(batch):
                    user = users[user_row]
                    selected = ranked_indices(values[local], np.ones(len(ids), bool), popularity, ids)
                    recs = ids[selected].tolist()
                    if len(recs) != 10 or seen[local, selected].any():
                        raise AssertionError("Every model must rank ten distinct unseen eligible series.")
                    predictions[name][user] = recs
                    metrics = ranking_metrics(recs, targets[user])
                    weighted_denominator = sum(weights.get(item, 1.) for item in targets[user])
                    weighted_hits = sum(weights[item] for item in recs if item in targets[user])
                    records.append({"model": name, "user_id": user, "recall_at_10": metrics["recall"],
                                    "ndcg_at_10": metrics["ndcg"], "hits": metrics["hits"],
                                    "positives": len(targets[user]), "tv_likes": int(histories[user_row]),
                                    "history_bin": tv_history_bin(histories[user_row]),
                                    "inverse_log_popularity_recall": weighted_hits / weighted_denominator})
            print(f"Validated {start + len(batch):,}/{len(rows):,} users against {len(variants)} models.", flush=True)
    per_user = pd.DataFrame(records)
    board = _summarize(per_user, predictions, ids, popularity)
    # Research-only cross-domain variants cannot win an app-compatible selection.
    deployable = board.loc[~board.model.str.startswith(("Cross-domain", "Frozen shared"))]
    selection = deployable.sort_values(["personalized_recall_at_10", "personalized_ndcg_at_10", "model"], ascending=[False, False, True]).iloc[0].to_dict()
    board = board.sort_values(["personalized_recall_at_10", "model"], ascending=[False, True]).reset_index(drop=True)
    history = per_user.groupby(["model", "history_bin"], sort=False).agg(users=("user_id", "size"), recall_at_10=("recall_at_10", "mean"), ndcg_at_10=("ndcg_at_10", "mean")).reset_index()
    intervals = [paired_interval(per_user, name, variants[1]) for name in variants if name != variants[1]]
    examples = pd.DataFrame([{"model": name, "user_id": user, "rank": rank, "item_id": item}
                             for name, by_user in predictions.items() for user, recs in by_user.items()
                             for rank, item in enumerate(recs, 1)])
    for name, frame in {"leaderboard.csv": board, "per_user.csv": per_user, "history_bins.csv": history,
                        "paired_intervals.csv": pd.DataFrame(intervals), "recommendations.csv": examples}.items():
        frame.to_csv(output / name, index=False)
    published = per_user.loc[per_user.model == variants[0]].set_index("user_id")
    reference = pd.read_csv(root / "data/processed/notebook19_filmaffinity/per_user.csv")
    reference = reference.loc[(reference.kind == "whole_series") & (reference.ranker == "Notebook18 shelf control")].set_index("user_id")
    np.testing.assert_allclose(published.recall_at_10, reference.reindex(published.index).recall_at_10, atol=1e-12)
    for path, digest in protected.items():
        if sha256_file(path) != digest:
            raise AssertionError(f"Protected input changed: {path}")
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "elapsed_seconds": time.perf_counter() - started,
              "experiment": "notebook20_tv_upgrades", "study_plan": plan, "learning": learning,
              "dataset": {"series_candidates": len(ids), "validation_users": len(rows),
                          "without_tv_likes": int(sum(histories[row] == 0 for row in rows))},
              "leaderboard": board.to_dict("records"), "selected_app_compatible": selection,
              "paired_intervals": intervals, "published_control_parity": True,
              "reserved_test_read": False, "app_artifacts_changed": False,
              "limitations": ["Repeated validation selection; intervals are descriptive, not an independent improvement claim.",
                              "App model stays frozen until a separately reviewed deployment/export decision.",
                              "TV-only input matches the app, but reviewer selection and provisional series units remain.",
                              "No exposure propensities available; inverse-popularity results are sensitivity diagnostics only."],
              "files": {path.name: sha256_file(path) for path in output.glob("*.csv")},
              "runner_sha256": sha256_file(__file__)}
    write_json(output / "experiment_report.json", report)
    joblib.dump({"model": model, "learner": learner, "selected_app_compatible": selection,
                 "ease_coefficients": coefficients, "validation_only": True}, output / "experimental_models.joblib", compress=3)
    return report


if __name__ == "__main__":
    report = run_experiment()
    print(pd.DataFrame(report["leaderboard"]).to_string(index=False))
