#!/usr/bin/env python3
"""Compare verified plan rules on one household's local-time interval readings."""

import argparse
import calendar
import csv
import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

DAY_INDEX = {name: i for i, name in enumerate(calendar.day_abbr)}
IEC_HEADER = ["קוד ומספר מונה", "סוג מונה", "תאריך", "מועד תחילת הפעימה"]


def number(value, label, maximum=math.inf):
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= maximum:
        raise ValueError(f"Invalid {label}: expected a finite number in range")
    return result


def minute(value):
    if value == "24:00":
        return 1440
    time = datetime.strptime(value, "%H:%M").time()
    return time.hour * 60 + time.minute


@dataclass(frozen=True)
class Window:
    days: frozenset
    start: int
    end: int

    @classmethod
    def from_config(cls, config, cadence):
        days = frozenset(DAY_INDEX[name] for name in config["days"])
        start, end = minute(config["start"]), minute(config["end"])
        if not days or start >= 1440 or end == start or start % cadence or end % cadence:
            raise ValueError("A window must have valid days and distinct, cadence-aligned endpoints")
        return cls(days, start, end)

    def anchor(self, day, slot):
        if self.start < self.end:
            return day if self.start <= slot < self.end else None
        if slot >= self.start:
            return day
        if slot < self.end:
            return day - timedelta(days=1)
        return None


@dataclass(frozen=True)
class Plan:
    name: str
    discount: float
    windows: tuple | None
    excluded_dates: frozenset
    excluded_start_dates: frozenset
    monthly_fee: float
    one_time_fee: float
    monthly_credit_cap: float | None
    redemption: float

    @classmethod
    def from_config(cls, config, cadence):
        allowed = {
            "name", "discount", "windows", "excluded_dates", "excluded_start_dates",
            "monthly_fee", "one_time_fee", "credit",
        }
        if config.keys() - allowed:
            raise ValueError("Unrecognized plan fields")
        window_rules = config.get("windows")
        windows = None if window_rules is None else tuple(
            Window.from_config(rule, cadence) for rule in window_rules
        )
        credit = config.get("credit")
        if credit is not None and set(credit) != {"monthly_cap", "redemption"}:
            raise ValueError("A credit plan requires monthly_cap and redemption")
        return cls(
            config["name"],
            number(config["discount"], "discount", 1),
            windows,
            frozenset(map(date.fromisoformat, config.get("excluded_dates", []))),
            frozenset(map(date.fromisoformat, config.get("excluded_start_dates", []))),
            number(config.get("monthly_fee", 0), "monthly fee"),
            number(config.get("one_time_fee", 0), "one-time fee"),
            None if credit is None else number(credit["monthly_cap"], "monthly credit cap"),
            1 if credit is None else number(credit["redemption"], "credit redemption", 1),
        )

    def qualifies(self, day, slot):
        if day in self.excluded_dates:
            return False
        if self.windows is None:
            return day not in self.excluded_start_dates
        for window in self.windows:
            anchor = window.anchor(day, slot)
            if anchor and anchor.weekday() in window.days and anchor not in self.excluded_start_dates:
                return True
        return False

    def apply(self, eligible_kwh, rate):
        amount = eligible_kwh * rate * self.discount
        if self.monthly_credit_cap is None:
            return amount, 0.0
        return 0.0, min(amount, self.monthly_credit_cap)


def normalized_row(row):
    local, kwh = row
    timestamp = datetime.fromisoformat(local)
    if timestamp.tzinfo is not None:
        raise ValueError("Use local interval starts with unique labels. See calculator notes for DST")
    return timestamp, kwh


def iec_rows(reader):
    """Find the labeled table after the utility export's private metadata."""
    for row in reader:
        if [cell.strip() for cell in row[:4]] == IEC_HEADER:
            if len(row) < 5 or 'קוט' not in row[4] or 'צריכה' not in row[4]:
                raise ValueError("Could not identify the IEC interval kWh column")
            break
    else:
        raise ValueError("Could not find the IEC interval header")
    meter = None
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        identifier, kind, day, start, kwh = (cell.strip() for cell in row[:5])
        if kind != "צריכה" or not identifier or meter not in (None, identifier):
            raise ValueError("Filter the export to one consumption meter before comparing")
        meter = identifier
        yield datetime.strptime(f"{day} {start}", "%d/%m/%Y %H:%M"), kwh


def read_usage(path, input_format, cadence, start, end, plans, weekend_days):
    months = {}
    last_month = (end - timedelta(days=1)).date()
    month = start.date()
    while month <= last_month:
        key = month.strftime("%Y-%m")
        slots = calendar.monthrange(month.year, month.month)[1] * 1440 // cadence
        months[key] = {"expected": slots, "seen": 0, "profile": Counter(), "eligible": Counter()}
        month = (month + timedelta(days=32)).replace(day=1)
    seen = set()
    first_data = last_data = None
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        if input_format == "iec":
            readings = iec_rows(reader)
        else:
            header = next(reader, [])
            if header != ["interval_start", "kwh"]:
                raise ValueError("Expected normalized CSV header interval_start,kwh")
            readings = (normalized_row(row) for row in reader if row)
        for timestamp, raw_kwh in readings:
            first_data = timestamp if first_data is None else min(first_data, timestamp)
            last_data = timestamp if last_data is None else max(last_data, timestamp)
            if not start <= timestamp < end:
                continue
            slot = timestamp.hour * 60 + timestamp.minute
            if slot % cadence or timestamp.second or timestamp.microsecond or timestamp in seen:
                raise ValueError(f"Duplicate or off-grid interval: {timestamp.isoformat()}")
            seen.add(timestamp)
            kwh = number(raw_kwh, "interval kWh")
            day = timestamp.date()
            month = months[day.strftime("%Y-%m")]
            month["seen"] += 1
            month["profile"]["total"] += kwh
            bucket = "night" if slot < 420 or slot >= 1380 else "daytime"
            month["profile"][bucket] += kwh
            if day.weekday() in weekend_days:
                month["profile"]["weekend"] += kwh
            for plan in plans:
                if plan.qualifies(day, slot):
                    month["eligible"][plan.name] += kwh
    if not seen:
        raise ValueError("No readings in the requested period")
    return months, first_data, last_data


def rounded(values):
    return {name: round(value, 6) for name, value in values.items()}


def compare(path, config, input_format):
    start, end = (datetime.combine(date.fromisoformat(config[key]), datetime.min.time())
                  for key in ("start", "end"))
    cadence = config["interval_minutes"]
    if start >= end or start.day != 1 or end.day != 1:
        raise ValueError("Use an inclusive start and exclusive end on month boundaries")
    if type(cadence) is not int or cadence <= 0 or 1440 % cadence:
        raise ValueError("interval_minutes must be a positive integer that divides 1440")
    rate = number(config["base_rate"], "base rate")
    if rate == 0:
        raise ValueError("base_rate must be positive")
    plans = [Plan.from_config(item, cadence) for item in config["plans"]]
    names = [plan.name for plan in plans]
    if len(names) != len(set(names)) or config["baseline"] not in names:
        raise ValueError("Use unique plan names and select one as the baseline")
    weekend_days = frozenset(DAY_INDEX[day] for day in config["weekend_days"])
    months, first_data, last_data = read_usage(path, input_format, cadence, start, end, plans, weekend_days)
    eligible_totals = Counter()
    monthly = {}
    costs = {plan.name: Counter() for plan in plans}
    profile = Counter()
    for name, month in months.items():
        profile.update(month["profile"])
        eligible_totals.update(month["eligible"])
        monthly[name] = {
            "expected_intervals": month["expected"],
            "actual_intervals": month["seen"],
            "usage_kwh": rounded(month["profile"]),
            "eligible_kwh": rounded({plan.name: month["eligible"][plan.name] for plan in plans}),
        }
        for plan in plans:
            cash, earned = plan.apply(month["eligible"][plan.name], rate)
            costs[plan.name].update({
                "cash_discount": cash,
                "credit_earned": earned,
                "credit_value": earned * plan.redemption,
                "monthly_fees": plan.monthly_fee,
            })
    base_cost = profile["total"] * rate
    for plan in plans:
        amounts = costs[plan.name]
        ongoing = base_cost - amounts["cash_discount"] - amounts["credit_value"] + amounts["monthly_fees"]
        amounts.update({
            "eligible_kwh": eligible_totals[plan.name],
            "energy_and_plan_cost": ongoing,
            "cost_including_one_time_fee": ongoing + plan.one_time_fee,
            "one_time_fee": plan.one_time_fee,
        })
    baseline_costs = costs[config["baseline"]]
    for amounts in costs.values():
        amounts.update({
            "savings_vs_baseline": baseline_costs["energy_and_plan_cost"] - amounts["energy_and_plan_cost"],
            "savings_vs_baseline_with_one_time_fee": baseline_costs["cost_including_one_time_fee"]
            - amounts["cost_including_one_time_fee"],
        })
    return {
        "start_inclusive": start.date().isoformat(),
        "end_exclusive": end.date().isoformat(),
        "first_file_interval": first_data.isoformat(),
        "last_file_interval": last_data.isoformat(),
        "missing_intervals": sum(item["expected"] - item["seen"] for item in months.values()),
        "usage_kwh": rounded(profile),
        "energy_cost_before_discounts": round(base_cost, 6),
        "months": monthly,
        "plans": {name: rounded(amounts) for name, amounts in costs.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("readings", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--format", choices=["normalized", "iec"], default="normalized")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        result = compare(args.readings, config, args.format)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, f"Cannot compare intervals: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
