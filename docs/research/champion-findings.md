# What the champion study tells us

Full tables: [champion-backtest.md](champion-backtest.md) (regenerate with `python scripts/backtest_champion.py`; it takes
about 45 minutes because it fits Prophet many times). Method: for each of 4 real US monthly series (all light vehicles,
autos, trucks, used-car dealer sales) and 3 cut-off years (2012, 2015, 2018), the selection step sees only history before
the cut-off and is then scored on every later quarter. Error is WAPE on next-quarter totals (what a dealer plans on).
12 cases per policy.

## Findings

1. **Picking the backtest winner did not work.** The first design chose the best model on an account's own backtest
   (trend-adjusted "drift" with a 5% margin). On quarters it had never seen it was 2.8% *worse* than plain "same month
   last year" on average, and worse in half the cases. A better score on past quarters did not carry into the next
   ones.
2. **Averaging models did.** Over the 12 cases, versus the plain baseline:

   | Policy | Error on unseen quarters | vs plain baseline | Worse than baseline |
   |---|---|---|---|
   | Average of seasonal blend and Prophet (recent window) | 7.6% | **-20.3%** | 0 of 12 |
   | Prophet (recent window) alone | 8.1% | -15.8% | 0 of 12 |
   | Seasonal blend alone (naive + drift average) | 8.8% | -8.2% | 3 of 12 (never by 10%+) |
   | Pick-the-winner at 5% / 15% / 25% margins | 8.9% / 9.5% / 9.6% | -7.3% / -2.1% / -1.1% | 3 / 3 / 1 of 12 |
   | Plain "same month last year" | 9.7% | 0 | n/a |

   Every selection rule did worse than simply using the average.
3. **The shipped policy is a fixed average with a safety net.** The default forecast is the average of the seasonal blend
   and a recent-window Prophet. It falls back to the plain baseline only if the baseline beats it by 5% on that
   account's own history. In the end-to-end check (8 cases: 4 series, cut-offs 2015 and 2018, every third origin) the
   shipped champion averaged **8.1% error against 10.1% for the baseline, and won all 8**.
4. **The ranges are now honest, slightly on the cautious side.** The claimed 80% range was built from the champion's own
   backtest errors, widened by a 1.5x stress buffer. On unseen quarters it held **89% of the time on average, worst
   case 75%**. Earlier versions (raw error quantiles) held 41-60% in the same harsh test.
5. **The request-time fast path is weaker than the precomputed one.** Where no precomputed result exists (brand,
   region and other filtered views, or before the first retrain) the page uses the seasonal blend alone: about 8% better
   than the baseline on average but worse than it in 3 of 12 cases. Precompute covers the whole-group view only.

## What this does and does not show

- **It is US market-level data, not a dealer group.** One dealer's monthly numbers are smaller and noisier, so expect
  higher errors and wider ranges. This proves the method is sound, not that any dealer will see 8% error.
- **Shocks are hard.** 2008-2009 and the 2020-21 COVID and chip-shortage period were poorly predicted by every model.
  Ranges widen in shocks, but a forecast cannot see a crash coming, and the product should not imply it can.
- **12 cases is a small study.** The direction was consistent (0 of 12 worse), but the exact percentages will move with
  more series and cut-offs. The regression test in `tests/unit/test_champion_regression.py` guards the baseline-only
  path against getting worse; it does not run Prophet.
- **No regressors were tested** (fuel, rates, incentives), for the reason in `forecast-backtest-findings.md`: their future
  values are not known at forecast time.
- **The demand-forecasting what-if still uses the old Prophet model.** The champion ignores what-if levers; the headline
  reverts to the current model when a what-if is active, and for the 6 and 12 month views.

## What changed in the product because of this

- Default forecast: average of seasonal blend and Prophet, precomputed when models retrain (`backend/ml/champion_store.py`),
  read from a signed file on the page.
- The old single-window "accuracy" percentage is gone from the backend; the screen shows measured error from the rolling
  backtest, plus the error that 1 quarter in 10 exceeded.
- A forecast log (off by default) can record each forecast and score it against actuals, so the track record builds up
  on its own once a real account is live.
