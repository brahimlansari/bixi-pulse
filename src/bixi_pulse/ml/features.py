"""Préparation des features et découpage temporel du dataset gold."""
import pandas as pd

TARGET = "target_bikes_60"
LOCAL_TZ = "America/Montreal"

FEATURES = [
    "bikes",
    "ebikes",
    "docks",
    "capacity",
    "fill_ratio",
    "bikes_lag_15",
    "bikes_lag_30",
    "bikes_lag_60",
    "delta_15",
    "delta_60",
    "hour_local",
    "minute_of_day",
    "dow_local",
    "is_weekend",
    "temperature",
    "precipitation",
    "wind",
    "hist_departures",
    "hist_arrivals",
    "hist_net_flow",
    "has_history",
]


def add_features(gold: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les features calculées à partir des colonnes du gold."""
    df = gold.copy()
    df["slot"] = pd.to_datetime(df["slot"], utc=True)
    local_time = df["slot"].dt.tz_convert(LOCAL_TZ)
    df["minute_of_day"] = local_time.dt.hour * 60 + local_time.dt.minute
    df["delta_15"] = df["bikes"] - df["bikes_lag_15"]
    df["delta_60"] = df["bikes"] - df["bikes_lag_60"]
    df["hist_net_flow"] = df["hist_arrivals"] - df["hist_departures"]
    df["is_weekend"] = df["is_weekend"].astype(int)
    df["has_history"] = df["has_history"].astype(int)
    return df


def temporal_split(
    df: pd.DataFrame, valid_start: str, test_start: str
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Découpe le dataset dans le temps : train < valid_start <= valid < test_start <= test."""
    valid_ts = pd.Timestamp(valid_start, tz=LOCAL_TZ)
    test_ts = pd.Timestamp(test_start, tz=LOCAL_TZ)
    train = df[df["slot"] < valid_ts]
    valid = df[(df["slot"] >= valid_ts) & (df["slot"] < test_ts)]
    test = df[df["slot"] >= test_ts]
    return train, valid, test