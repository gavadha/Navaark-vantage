#!/usr/bin/env python3
"""Add the four missing national channels (Publix, H-E-B, Wegmans, Sam's
Club) to the national-scale demo brand (Summit Ridge Foods, 10,000 doors).

The demo is fictional sample data, so the new channels are invented the
same way the rest of it is. The redistribution keeps every quoted figure
true by moving shares of the EXISTING totals, never changing a total:

  * total doors stay 10,000 (doors move from the 7 existing store
    channels to the 4 new ones)
  * total sales stay $63,326,795.74 over 52 weeks
  * total store units stay 15,417,327, so store-only velocity stays 29.6
  * total deductions, total prior-year sales and the 4-week forecast total
    ($4,760,195) stay exactly the same

Method, per week: the 4 new channels take a fixed share of that week's
store-channel units, sales, prior-year sales and deductions (Publix 4.5%,
H-E-B 1.5%, Wegmans 0.5%, Sam's Club 1.5% = 8% together). The 7 existing
store channels keep 92% of their own units, sales, prior-year sales and
deductions. Integer splits use largest-remainder allocation, so every
weekly total reconciles exactly. velocity_upsw is recomputed as
units / doors for every store channel. inventory_on_hand follows the
existing pattern (units x weeks_of_supply x 0.95). in_stock_pct, otif_pct
and weeks_of_supply for the new channels are the unit-weighted average
of the store channels that week. Amazon / DTC / Distributor rows are
untouched.

After this runs, re-run tools/generate-stores.py: it regenerates the
store samples and per-channel product splits from the new weekly rows
and asserts they reconcile to $0.

Deterministic: no randomness. Re-running on already-converted data is a
no-op for the weekly rows (the new channels already exist).

Usage:  python3 tools/add-national-channels.py
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Doors move from the existing store channels to the new ones.
DOOR_CHANGES = {
    "Walmart": 3800,
    "Target": 1800,
    "Kroger": 1200,
    "Whole Foods": 450,
    "Sprouts": 350,
    "Costco": 600,
    "CVS": 1000,
}
NEW_CHANNELS = {
    # name: (doors, colour, share of store units/sales per week)
    "Publix": (450, "#009444", 0.045),
    "H-E-B": (150, "#e4002b", 0.015),
    "Wegmans": (50, "#b7791f", 0.005),
    "Sam's Club": (150, "#00a0dc", 0.015),
}
STORE_CHANNELS = list(DOOR_CHANGES)          # the 7 existing store channels
NEW_NAMES = list(NEW_CHANNELS)               # the 4 new store channels
TAKE = sum(v[2] for v in NEW_CHANNELS.values())   # 0.08


def largest_remainder(total, weights):
    """Split integer `total` by `weights` (summing to 1) so the parts sum
    exactly to `total`. Largest-remainder method."""
    wsum = sum(weights)
    weights = [w / wsum for w in weights]
    raw = [total * w for w in weights]
    parts = [int(x) for x in raw]
    leftover = total - sum(parts)
    order = sorted(range(len(weights)), key=lambda i: (raw[i] - parts[i]), reverse=True)
    for i in order[:leftover]:
        parts[i] += 1
    return parts


def cents(x):
    return int(round(x * 100))


def main():
    cfg_path = os.path.join(ROOT, "brands", "national-scale", "config.json")
    data_path = os.path.join(ROOT, "brands", "national-scale", "data.json")
    config = json.load(open(cfg_path))
    data = json.load(open(data_path))
    weekly = data["weekly"]

    # --- snapshot the totals we must not change ---------------------------
    before = {
        "sales_c": sum(cents(r["sales"]) for r in weekly),
        "units": sum(r["units"] for r in weekly),
        "py_c": sum(cents(r["prior_year_sales"]) for r in weekly),
        "ded_c": sum(cents(r["deductions"]) for r in weekly),
        "forecast_c": sum(cents(f["next_4w_sales_forecast"]) for f in data["forecast_next_4w"]),
    }
    store_units_before = sum(r["units"] for r in weekly if r["channel"] in STORE_CHANNELS)
    doors_before = sum(c["stores"] for c in config["channels"] if c["name"] in STORE_CHANNELS)

    # --- config: new door counts + new channels ---------------------------
    for ch in config["channels"]:
        if ch["name"] in DOOR_CHANGES:
            ch["stores"] = DOOR_CHANGES[ch["name"]]
    store_channels = [c for c in config["channels"] if c["name"] in STORE_CHANNELS]
    rest = [c for c in config["channels"] if c["name"] not in STORE_CHANNELS]
    new_channels = [
        {"name": name, "color": NEW_CHANNELS[name][1], "stores": NEW_CHANNELS[name][0]}
        for name in NEW_NAMES
    ]
    config["channels"] = store_channels + new_channels + rest
    for name in NEW_NAMES:
        config["channel_colors"][name] = NEW_CHANNELS[name][1]
    doors_after = sum(c["stores"] for c in config["channels"] if c["stores"] > 1)
    assert doors_after == 10000, doors_after

    doors = {c["name"]: c["stores"] for c in config["channels"]}

    # --- weekly rows: redistribute each week across 11 store channels ------
    by_week = {}
    for r in weekly:
        by_week.setdefault(r["week"], []).append(r)

    new_rows = []
    for week in sorted(by_week):
        rows = by_week[week]
        store_rows = [r for r in rows if r["channel"] in STORE_CHANNELS]
        other_rows = [r for r in rows if r["channel"] not in STORE_CHANNELS]
        su = sum(r["units"] for r in store_rows)
        ss_c = sum(cents(r["sales"]) for r in store_rows)
        sp_c = sum(cents(r["prior_year_sales"]) for r in store_rows)
        sd_c = sum(cents(r["deductions"]) for r in store_rows)

        # weights: existing channels keep 92% of their own share, new ones
        # take their fixed share of the week's store total.
        u_w = [0.92 * (r["units"] / su) for r in store_rows] + [NEW_CHANNELS[n][2] for n in NEW_NAMES]
        s_w = [0.92 * (cents(r["sales"]) / ss_c) for r in store_rows] + [NEW_CHANNELS[n][2] for n in NEW_NAMES]
        p_w = [0.92 * (cents(r["prior_year_sales"]) / sp_c) for r in store_rows] + [NEW_CHANNELS[n][2] for n in NEW_NAMES]
        d_w = [0.92 * (cents(r["deductions"]) / sd_c) for r in store_rows] + [NEW_CHANNELS[n][2] for n in NEW_NAMES]
        units_parts = largest_remainder(su, u_w)
        sales_parts = largest_remainder(ss_c, s_w)
        py_parts = largest_remainder(sp_c, p_w)
        ded_parts = largest_remainder(sd_c, d_w)

        # unit-weighted weekly averages for the new channels' rate fields
        def wavg(field):
            return sum(r[field] * r["units"] for r in store_rows) / su

        w_in_stock = round(wavg("in_stock_pct"), 1)
        w_otif = round(wavg("otif_pct"), 1)
        w_wos = round(wavg("weeks_of_supply"), 1)

        names = STORE_CHANNELS + NEW_NAMES
        for i, name in enumerate(names):
            if i < len(store_rows):
                r = dict(store_rows[i])
            else:
                base = store_rows[0]
                r = {
                    "week": base["week"],
                    "walmart_week": base["walmart_week"],
                    "week_start": base["week_start"],
                    "channel": name,
                }
            r["channel"] = name
            r["units"] = units_parts[i]
            r["sales"] = sales_parts[i] / 100
            r["prior_year_sales"] = py_parts[i] / 100
            r["deductions"] = ded_parts[i] / 100
            r["velocity_upsw"] = round(units_parts[i] / doors[name], 2)
            if i >= len(store_rows):
                r["in_stock_pct"] = w_in_stock
                r["otif_pct"] = w_otif
                r["weeks_of_supply"] = w_wos
            r["inventory_on_hand"] = int(round(r["units"] * r["weeks_of_supply"] * 0.95))
            new_rows.append(r)
        new_rows.extend(other_rows)

    # keep the file's row order: week, then the config channel order
    order = {c["name"]: i for i, c in enumerate(config["channels"])}
    new_rows.sort(key=lambda r: (r["week"], order[r["channel"]]))
    data["weekly"] = new_rows

    # --- forecast: same 8% take, same total -------------------------------
    fc = data["forecast_next_4w"]
    store_fc = [f for f in fc if f["channel"] in STORE_CHANNELS]
    store_fc_c = sum(cents(f["next_4w_sales_forecast"]) for f in store_fc)
    f_w = [0.92 * (cents(f["next_4w_sales_forecast"]) / store_fc_c) for f in store_fc] + \
          [NEW_CHANNELS[n][2] for n in NEW_NAMES]
    f_parts = largest_remainder(store_fc_c, f_w)
    for f, part in zip(store_fc, f_parts[:len(store_fc)]):
        f["next_4w_sales_forecast"] = part / 100
    for name, part in zip(NEW_NAMES, f_parts[len(store_fc):]):
        fc.append({
            "channel": name,
            "next_4w_sales_forecast": part / 100,
            "confidence": "Moderate \u2014 trend + seasonality, 4-week horizon",
            "risk": "Stable",
        })

    json.dump(config, open(cfg_path, "w"), indent=2)
    json.dump(data, open(data_path, "w"), indent=2)

    # --- verify nothing moved ----------------------------------------------
    after = {
        "sales_c": sum(cents(r["sales"]) for r in data["weekly"]),
        "units": sum(r["units"] for r in data["weekly"]),
        "py_c": sum(cents(r["prior_year_sales"]) for r in data["weekly"]),
        "ded_c": sum(cents(r["deductions"]) for r in data["weekly"]),
        "forecast_c": sum(cents(f["next_4w_sales_forecast"]) for f in data["forecast_next_4w"]),
    }
    store_units_after = sum(r["units"] for r in data["weekly"] if r["channel"] in STORE_CHANNELS + NEW_NAMES)
    velocity = store_units_after / 10000 / 52
    for k in before:
        assert after[k] == before[k], (k, before[k], after[k])
    assert store_units_after == store_units_before, (store_units_after, store_units_before)
    assert doors_before == doors_after == 10000
    print("OK totals unchanged: sales $%s units %s velocity %.1f doors %s" % (
        f"{after['sales_c']/100:,.2f}", f"{after['units']:,}", velocity, doors_after))
    print("forecast total $%s (was $%s)" % (
        f"{after['forecast_c']/100:,.2f}", f"{before['forecast_c']/100:,.2f}"))
    for name in STORE_CHANNELS + NEW_NAMES:
        rows = [r for r in data["weekly"] if r["channel"] == name]
        avg_v = sum(r["velocity_upsw"] for r in rows) / len(rows)
        print("  %-12s doors %5d  sales $%12s  units %9s  avg velocity %.1f" % (
            name, doors[name], f"{sum(r['sales'] for r in rows):,.0f}",
            f"{sum(r['units'] for r in rows):,}", avg_v))


if __name__ == "__main__":
    main()
