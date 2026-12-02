"""cy1_weight and _blend: the CY1 / CY2 blend toward the next 12 months (contract 0216)."""

import math

import numpy as np
import pandas as pd
import pytest

from app.macro_equity import _blend, cy1_weight, rollovers


def frames(dates, cy1_eps, cy2_eps):
    idx = pd.DatetimeIndex(pd.to_datetime(dates), name="Date")
    return pd.DataFrame({"EPS": cy1_eps}, index=idx), pd.DataFrame({"EPS": cy2_eps}, index=idx)


def test_weight_uses_march_15_default_when_no_rollover_in_data():
    cy1, cy2 = frames(["2026-01-02", "2026-03-20", "2026-11-27"], [100.0, 100.0, 100.0], [110.0, 110.0, 110.0])
    assert cy1_weight(cy1, cy2).tolist() == pytest.approx([0.0, 286 / 365, 34 / 365], rel=1e-12)


def test_weight_uses_detected_rollover():
    cy1, cy2 = frames(["2026-02-27", "2026-03-06", "2026-03-13"], [100.0, 100.0, 110.0], [110.0, 110.0, 111.0])
    assert rollovers(cy1, cy2).tolist() == [0, 0, 1]
    w = cy1_weight(cy1, cy2)
    assert w.iloc[-1] == pytest.approx(293 / 365, rel=1e-12)   # without detection the 15 March default gives 0
    assert w.iloc[0] == 0.0


def test_blend_weights_and_falls_back_to_the_present_side():
    a = pd.Series([1.0, np.nan, 2.0, np.nan])
    b = pd.Series([3.0, 4.0, np.nan, np.nan])
    out = _blend(a, b, pd.Series([0.25] * 4)).tolist()
    assert out[:3] == [2.5, 4.0, 2.0]
    assert math.isnan(out[3])
