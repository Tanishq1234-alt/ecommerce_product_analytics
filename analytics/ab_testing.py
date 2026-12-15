"""Module 6 - A/B testing and experimentation.

Hypotheses (checkout experiment)
--------------------------------
* H0: the conversion rates of control and treatment are equal (p_t - p_c = 0).
* H1: they differ (two-sided test; a one-sided alternative can be requested).
* Significance threshold alpha = 0.05 (``config.ALPHA``), fixed *before* looking at data.

Statistics
----------
* Test: two-proportion z-test with the **pooled** standard error (valid under H0).
* Confidence interval for the absolute difference: **unpooled** (Wald) standard error,
  because under H1 the two rates differ. Two-sided at level 1 - alpha.
* A significant p-value means "unlikely under H0", not "the treatment is better by this
  much": the verdict also uses the direction of the effect, the CI, a sample-ratio check
  and (optionally) a minimum practically-relevant lift.

``simulate_experiment`` produces SIMULATED data. It exists to demonstrate the method and is
always labelled as such; it is not evidence about any real checkout.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy import stats

import config

SIMULATION_LABEL = "SIMULATED DATA - generated for demonstration; not a real experiment."


@dataclass
class TestResult:
    control_n: int
    control_conversions: int
    treatment_n: int
    treatment_conversions: int
    p_control: float
    p_treatment: float
    abs_lift: float          # p_t - p_c (probability scale; x100 for percentage points)
    rel_lift: float          # (p_t - p_c) / p_c
    z: float
    p_value: float
    ci_low: float            # CI of the absolute difference
    ci_high: float
    alpha: float
    alternative: str
    significant: bool

    def as_dict(self) -> dict:
        return asdict(self)


def _validate(x: int, n: int, label: str) -> None:
    if n is None or n <= 0:
        raise ValueError(f"{label}: sample size must be positive (got {n}).")
    if x < 0 or x > n:
        raise ValueError(f"{label}: conversions must be between 0 and n (got {x} of {n}).")


def two_proportion_ztest(x_control: int, n_control: int, x_treatment: int, n_treatment: int,
                         alpha: float = config.ALPHA, alternative: str = "two-sided") -> TestResult:
    """Pooled two-proportion z-test plus an unpooled CI for the absolute difference."""
    _validate(x_control, n_control, "control")
    _validate(x_treatment, n_treatment, "treatment")
    if alternative not in {"two-sided", "greater", "less"}:
        raise ValueError("alternative must be 'two-sided', 'greater' or 'less'")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")

    p_c, p_t = x_control / n_control, x_treatment / n_treatment
    diff = p_t - p_c
    pooled = (x_control + x_treatment) / (n_control + n_treatment)
    se_pooled = np.sqrt(pooled * (1 - pooled) * (1 / n_control + 1 / n_treatment))
    z = diff / se_pooled if se_pooled > 0 else 0.0
    if alternative == "two-sided":
        p_value = 2 * stats.norm.sf(abs(z))
    elif alternative == "greater":
        p_value = stats.norm.sf(z)
    else:
        p_value = stats.norm.cdf(z)
    p_value = float(min(1.0, p_value))

    se_unpooled = np.sqrt(p_c * (1 - p_c) / n_control + p_t * (1 - p_t) / n_treatment)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return TestResult(
        control_n=int(n_control), control_conversions=int(x_control),
        treatment_n=int(n_treatment), treatment_conversions=int(x_treatment),
        p_control=p_c, p_treatment=p_t, abs_lift=diff,
        rel_lift=diff / p_c if p_c > 0 else float("nan"),
        z=float(z), p_value=p_value,
        ci_low=float(diff - z_crit * se_unpooled), ci_high=float(diff + z_crit * se_unpooled),
        alpha=alpha, alternative=alternative, significant=bool(p_value < alpha),
    )


def simulate_experiment(n_control: int, n_treatment: int, baseline_rate: float,
                        relative_lift: float = 0.0, seed: int | None = 42) -> pd.DataFrame:
    """Simulate one conversion outcome per user. SIMULATED - see ``SIMULATION_LABEL``.

    ``relative_lift`` is the *true* effect built into the simulation (0 = an A/A test).
    """
    if not 0 < baseline_rate < 1:
        raise ValueError("baseline_rate must be between 0 and 1")
    p_t = baseline_rate * (1 + relative_lift)
    if not 0 <= p_t <= 1:
        raise ValueError("baseline_rate * (1 + relative_lift) must be a valid probability")
    rng = np.random.default_rng(seed)
    control = rng.random(n_control) < baseline_rate
    treatment = rng.random(n_treatment) < p_t
    df = pd.DataFrame({
        "user_id": [f"SIM-{i:07d}" for i in range(n_control + n_treatment)],
        "group": ["control"] * n_control + ["treatment"] * n_treatment,
        "converted": np.concatenate([control, treatment]).astype(int),
    })
    df["data_label"] = "SIMULATED"
    return df


def summarize_groups(df: pd.DataFrame, group_col: str = "group", outcome_col: str = "converted") -> dict:
    """Counts per arm from a user-level experiment table (groups: 'control', 'treatment')."""
    for col in (group_col, outcome_col):
        if col not in df.columns:
            raise ValueError(f"Experiment data needs a '{col}' column.")
    g = df.groupby(group_col)[outcome_col].agg(["count", "sum"])
    missing = {"control", "treatment"} - set(g.index)
    if missing:
        raise ValueError(f"Experiment data is missing group(s): {sorted(missing)}")
    return {
        "n_control": int(g.loc["control", "count"]), "x_control": int(g.loc["control", "sum"]),
        "n_treatment": int(g.loc["treatment", "count"]), "x_treatment": int(g.loc["treatment", "sum"]),
    }


def srm_check(n_control: int, n_treatment: int, expected_control_share: float = 0.5,
              threshold: float = 0.001) -> dict:
    """Sample Ratio Mismatch: chi-square goodness-of-fit of the arm sizes vs the planned split.

    A very small p-value means assignment is broken and the results should not be trusted.
    """
    total = n_control + n_treatment
    if total <= 0:
        raise ValueError("Total sample size must be positive.")
    expected = [total * expected_control_share, total * (1 - expected_control_share)]
    chi2, p = stats.chisquare([n_control, n_treatment], expected)
    return {"chi2": float(chi2), "p_value": float(p), "mismatch": bool(p < threshold),
            "observed_control_share": n_control / total}


def required_sample_size(baseline_rate: float, relative_mde: float, alpha: float = config.ALPHA,
                         power: float = config.DEFAULT_POWER) -> int:
    """Users needed *per arm* to detect a relative lift with a two-sided two-proportion test."""
    if not 0 < baseline_rate < 1:
        raise ValueError("baseline_rate must be between 0 and 1")
    if relative_mde <= 0:
        raise ValueError("relative_mde must be positive")
    p1 = baseline_rate
    p2 = baseline_rate * (1 + relative_mde)
    if p2 >= 1:
        raise ValueError("baseline_rate * (1 + relative_mde) must be below 1")
    z_a = stats.norm.ppf(1 - alpha / 2)
    z_b = stats.norm.ppf(power)
    p_bar = (p1 + p2) / 2
    num = (z_a * np.sqrt(2 * p_bar * (1 - p_bar)) + z_b * np.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return int(np.ceil(num / (p2 - p1) ** 2))


def minimum_detectable_effect(n_per_arm: int, baseline_rate: float, alpha: float = config.ALPHA,
                              power: float = config.DEFAULT_POWER) -> dict:
    """Approximate smallest absolute / relative lift detectable with ``n_per_arm`` users per arm."""
    if n_per_arm <= 0:
        raise ValueError("n_per_arm must be positive")
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    abs_mde = float(z * np.sqrt(2 * baseline_rate * (1 - baseline_rate) / n_per_arm))
    return {"absolute": abs_mde, "relative": abs_mde / baseline_rate}


def verdict(result: TestResult, srm: dict | None = None, min_practical_lift: float | None = None) -> dict:
    """Plain-language experiment conclusion. Never calls a result 'better' on the point estimate alone."""
    if srm and srm.get("mismatch"):
        return {"label": "Invalid", "tone": "negative",
                "headline": "Sample ratio mismatch - do not trust this experiment.",
                "detail": "The arm sizes deviate from the planned split more than chance explains, which "
                          "usually means assignment or tracking is broken. Fix this before reading any result."}
    ci = f"[{result.ci_low * 100:+.2f}, {result.ci_high * 100:+.2f}] percentage points"
    if not result.significant:
        return {"label": "Inconclusive", "tone": "warning",
                "headline": "No statistically significant difference.",
                "detail": f"p = {result.p_value:.3f} >= alpha = {result.alpha}; the {100 * (1 - result.alpha):.0f}% CI "
                          f"{ci} includes 0. The observed lift of {result.abs_lift * 100:+.2f} pp may be noise. "
                          "Absence of significance is not evidence of no effect - the test may be underpowered."}
    if result.abs_lift > 0:
        detail = (f"p = {result.p_value:.4f} < alpha = {result.alpha}; absolute lift {result.abs_lift * 100:+.2f} pp "
                  f"(relative {result.rel_lift * 100:+.1f}%), CI {ci}.")
        if min_practical_lift is not None and result.ci_low < min_practical_lift * result.p_control:
            return {"label": "Significant, practical value uncertain", "tone": "warning",
                    "headline": "Treatment is better, but the lower bound is below the minimum worthwhile lift.",
                    "detail": detail + f" The CI's lower end is under the {min_practical_lift * 100:.0f}% relative lift "
                                       "worth shipping for, so the true effect could be too small to matter."}
        return {"label": "Treatment better", "tone": "positive",
                "headline": "Statistically significant improvement.", "detail": detail}
    return {"label": "Treatment worse", "tone": "negative",
            "headline": "Statistically significant decline - do not ship.",
            "detail": f"p = {result.p_value:.4f} < alpha = {result.alpha}; absolute lift "
                      f"{result.abs_lift * 100:+.2f} pp, CI {ci}."}
