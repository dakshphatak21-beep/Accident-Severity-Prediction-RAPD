import gc
import inspect
import os
import time
import warnings
import pandas as pd
import lightgbm as lgb
import sklearn
import joblib
from sklearn.model_selection import train_test_split, GroupShuffleSplit
from lightgbm import LGBMClassifier
from sklearn.metrics import (accuracy_score, f1_score, roc_auc_score,
                             classification_report, confusion_matrix)

warnings.filterwarnings("ignore")
t0 = time.time()

# ---------------------------- SETTINGS ----------------------------
CSV_PATH = "US_Accidents_March23.csv"
SEED = 42
SAMPLE_ROWS = 3_000_000        # more rows = better accuracy, and does not make the file bigger
SPLIT = "random"               # "random", or "geo" = test on map areas the model never saw (optional)
CLASS_WEIGHT_POWER = 0.0       # 0.0 = best accuracy. 0.35 = better on rare severities
NUM_LEAVES = 63                # bigger = more accurate but a bigger file
MAX_TREES = 1600               # bigger = more accurate but a bigger file
# ------------------------------------------------------------------

# 1. Load
NUM_COLS = ["Start_Lat", "Start_Lng", "Temperature(F)", "Humidity(%)",
            "Pressure(in)", "Visibility(mi)", "Wind_Speed(mph)", "Precipitation(in)"]
FLAG_COLS = ["Amenity", "Bump", "Crossing", "Give_Way", "Junction", "No_Exit",
             "Railway", "Roundabout", "Station", "Stop", "Traffic_Calming",
             "Traffic_Signal"]
USE_COLS = ["Severity", "Start_Time", "Weather_Condition", "Sunrise_Sunset"] + NUM_COLS + FLAG_COLS

dtypes = {col: "float32" for col in NUM_COLS}
dtypes["Severity"] = "int8"

df = pd.read_csv(CSV_PATH, usecols=USE_COLS, dtype=dtypes, low_memory=False)
if SAMPLE_ROWS and len(df) > SAMPLE_ROWS:
    df = df.sample(SAMPLE_ROWS, random_state=SEED)
print(f"Loaded {len(df):,} rows in {time.time() - t0:.0f}s")

# 2. Features (the same 25 inputs the website sends)
df["Start_Time"] = pd.to_datetime(df["Start_Time"], format="mixed", errors="coerce")
df = df.dropna(subset=["Start_Time", "Severity"])
df["Hour"] = df["Start_Time"].dt.hour.astype("int8")
df["DayOfWeek"] = df["Start_Time"].dt.dayofweek.astype("int8")
df["Month"] = df["Start_Time"].dt.month.astype("int8")
df["Precipitation(in)"] = df["Precipitation(in)"].fillna(0.0).astype("float32")
for col in FLAG_COLS:
    df[col] = df[col].fillna(False).astype("int8")
df["Night"] = (df["Sunrise_Sunset"] == "Night").astype("int8")
df["Adverse_Weather"] = (
    (df["Precipitation(in)"] > 0) | (df["Visibility(mi)"] < 5) |
    df["Weather_Condition"].fillna("").str.contains(
        "Rain|Snow|Fog|Storm|Ice|Sleet|Hail|Drizzle|Thunder", case=False)
).astype("int8")

features = NUM_COLS + FLAG_COLS + ["Hour", "DayOfWeek", "Month", "Night", "Adverse_Weather"]
X = df[features].copy()
y = df["Severity"].astype("int8") - 1
del df
gc.collect()

# 3. Split
if SPLIT == "geo":
    cells = (X["Start_Lat"] // 1).astype(int) * 1000 + (X["Start_Lng"] // 1).astype(int)
    tr, te = next(GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=SEED).split(X, y, cells))
    X_train, X_test, y_train, y_test = X.iloc[tr].copy(), X.iloc[te].copy(), y.iloc[tr], y.iloc[te]
else:
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, stratify=y, random_state=SEED)
    X_train, X_test = X_train.copy(), X_test.copy()
del X, y
gc.collect()

medians = X_train[NUM_COLS].median()           # fill gaps using training data only
X_train[NUM_COLS] = X_train[NUM_COLS].fillna(medians)
X_test[NUM_COLS] = X_test[NUM_COLS].fillna(medians)

# a slice of the training data lets the model stop by itself when it stops improving
X_fit, X_val, y_fit, y_val = train_test_split(
    X_train, y_train, test_size=0.10, stratify=y_train, random_state=SEED)
del X_train, y_train
gc.collect()

counts = y_fit.value_counts()
w = {int(c): float((counts.max() / n) ** CLASS_WEIGHT_POWER) for c, n in counts.items()}

# newer LightGBM renamed eval_set to eval_X / eval_y; this works with both
if "eval_X" in inspect.signature(LGBMClassifier.fit).parameters:
    val = dict(eval_X=X_val, eval_y=y_val)
else:
    val = dict(eval_set=[(X_val, y_val)])

# 4. Train
print(f"Training on {len(X_fit):,} rows ({SPLIT} split)...")
t1 = time.time()
model = LGBMClassifier(
    objective="multiclass",
    n_estimators=MAX_TREES,
    learning_rate=0.1,
    num_leaves=NUM_LEAVES,
    max_bin=255,
    min_child_samples=50,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_lambda=2.0,
    force_col_wise=True,
    n_jobs=-1,
    random_state=SEED,
    verbose=-1,
)
model.fit(X_fit, y_fit, sample_weight=y_fit.map(w), eval_sample_weight=[y_val.map(w)],
          callbacks=[lgb.early_stopping(50, verbose=False)], **val)
print(f"Done in {(time.time() - t1) / 60:.1f} min ({model.best_iteration_} trees)")

# 5. Results
y_pred = model.predict(X_test)
y_prob = model.predict_proba(X_test)
print(f"\nAccuracy: {accuracy_score(y_test, y_pred) * 100:.2f}%   "
      f"(baseline, always Severity 2: {(y_test == 1).mean() * 100:.2f}%)")
print(f"Macro F1: {f1_score(y_test, y_pred, average='macro', zero_division=0):.4f}   "
      f"ROC-AUC: {roc_auc_score(y_test, y_prob, multi_class='ovr', average='weighted'):.4f}\n")
print(classification_report(y_test, y_pred, target_names=["Severity 1", "Severity 2", "Severity 3", "Severity 4"],
                            digits=3, zero_division=0))
print("Confusion matrix (rows = actual, columns = predicted):")
print(confusion_matrix(y_test, y_pred))

# 6. Save
out = "severity_model.pkl" if SPLIT == "random" else "severity_model_geo.pkl"
joblib.dump({"model": model, "features": features, "medians": medians.to_dict()}, out, compress=3)
mb = os.path.getsize(out) / 1e6
print(f"\nSaved {out} ({mb:.1f} MB): " + ("OK to upload." if mb <= 25 else "TOO BIG to upload. Lower NUM_LEAVES to 31 or MAX_TREES to 800 and run again."))
print(f"requirements.txt: lightgbm=={lgb.__version__}  scikit-learn=={sklearn.__version__}  joblib=={joblib.__version__}")
print(f"Total: {(time.time() - t0) / 60:.1f} min")