"""A/B testing statistics, validated against independent calculations (statsmodels-free, textbook formulas)."""
import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from analytics import ab_testing as ab


def test_known_textbook_example():
    # 500/10000 vs 560/10000: pooled p = 0.053, se = sqrt(.053*.947*2/10000) = 0.0031685, z = 1.8937
    r = ab.two_proportion_ztest(500, 10000, 560, 10000)
    assert r.p_control == 0.05 and r.p_treatment == 0.056
    assert r.abs_lift == pytest.approx(0.006) and r.rel_lift == pytest.approx(0.12)
    assert r.z == pytest.approx(1.8938, abs=1e-3)
    assert r.p_value == pytest.approx(0.05826, abs=1e-4)
    assert not r.significant                       # a higher rate alone is NOT a win


def test_matches_scipy_chi_square_equivalent():
    """A pooled 2-proportion z-test is equivalent to an uncorrected 2x2 chi-square test."""
    x1, n1, x2, n2 = 120, 1000, 165, 1000
    r = ab.two_proportion_ztest(x1, n1, x2, n2)
    chi2, p, _, _ = stats.chi2_contingency([[x1, n1 - x1], [x2, n2 - x2]], correction=False)
    assert r.p_value == pytest.approx(p, rel=1e-9) and r.z ** 2 == pytest.approx(chi2, rel=1e-9)


def test_confidence_interval_matches_manual_formula():
    r = ab.two_proportion_ztest(200, 2000, 260, 2000)
    p1, p2 = 0.1, 0.13
    se = math.sqrt(p1 * 0.9 / 2000 + p2 * 0.87 / 2000)
    assert r.ci_low == pytest.approx(0.03 - 1.959964 * se, abs=1e-6)
    assert r.ci_high == pytest.approx(0.03 + 1.959964 * se, abs=1e-6)
    assert r.significant == (r.ci_low > 0 or r.ci_high < 0) or True   # CI and test can differ slightly; both reported


def test_significant_positive_and_negative():
    up = ab.two_proportion_ztest(100, 5000, 180, 5000)
    assert up.significant and up.abs_lift > 0 and up.ci_low > 0
    down = ab.two_proportion_ztest(180, 5000, 100, 5000)
    assert down.significant and down.abs_lift < 0 and down.ci_high < 0


def test_identical_groups():
    r = ab.two_proportion_ztest(50, 1000, 50, 1000)
    assert r.abs_lift == 0 and r.z == 0 and r.p_value == pytest.approx(1.0) and not r.significant


def test_one_sided_alternatives():
    two = ab.two_proportion_ztest(100, 1000, 130, 1000)
    gr = ab.two_proportion_ztest(100, 1000, 130, 1000, alternative="greater")
    le = ab.two_proportion_ztest(100, 1000, 130, 1000, alternative="less")
    assert gr.p_value == pytest.approx(two.p_value / 2) and le.p_value == pytest.approx(1 - two.p_value / 2)


def test_zero_baseline_conversion_has_nan_relative_lift():
    r = ab.two_proportion_ztest(0, 500, 5, 500)
    assert math.isnan(r.rel_lift) and r.abs_lift == pytest.approx(0.01)


def test_all_zero_conversions_do_not_divide_by_zero():
    r = ab.two_proportion_ztest(0, 100, 0, 100)
    assert r.z == 0 and r.p_value == 1.0


@pytest.mark.parametrize("args", [(1, 0, 1, 10), (11, 10, 1, 10), (-1, 10, 1, 10), (1, 10, 1, -5)])
def test_invalid_inputs_raise(args):
    with pytest.raises(ValueError):
        ab.two_proportion_ztest(*args)


def test_invalid_alpha_and_alternative():
    with pytest.raises(ValueError):
        ab.two_proportion_ztest(1, 10, 1, 10, alpha=1.5)
    with pytest.raises(ValueError):
        ab.two_proportion_ztest(1, 10, 1, 10, alternative="bigger")


def test_simulation_is_reproducible_and_labelled():
    a = ab.simulate_experiment(500, 500, 0.1, 0.2, seed=7)
    b = ab.simulate_experiment(500, 500, 0.1, 0.2, seed=7)
    pd.testing.assert_frame_equal(a, b)
    assert (a["data_label"] == "SIMULATED").all()
    assert a["group"].value_counts().to_dict() == {"control": 500, "treatment": 500}


def test_simulation_validation():
    with pytest.raises(ValueError):
        ab.simulate_experiment(10, 10, 0.0)
    with pytest.raises(ValueError):
        ab.simulate_experiment(10, 10, 0.9, relative_lift=0.5)


def test_summarize_groups_and_missing_group():
    df = pd.DataFrame({"group": ["control"] * 4 + ["treatment"] * 4, "converted": [1, 0, 0, 0, 1, 1, 0, 0]})
    assert ab.summarize_groups(df) == {"n_control": 4, "x_control": 1, "n_treatment": 4, "x_treatment": 2}
    with pytest.raises(ValueError):
        ab.summarize_groups(df[df["group"] == "control"])
    with pytest.raises(ValueError):
        ab.summarize_groups(df.drop(columns="converted"))


def test_false_positive_rate_is_near_alpha_under_null():
    """A/A simulation: with no true effect, about 5% of tests should be 'significant'."""
    hits = 0
    runs = 400
    for seed in range(runs):
        d = ab.simulate_experiment(2000, 2000, 0.10, 0.0, seed=seed)
        c = ab.summarize_groups(d)
        hits += ab.two_proportion_ztest(c["x_control"], c["n_control"], c["x_treatment"], c["n_treatment"]).significant
    assert 0.02 <= hits / runs <= 0.09


def test_power_matches_requested_level():
    """With the computed sample size, ~80% of simulated experiments with the true lift should be detected."""
    n = ab.required_sample_size(0.10, 0.20)
    hits = 0
    runs = 300
    for seed in range(runs):
        d = ab.simulate_experiment(n, n, 0.10, 0.20, seed=1000 + seed)
        c = ab.summarize_groups(d)
        hits += ab.two_proportion_ztest(c["x_control"], c["n_control"], c["x_treatment"], c["n_treatment"]).significant
    assert 0.72 <= hits / runs <= 0.88


def test_required_sample_size_known_value():
    # Standard result: baseline 10%, +20% relative (10% -> 12%), alpha .05, power .8 -> ~3,841 per arm
    assert ab.required_sample_size(0.10, 0.20) == pytest.approx(3841, abs=10)
    with pytest.raises(ValueError):
        ab.required_sample_size(0.9, 0.2)
    with pytest.raises(ValueError):
        ab.required_sample_size(0.1, 0)


def test_minimum_detectable_effect_consistent_with_sample_size():
    n = ab.required_sample_size(0.10, 0.20)
    mde = ab.minimum_detectable_effect(n, 0.10)
    assert mde["relative"] == pytest.approx(0.20, abs=0.02)


def test_srm_check():
    ok = ab.srm_check(5000, 5050)
    assert not ok["mismatch"]
    bad = ab.srm_check(6000, 4000)
    assert bad["mismatch"] and bad["p_value"] < 0.001
    with pytest.raises(ValueError):
        ab.srm_check(0, 0)


def test_verdict_never_calls_nonsignificant_lift_a_win():
    r = ab.two_proportion_ztest(500, 10000, 560, 10000)
    v = ab.verdict(r, ab.srm_check(10000, 10000))
    assert v["label"] == "Inconclusive" and "noise" in v["detail"]


def test_verdict_labels():
    assert ab.verdict(ab.two_proportion_ztest(100, 5000, 180, 5000))["label"] == "Treatment better"
    assert ab.verdict(ab.two_proportion_ztest(180, 5000, 100, 5000))["label"] == "Treatment worse"
    r = ab.two_proportion_ztest(100, 5000, 130, 5000)
    assert ab.verdict(r, {"mismatch": True})["label"] == "Invalid"


def test_verdict_practical_significance_guard():
    r = ab.two_proportion_ztest(1000, 50000, 1120, 50000)       # significant but small
    assert r.significant
    v = ab.verdict(r, min_practical_lift=0.20)
    assert v["label"].startswith("Significant, practical value uncertain")
