import json
import joblib
import numpy as np
import pandas as pd
import os

from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import accuracy_score, classification_report

from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.neural_network import MLPClassifier

from utils.preprocess import clean_text

from supabase_client import supabase

MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
os.makedirs(MODEL_DIR, exist_ok=True)


def load_data():
    print("[INFO] Loading training data from Supabase and local CSV...")

    data = []

    # --------------------------------------------------
    # 1. Load intents from Supabase (paginated)
    # --------------------------------------------------
    supabase_intent_map = {}
    page_size = 1000
    start = 0
    while True:
        intents_res = (
            supabase.table("intents")
            .select("id, intent_name")
            .order("id")
            .range(start, start + page_size - 1)
            .execute()
        )
        batch = intents_res.data or []
        for row in batch:
            if row.get("id") is not None and row.get("intent_name"):
                supabase_intent_map[str(row["id"])] = row["intent_name"]
        if len(batch) < page_size:
            break
        start += page_size

    # --------------------------------------------------
    # 2. Load training phrases from Supabase (paginated)
    # --------------------------------------------------
    all_phrases = []
    start = 0
    while True:
        phrases_res = (
            supabase.table("training_phrases")
            .select("intent_id, phrase")
            .order("id")
            .range(start, start + page_size - 1)
            .execute()
        )
        batch = phrases_res.data or []
        all_phrases.extend(batch)
        if len(batch) < page_size:
            break
        start += page_size

    for row in all_phrases:
        intent_name = supabase_intent_map.get(str(row.get("intent_id")))
        phrase = row.get("phrase")

        if intent_name and phrase is not None and str(phrase).strip():
            data.append(
                {
                    "question": str(phrase).strip(),
                    "intent": intent_name,
                    "source": "supabase",
                }
            )

    print(
        f"[INFO] Supabase samples: "
        f"{sum(1 for row in data if row['source'] == 'supabase')}"
    )

    # --------------------------------------------------
    # 3. Load local CSV files
    # --------------------------------------------------
    print("[INFO] Loading local CSV files...")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    intents_path = os.path.join(base_dir, "intents.csv")
    phrases_path = os.path.join(base_dir, "training_phrases_augmented.csv")

    if not os.path.exists(phrases_path):
        phrases_path = os.path.join(base_dir, "training_phrases_cleaned.csv")

    intents_df = (
        pd.read_csv(intents_path)
        if os.path.exists(intents_path)
        else pd.DataFrame(columns=["id", "intent_name"])
    )
    phrases_df = (
        pd.read_csv(phrases_path)
        if os.path.exists(phrases_path)
        else pd.DataFrame(columns=["intent_id", "phrase"])
    )

    # Normalize ID types to prevent int/string mismatches
    local_intent_map = {
        str(int(row["id"]))
        if pd.notna(row["id"]) and str(row["id"]).replace(".", "", 1).isdigit()
        else str(row["id"]).strip(): str(row["intent_name"]).strip()
        for _, row in intents_df.iterrows()
        if pd.notna(row["id"])
        and pd.notna(row["intent_name"])
        and str(row["intent_name"]).strip()
    }

    for _, row in phrases_df.iterrows():
        raw_intent_id = row.get("intent_id")
        phrase = row.get("phrase")

        if pd.isna(raw_intent_id) or pd.isna(phrase):
            continue

        # Handle integer IDs stored as floats, e.g. 12.0
        try:
            intent_id = str(int(raw_intent_id))
        except (ValueError, TypeError, OverflowError):
            intent_id = str(raw_intent_id).strip()

        intent_name = local_intent_map.get(intent_id)

        if intent_name and str(phrase).strip():
            data.append(
                {
                    "question": str(phrase).strip(),
                    "intent": intent_name,
                    "source": "csv",
                }
            )

    print(f"[INFO] CSV samples: {sum(1 for row in data if row['source'] == 'csv')}")

    # --------------------------------------------------
    # 4. Combine and validate
    # --------------------------------------------------
    df = pd.DataFrame(data)

    if df.empty:
        raise ValueError("No valid training data found.")

    df["question"] = df["question"].astype(str).apply(clean_text)

    df["intent"] = df["intent"].astype(str).str.strip()

    # Remove empty cleaned questions and invalid labels
    df = df[
        df["question"].notna()
        & df["question"].str.strip().ne("")
        & df["intent"].str.strip().ne("")
    ].copy()

    # Remove duplicate question-intent pairs across both sources
    before_dedup = len(df)

    df = df.drop_duplicates(subset=["question", "intent"]).reset_index(drop=True)

    print(f"[INFO] Removed {before_dedup - len(df)} duplicate question-intent pairs.")

    # --------------------------------------------------
    # 5. Check class distribution
    # --------------------------------------------------
    intent_counts = df["intent"].value_counts()
    rare_intents = intent_counts[intent_counts < 2]

    if not rare_intents.empty:
        print("\n[WARNING] Intents with fewer than 2 samples:")

        for intent, count in rare_intents.items():
            print(f"  - {intent}: {count} sample(s)")

    print(f"\n[INFO] Total training samples: {len(df)}")
    print(f"[INFO] Number of intents: {df['intent'].nunique()}")
    print("\n[INFO] Samples by source:")
    print(df["source"].value_counts().to_string())

    # Return only the columns required for model training
    return df[["question", "intent"]]


def train_and_compare(compare_all: bool = False, on_progress=None, *, progress_callback=None):
    # Older callers passed their stage callback as the first positional argument.
    if callable(compare_all):
        progress_callback, compare_all = compare_all, False

    # Loading, preparing, fitting/evaluating each model, saving, and reloading.
    total_steps = 4 + 2 * (3 if compare_all else 1)

    def report_progress(completed, message):
        if on_progress is not None:
            on_progress(round(100 * completed / total_steps), message)

    report_progress(0, "Loading training data")
    if progress_callback:
        progress_callback("Loading data")
    df = load_data()
    if progress_callback:
        progress_callback("Preparing dataset", samples=len(df), intents=int(df["intent"].nunique()))
    report_progress(1, "Preparing training and test samples")

    print(f"[INFO] Dataset: {len(df)} samples")
    print(f"[INFO] Intents: {df['intent'].nunique()}")

    # ---------------------------------------------------------
    # Check minimum samples per intent and satisfy stratification
    # ---------------------------------------------------------
    intent_counts = df["intent"].value_counts()
    print("\n[INFO] Samples per intent:")
    print(intent_counts)

    if len(intent_counts) < 2:
        raise ValueError("Training requires at least two intents.")

    X = df["question"].astype(str)
    label_encoder = LabelEncoder()
    y_encoded = label_encoder.fit_transform(df["intent"].astype(str))

    # Keep singletons in training only. Copying them into the test set inflates scores.
    eligible = np.flatnonzero(df["intent"].map(intent_counts).to_numpy() >= 2)
    if not len(eligible):
        raise ValueError("At least one intent needs two distinct phrases for evaluation.")
    test_size = max(int(np.ceil(len(eligible) * 0.20)), len(np.unique(y_encoded[eligible])))
    _, test_indices = train_test_split(
        eligible, test_size=test_size, random_state=42, stratify=y_encoded[eligible]
    )
    train_indices = np.setdiff1d(np.arange(len(df)), test_indices)
    # Two-fold SVM calibration needs two training examples for every label.
    if compare_all:
        counts = np.bincount(y_encoded[train_indices])
        extra = train_indices[counts[y_encoded[train_indices]] == 1]
        train_indices = np.concatenate([train_indices, extra])
    X_train, X_test = X.iloc[train_indices], X.iloc[test_indices]
    y_train, y_test = y_encoded[train_indices], y_encoded[test_indices]

    if progress_callback:
        progress_callback("Dataset split", training_samples=len(X_train), testing_samples=len(X_test))
    print(f"\n[INFO] Training samples: {len(X_train)}")
    print(f"[INFO] Testing samples: {len(X_test)}")

    # =========================================================
    # WORD + CHARACTER TF-IDF (Optimized for Memory & Speed)
    # =========================================================

    word_tfidf = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        sublinear_tf=True,
        analyzer="word",
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.98,
        max_features=5000,
        norm="l2",
    )

    char_tfidf = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=1,
        max_features=5000,
        sublinear_tf=True,
        norm="l2",
    )

    features = FeatureUnion(
        [
            ("word", word_tfidf),
            ("char", char_tfidf),
        ]
    )

    # =========================================================
    # MODELS TO TRAIN (Fast Champion Model: Logistic Regression)
    # =========================================================

    models = {
        "logistic_regression": Pipeline(
            [
                ("features", features),
                (
                    "classifier",
                    LogisticRegression(
                        C=2.0,
                        class_weight="balanced",
                        max_iter=1000,
                        solver="lbfgs",
                        random_state=42,
                    ),
                ),
            ]
        ),
    }

    if compare_all:
        models["linear_svm"] = Pipeline(
            [
                ("features", features),
                (
                    "classifier",
                    CalibratedClassifierCV(
                        LinearSVC(
                            C=1.5, class_weight="balanced", max_iter=3000, random_state=42
                        ),
                        cv=2,
                    ),
                ),
            ]
        )
        models["mlp"] = Pipeline(
            [
                ("features", features),
                (
                    "classifier",
                    MLPClassifier(
                        hidden_layer_sizes=(64, 32),
                        activation="relu",
                        solver="adam",
                        alpha=0.0001,
                        batch_size=64,
                        learning_rate_init=0.001,
                        max_iter=60,
                        early_stopping=len(X_train) >= 10 * len(intent_counts),
                        validation_fraction=0.10,
                        n_iter_no_change=5,
                        random_state=42,
                    ),
                ),
            ]
        )

    results = {}

    best_name = None
    best_score = -1
    best_pipeline = None

    # =========================================================
    # TRAIN
    # =========================================================

    for index, (name, pipeline) in enumerate(models.items()):
        print(f"\n{'=' * 60}")
        print(f"[INFO] Training: {name}")
        print(f"{'=' * 60}")

        report_progress(2 + 2 * index, f"Fitting {name.replace('_', ' ')}")
        if progress_callback:
            progress_callback("Training classifier", classifier=name)
        pipeline.fit(X_train, y_train)

        report_progress(3 + 2 * index, f"Evaluating {name.replace('_', ' ')}")
        if progress_callback:
            progress_callback("Evaluating classifier", classifier=name)
        y_pred = pipeline.predict(X_test)

        accuracy = accuracy_score(y_test, y_pred)

        report = classification_report(
            y_test,
            y_pred,
            labels=range(len(label_encoder.classes_)),
            target_names=label_encoder.classes_,
            output_dict=True,
            zero_division=0,
        )

        macro_f1 = report["macro avg"]["f1-score"]
        weighted_f1 = report["weighted avg"]["f1-score"]

        results[name] = {
            "accuracy": float(accuracy),
            "macro_f1": float(macro_f1),
            "weighted_f1": float(weighted_f1),
            "report": report,
        }

        if progress_callback:
            progress_callback(
                "Classifier evaluated", classifier=name,
                results={
                    key: {k: v for k, v in value.items() if k != "report"}
                    for key, value in results.items()
                },
            )

        print(f"Accuracy:     {accuracy:.4f}")
        print(f"Macro F1:     {macro_f1:.4f}")
        print(f"Weighted F1:  {weighted_f1:.4f}")

        # Select based on macro F1
        if macro_f1 > best_score:
            best_score = macro_f1
            best_name = name
            best_pipeline = pipeline

    # =========================================================
    # SAVE BEST MODEL
    # =========================================================

    if best_pipeline is None:
        raise RuntimeError("No model was successfully trained.")

    if progress_callback:
        progress_callback("Saving model and metrics", best_model=best_name)

    report_progress(total_steps - 2, "Saving the model and evaluation results")
    joblib.dump(best_pipeline, os.path.join(MODEL_DIR, "best_model.pkl"))
    joblib.dump(label_encoder, os.path.join(MODEL_DIR, "label_encoder.pkl"))

    # =========================================================
    # SAVE METRICS
    # =========================================================

    best_result = results[best_name]

    metrics_data = {
        "best_model": best_name,
        "best_accuracy": best_result["accuracy"],
        "best_macro_f1": best_result["macro_f1"],
        "best_weighted_f1": best_result["weighted_f1"],
        "all_results": results,
    }

    with open(os.path.join(MODEL_DIR, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics_data, f, indent=2)

    # =========================================================
    # FINAL RESULT
    # =========================================================

    print("\n" + "=" * 60)
    print("BEST MODEL")
    print("=" * 60)

    print(f"Model:        {best_name}")
    print(f"Accuracy:     {best_result['accuracy']:.4f}")
    print(f"Macro F1:     {best_result['macro_f1']:.4f}")
    print(f"Weighted F1:  {best_result['weighted_f1']:.4f}")

    print(
        f"\n[INFO] Model saved to: {os.path.join(MODEL_DIR, 'best_model.pkl')}"
    )

    report_progress(total_steps - 1, "Loading the trained model into VISTA")
    return metrics_data


if __name__ == "__main__":
    load_data()
    # train_and_compare()
