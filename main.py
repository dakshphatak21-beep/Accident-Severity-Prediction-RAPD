from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
import traceback


# Load trained model
MODEL_PATH = Path(__file__).resolve().parent / "severity_model.pkl"

try:
    saved = joblib.load(MODEL_PATH)
    model = saved["model"]
    features = saved["features"]
    print("Model loaded successfully")
    print("Number of model features:", len(features))

except Exception as e:
    print("MODEL LOADING ERROR:", repr(e))
    raise


# Create FastAPI application
app = FastAPI(title="Accident Severity Prediction")


# Enable CORS for frontend requests
# For production, set your deployed domain; for local dev, use ["http://127.0.0.1:8000", "http://localhost:8000"]
# On Render, set the env var ALLOWED_ORIGINS or it defaults to your Render domain
import os
allowed_origins = os.getenv("ALLOWED_ORIGINS", "https://accident-severity-prediction-rapd.onrender.com").split(",")
# Strip whitespace from each origin
allowed_origins = [o.strip() for o in allowed_origins if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Login, signup and saved-history routes (MySQL)
from auth import router as auth_router

app.include_router(auth_router)


# Input data
class AccidentData(BaseModel):

    Start_Lat: float
    Start_Lng: float

    Temperature_F: float
    Humidity: float
    Pressure: float
    Visibility: float
    Wind_Speed: float
    Precipitation: float

    Amenity: bool = False
    Bump: bool = False
    Crossing: bool = False
    Give_Way: bool = False
    Junction: bool = False
    No_Exit: bool = False
    Railway: bool = False
    Roundabout: bool = False
    Station: bool = False
    Stop: bool = False
    Traffic_Calming: bool = False
    Traffic_Signal: bool = False

    Hour: int
    DayOfWeek: int
    Month: int

    Night: bool
    Adverse_Weather: bool

    Distance: float = 0.0



DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def build_row(data: AccidentData) -> dict:
    """Turn the request into one model input row (column names match training)."""
    return {
        "Start_Lat": data.Start_Lat,
        "Start_Lng": data.Start_Lng,

        "Temperature(F)": data.Temperature_F,
        "Humidity(%)": data.Humidity,
        "Pressure(in)": data.Pressure,
        "Visibility(mi)": data.Visibility,
        "Wind_Speed(mph)": data.Wind_Speed,
        "Precipitation(in)": data.Precipitation,

        "Amenity": int(data.Amenity),
        "Bump": int(data.Bump),
        "Crossing": int(data.Crossing),
        "Give_Way": int(data.Give_Way),
        "Junction": int(data.Junction),
        "No_Exit": int(data.No_Exit),
        "Railway": int(data.Railway),
        "Roundabout": int(data.Roundabout),
        "Station": int(data.Station),
        "Stop": int(data.Stop),
        "Traffic_Calming": int(data.Traffic_Calming),
        "Traffic_Signal": int(data.Traffic_Signal),

        "Hour": data.Hour,
        "DayOfWeek": data.DayOfWeek,
        "Month": data.Month,

        "Night": int(data.Night),
        "Adverse_Weather": int(data.Adverse_Weather),

        "Distance(mi)": data.Distance,
    }


def to_frame(rows: list) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    missing = [f for f in features if f not in df.columns]
    if missing:
        raise ValueError(f"Missing model features: {missing}")
    return df[features]


def risk_from_probs(probs: np.ndarray):
    """probs: (n, classes). Returns expected severity (1-4) and risk score (0-100)."""
    levels = np.arange(1, probs.shape[1] + 1)
    expected = probs @ levels
    score = (expected - 1) / (len(levels) - 1) * 100
    return expected, score


# Homepage
@app.get("/api")
def home():
    return {
        "message": "Accident Severity API is running"
    }


# Health check
@app.get("/health")
def health():
    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "feature_count": len(features)
    }


# Prediction endpoint
@app.post("/predict")
def predict(data: AccidentData):

    try:
        df = to_frame([build_row(data)])

        probabilities = model.predict_proba(df)
        prediction = int(model.predict(df)[0]) + 1
        expected, score = risk_from_probs(probabilities)

        return {
            "predicted_severity": prediction,
            "severity_label": f"Severity {prediction}",
            "expected_severity": round(float(expected[0]), 3),
            "risk_score": round(float(score[0]), 1),
            "probabilities": {
                f"Severity {i+1}": round(float(p), 4)
                for i, p in enumerate(probabilities[0])
            }
        }

    except Exception as e:

        print("PREDICTION ERROR:")
        traceback.print_exc()

        raise HTTPException(status_code=500, detail=str(e))


# Weekday x hour heatmap: same place, weather and road features, all 168 time slots
@app.post("/heatmap")
def heatmap(data: AccidentData):

    try:
        base = build_row(data)
        rows = []
        for day in range(7):
            for hour in range(24):
                row = dict(base)
                row["DayOfWeek"] = day
                row["Hour"] = hour
                row["Night"] = int(hour < 6 or hour >= 19)
                rows.append(row)

        df = to_frame(rows)
        probs = model.predict_proba(df)
        expected, score = risk_from_probs(probs)
        classes = probs.argmax(axis=1) + 1

        def grid(values, nd):
            return [[round(float(values[d * 24 + h]), nd) for h in range(24)] for d in range(7)]

        return {
            "days": DAY_NAMES,
            "scores": grid(score, 1),
            "expected": grid(expected, 2),
            "severity": [[int(classes[d * 24 + h]) for h in range(24)] for d in range(7)],
        }

    except Exception as e:

        print("HEATMAP ERROR:")
        traceback.print_exc()

        raise HTTPException(status_code=500, detail=str(e))


# Serve the website. The three files can sit next to main.py or inside a "frontend" folder.
# Only these exact files are public, so main.py, auth.py and the model file stay private.
from fastapi.responses import FileResponse

BASE_DIR = Path(__file__).resolve().parent
SITE_FILES = {
    "index.html": "text/html",
    "style.css": "text/css",
    "script.js": "application/javascript",
    "admin.html": "text/html",
}


def find_site_file(name: str):
    for folder in (BASE_DIR / "frontend", BASE_DIR):
        p = folder / name
        if p.is_file():
            return p
    return None


def serve_site_file(name: str):
    p = find_site_file(name)
    if p is None:
        raise HTTPException(status_code=404, detail=f"{name} not found next to main.py")
    return FileResponse(p, media_type=SITE_FILES[name], headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
def site_index():
    return serve_site_file("index.html")


@app.get("/admin", include_in_schema=False)
def site_admin():
    return serve_site_file("admin.html")


@app.get("/index.html", include_in_schema=False)
def site_index_html():
    return serve_site_file("index.html")


@app.get("/style.css", include_in_schema=False)
def site_css():
    return serve_site_file("style.css")


@app.get("/script.js", include_in_schema=False)
def site_js():
    return serve_site_file("script.js")


for _n in SITE_FILES:
    print("site file", _n, "->", find_site_file(_n) or "NOT FOUND")
