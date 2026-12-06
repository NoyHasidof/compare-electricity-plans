# Interval calculator

Use the calculator for one meter with a common flat base energy price and one discount rate per offer. It handles cash discounts, eligible windows, holiday exclusions, capped monthly credits, redemption fractions, and incremental fees. Model time-of-use base prices, tiers, several discount rates within one plan, introductory rates, or non-calendar credit cycles separately.

## Input and invocation

Run `python3 scripts/compare_intervals.py READINGS.csv RULES.json --format iec` from the skill directory for the Israel Electric Corporation Hebrew interval CSV. The parser recognizes its labeled table after the private header and reads the consumption kWh column. If the file's structure differs, inspect it and normalize a single meter first. For other sources, set `--format normalized` and create a UTF-8 CSV with the header `interval_start,kwh`. Use ISO local timestamps at the beginning of each interval and consumption in kWh for that interval. Convert cumulative reads to deltas only when their meter continuity, units and reset handling are established.

The calendar grid uses unique local labels and assumes the declared cadence throughout. If a file uses explicit offsets, has repeated fall-back labels, or omits spring-forward slots, preserve both actual instants, convert to the utility's billing clock and use a timezone-aware computation when that clock cannot be represented by this input. Do not discard plausible daylight-saving records to satisfy the parser. Check all format assumptions and reconcile invoice totals.

Supply JSON in scratch with the same currency and tax basis for the base rate, fees and caps. The following figures are fictional.

```json
{
  "start": "2025-03-01",
  "end": "2025-12-01",
  "interval_minutes": 15,
  "base_rate": 0.63,
  "weekend_days": ["Fri", "Sat"],
  "baseline": "current",
  "plans": [
    {"name": "current", "discount": 0.20, "windows": [
      {"days": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "start": "23:00", "end": "07:00"}
    ]},
    {"name": "fixed", "discount": 0.07, "one_time_fee": 0},
    {"name": "weekday_nights", "discount": 0.21, "windows": [
      {"days": ["Sun", "Mon", "Tue", "Wed", "Thu"], "start": "23:00", "end": "07:00"}
    ], "excluded_start_dates": ["2025-10-01"]},
    {"name": "rewards", "discount": 0.10, "monthly_fee": 3,
     "credit": {"monthly_cap": 50, "redemption": 0.90}}
  ]
}
```

- Specify date boundaries on the first day of a month. The start is inclusive and the end is exclusive. Rerun with a different range for the before/after or same-season comparison. Months are calendar months.
- Omit `windows` for a 24/7 rate. Specify weekdays with the English three-letter abbreviations shown above. All ranges are half-open and start/end must align to the input cadence. For a crossing-midnight window, weekdays refer to its start date, so Sunday 23:00 through Monday 06:45 qualifies for a Sunday window at 15-minute cadence. For calendar-day restrictions, use separate `00:00`–`07:00` and `23:00`–`24:00` windows with the relevant days. Overlapping windows qualify once.
- Use `excluded_dates` to remove actual calendar dates or `excluded_start_dates` to remove windows anchored on specific start dates. Match the contract's handling of holidays and eves. Omit a credit block for cash discounts. Set `discount` to 0 for an undiscounted comparison.
- The base rate and the modeled savings exclude charges common to all offers. Enter plan-specific fees, using zero for an already-paid or inapplicable fee. Outputs include costs with and without one-time fees. Include shared fixed charges separately only when reporting the complete bill. For a credit, the tool reports both the earned amount and its modeled economic value. Cash cost before redeeming credits is the reported net cost plus the credit value.
- Treat any missing intervals as incomplete coverage. Check month-level counts and the export's endpoints before using estimated savings. The tool computes with present readings and configured fees and does not fill gaps. Round currency at presentation, after comparing unrounded results.
