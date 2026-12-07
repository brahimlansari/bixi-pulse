import pandas as pd

from bixi_pulse.ml.features import add_features, temporal_split


def make_gold(slots: list[str]) -> pd.DataFrame:
    return pd.DataFrame({
        "slot": pd.to_datetime(slots, utc=True),
        "bikes": [5] * len(slots),
        "bikes_lag_15": [4] * len(slots),
        "bikes_lag_60": [8] * len(slots),
        "hist_arrivals": [1.5] * len(slots),
        "hist_departures": [0.5] * len(slots),
        "is_weekend": [False] * len(slots),
        "has_history": [True] * len(slots),
    })


def test_add_features_uses_montreal_time_and_computes_deltas():
    df = add_features(make_gold(["2026-12-01 13:15"]))  # 8 h 15 à Montréal (UTC-5)

    row = df.iloc[0]
    assert row["minute_of_day"] == 8 * 60 + 15
    assert row["delta_15"] == 1
    assert row["delta_60"] == -3
    assert row["hist_net_flow"] == 1.0
    assert row["is_weekend"] == 0


def test_temporal_split_respects_local_boundaries():
    df = add_features(make_gold([
        "2026-11-24 04:45",  # 23 h 45 le 23 nov. à Montréal -> train
        "2026-11-24 05:00",  # minuit le 24 nov. à Montréal -> validation
        "2026-12-01 05:00",  # minuit le 1er déc. à Montréal -> test
    ]))

    train, valid, test = temporal_split(df, "2026-11-24", "2026-12-01")

    assert (len(train), len(valid), len(test)) == (1, 1, 1)
    assert train["slot"].max() < valid["slot"].min()
    assert valid["slot"].max() < test["slot"].min()