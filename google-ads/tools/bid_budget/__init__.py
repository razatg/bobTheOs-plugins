"""Bid and budget recommendations (bid_budget_recommend) and proposals (propose.py)."""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path
from typing import Any

from ..platform.core import *  # noqa: F403
from ..platform.data import *  # noqa: F403
from ..google_ads import *  # noqa: F403
from ..platform.presentation import *  # noqa: F403
from .propose import bid_budget_propose  # noqa: F401

def bid_budget_recommend(args: argparse.Namespace) -> None:
    profile = load_profile(required=False)
    primary_goal = args.goal or profile.get("primary_goal") or "in_app_conversions"
    cac_ceiling = float(args.cac_ceiling or profile.get("cac_ceiling", 200))
    change_pct = float(args.change_pct or profile.get("bid_budget_change_pct", 10))
    min_installs = 10
    budget_constrained_threshold = 0.90
    cpm_tolerance = 1.05
    cooldown_days = int(profile.get("bid_budget_cooldown_days", 14))

    customer_id = str(profile.get("google_ads_customer_id") or "").replace("-", "")
    trend_path, expected_windows = bid_budget_trend_path(customer_id, args.trend)
    trend_rows = read_csv(trend_path)
    validate_bid_budget_trend_rows(trend_rows, customer_id, expected_windows)

    # Load bid_budget_inputs for the same account as the validated trend.
    if args.bid_budget:
        bb_path = Path(args.bid_budget).expanduser()
    else:
        # Today's bids and budgets: a pull that reaches the trend's current week, never an older one.
        bb_path = raw_for_customer_through("bid_budget_inputs", customer_id, expected_windows[0][1])
    bb_rows = read_csv(bb_path)
    foreign_bb_accounts = sorted({
        str(row.get("customer_id", "")).replace("-", "")
        for row in bb_rows
        if str(row.get("customer_id", "")).replace("-", "") != customer_id
    })
    if foreign_bb_accounts:
        die(
            "bid_budget_inputs contains missing or foreign customer IDs: "
            + ", ".join(account or "<missing>" for account in foreign_bb_accounts[:10])
        )

    # Index bid_budget_inputs by campaign_id (sum cost over 7 days per campaign)
    bb_index: dict[str, dict] = {}
    for row in bb_rows:
        cid = str(row.get("campaign_id", "")).replace("-", "")
        if cid not in bb_index:
            bb_index[cid] = dict(row)
            bb_index[cid]["_total_cost"] = 0.0
        bb_index[cid]["_total_cost"] += number(row.get("cost", 0))

    # Build cooldown index from change_history: last CAMPAIGN/CAMPAIGN_BUDGET update per campaign. Cooldowns are a
    # safety rule, so the history must reach the trend's current week: an older one would miss recent changes.
    ch_index: dict[str, str] = {}  # campaign_id → most recent change date (ISO)
    ch_path = raw_for_customer_through("change_history", customer_id, expected_windows[0][1])
    for row in read_csv(ch_path):
        cid = str(row.get("campaign_id", "")).replace("-", "")
        rtype = row.get("change_resource_type", "").upper()
        op = row.get("operation", "").upper()
        changed_at = (row.get("changed_at", "") or "")[:10]
        if cid and op == "UPDATE" and rtype in ("CAMPAIGN", "CAMPAIGN_BUDGET") and changed_at:
            if cid not in ch_index or changed_at > ch_index[cid]:
                ch_index[cid] = changed_at

    today_str = today().isoformat()

    changes: list[dict] = []
    holds: list[dict] = []
    skipped: list[dict] = []

    for row in trend_rows:
        cid = str(row.get("campaign_id", "")).replace("-", "")
        cname = row.get("campaign_name", "")
        cstatus = row.get("campaign_status", "")

        # Detect which ISO weeks are present
        try:
            w0_iso = int(row.get("current_iso_week", 0))
            w1_iso = int(row.get("prior1_iso_week", 0))
            w2_iso = int(row.get("prior2_iso_week", 0))
        except (ValueError, TypeError):
            skipped.append({"campaign_id": cid, "campaign_name": cname, "reason": "could not read ISO week columns"})
            continue

        def _w(iso: int, col: str) -> str:
            return row.get(f"w{iso}_{col}", "0") or "0"

        w0_cost = number(_w(w0_iso, "cost"))
        w0_inst = number(_w(w0_iso, "installs"))
        w0_imp = number(_w(w0_iso, "impressions"))
        w0_conv = number(_w(w0_iso, "in_app_conversions"))
        w1_cost = number(_w(w1_iso, "cost"))
        w1_inst = number(_w(w1_iso, "installs"))
        w1_imp = number(_w(w1_iso, "impressions"))
        w1_conv = number(_w(w1_iso, "in_app_conversions"))
        w2_cost = number(_w(w2_iso, "cost"))
        w2_inst = number(_w(w2_iso, "installs"))
        w2_imp = number(_w(w2_iso, "impressions"))

        # CPI = cost / installs
        w0_cpi = w0_cost / w0_inst if w0_inst > 0 else 0.0
        w1_cpi = w1_cost / w1_inst if w1_inst > 0 else 0.0
        w2_cpi = w2_cost / w2_inst if w2_inst > 0 else 0.0
        ref_cpi = (w1_cpi + w2_cpi) / 2 if (w1_cpi > 0 and w2_cpi > 0) else 0.0

        # CPM = cost / impressions * 1000
        w0_cpm = w0_cost / w0_imp * 1000 if w0_imp > 0 else 0.0
        w1_cpm = w1_cost / w1_imp * 1000 if w1_imp > 0 else 0.0
        w2_cpm = w2_cost / w2_imp * 1000 if w2_imp > 0 else 0.0
        ref_cpm = (w1_cpm + w2_cpm) / 2 if (w1_cpm > 0 and w2_cpm > 0) else 0.0

        # Post-install conversion rate (in_app / installs) for declining conv% guard
        w0_conv_rate = w0_conv / w0_inst * 100 if w0_inst > 0 and w0_conv > 0 else 0.0
        w1_conv_rate = w1_conv / w1_inst * 100 if w1_inst > 0 and w1_conv > 0 else 0.0
        conv_rate_declining = (
            w0_conv_rate > 0 and w1_conv_rate > 0
            and w0_conv_rate < w1_conv_rate * 0.95  # >5% drop in conv%
        )

        # Read bid_budget_inputs for this campaign early — needed by CAC guard
        bb = bb_index.get(cid, {})
        target_cpa_bid = number(bb.get("target_cpa", 0))

        # CPA for CAC guard: use actual W0 CPA if available; fall back to target_cpa bid
        w0_cpa = w0_cost / w0_conv if w0_conv > 0 else 0.0
        from ...apply.guards import eligibility
        last_change = ch_index.get(cid, "")
        vol_ok, cac_ok, cooldown_ok = eligibility(
            w0_inst, w0_cpa if w0_cpa > 0 else target_cpa_bid,
            dt.date.fromisoformat(last_change) if last_change else None,
            on_date=today(), ceiling=cac_ceiling, cooldown_days=cooldown_days)
        days_since_change = (
            (dt.date.fromisoformat(today_str) - dt.date.fromisoformat(last_change)).days
            if last_change else None
        )

        cpi_pct = (w0_cpi - ref_cpi) / ref_cpi * 100 if ref_cpi > 0 else 0.0
        cpm_pct = (w0_cpm - ref_cpm) / ref_cpm * 100 if ref_cpm > 0 else 0.0

        base_info = {
            "customer_id": row.get("customer_id", ""),
            "campaign_id": cid,
            "campaign_name": cname,
            "campaign_status": cstatus,
            "current_iso_week": w0_iso,
            "w0_cpi": format_float(w0_cpi),
            "ref_cpi": format_float(ref_cpi),
            "cpi_pct_vs_ref": format_float(cpi_pct),
            "w0_cpm": format_float(w0_cpm),
            "ref_cpm": format_float(ref_cpm),
            "cpm_pct_vs_ref": format_float(cpm_pct),
            "w0_cpa": format_float(w0_cpa),
            "cac_ceiling": format_float(cac_ceiling),
            "cac_guard_passed": str(cac_ok),
            "w0_installs": format_float(w0_inst),
            "min_installs_met": str(vol_ok),
            "last_bid_budget_change_date": last_change or "unknown",
            "days_since_last_change": str(days_since_change) if days_since_change is not None else "unknown",
            "cooldown_days": str(cooldown_days),
            "cooldown_ok": str(cooldown_ok),
        }

        guidance_notes = []
        if not vol_ok:
            guidance_notes.append(f'recent install volume is below the usual {min_installs} reference')
        if not cac_ok:
            guidance_notes.append(f'acquisition cost is above the {cac_ceiling:g} reference or conversion evidence is missing')
        if not cooldown_ok:
            guidance_notes.append(f'a recent change is within the preferred {cooldown_days}-day waiting period')
        if ref_cpi == 0:
            skipped.append({"campaign_id": cid, "campaign_name": cname,
                            "reason": "insufficient prior-week data for CPI reference"})
            continue

        # Budget utilization (bb already read above for CAC guard)
        daily_budget = number(bb.get("daily_budget", 0))
        target_cpa = target_cpa_bid
        budget_id = bb.get("campaign_budget_id", "")
        actual_7d_cost = bb.get("_total_cost", w0_cost)
        utilization = actual_7d_cost / (daily_budget * 7) if daily_budget > 0 else 0.0
        budget_const = utilization >= budget_constrained_threshold

        base_info["budget_utilization_pct"] = format_float(utilization * 100)
        base_info["budget_constrained"] = str(budget_const)
        base_info["w0_conv_rate_pct"] = format_float(round(w0_conv_rate, 2))
        base_info["w1_conv_rate_pct"] = format_float(round(w1_conv_rate, 2))
        base_info["conv_rate_declining"] = str(conv_rate_declining)
        base_info["current_target_cpa"] = format_float(target_cpa)
        base_info["current_daily_budget"] = format_float(daily_budget)
        base_info["campaign_budget_id"] = budget_id

        cpi_lower = w0_cpi < ref_cpi
        cpm_lower_or_same = w0_cpm <= ref_cpm * cpm_tolerance

        if cpi_lower and cpm_lower_or_same:
            # Conv% declining overrides any increase — more volume won't convert
            if conv_rate_declining:
                holds.append({**base_info,
                              "reason": (f"CPI efficient but post-install conv% declining "
                                         f"({w1_conv_rate:.1f}%% → {w0_conv_rate:.1f}%%) — "
                                         f"more installs won't convert until quality improves; hold")})
                continue
            if budget_const:
                action = "increase_bid_and_budget"
                rationale = (f"W{w0_iso} CPI {w0_cpi:.2f} is {abs(cpi_pct):.1f}%% below ref, "
                             f"CPM flat/lower, budget constrained — scale bid+budget")
            else:
                action = "increase_bid"
                rationale = (f"W{w0_iso} CPI {w0_cpi:.2f} is {abs(cpi_pct):.1f}%% below ref, "
                             f"CPM flat/lower, budget headroom available — scale bid")
            forecast = f"Higher spend and volume; CPI may edge up slightly toward target"
        elif cpi_lower and not cpm_lower_or_same:
            holds.append({**base_info,
                          "reason": f"CPM rising {cpm_pct:.1f}%% — CPI improvement is likely temporary; hold"})
            continue
        elif not cpi_lower and cpm_lower_or_same:
            holds.append({**base_info,
                          "reason": f"CPI worsening but CPM improving {abs(cpm_pct):.1f}%% — buying getting cheaper; wait"})
            continue
        else:
            if budget_const:
                action = "decrease_bid_and_budget"
                rationale = (f"W{w0_iso} CPI {w0_cpi:.2f} is {abs(cpi_pct):.1f}%% above ref, "
                             f"CPM also up, budget constrained — protect efficiency")
            else:
                action = "decrease_bid"
                rationale = (f"W{w0_iso} CPI {w0_cpi:.2f} is {abs(cpi_pct):.1f}%% above ref, "
                             f"CPM also up — tighten bid to protect CPI")
            forecast = f"Lower spend and volume; CPI should improve toward target"

        new_tgt = new_bgt = None
        if "bid" in action and target_cpa > 0:
            new_tgt = target_cpa * (1 + change_pct / 100) if "increase" in action else target_cpa * (1 - change_pct / 100)
        if "budget" in action and daily_budget > 0:
            new_bgt = daily_budget * (1 + change_pct / 100) if "increase" in action else daily_budget * (1 - change_pct / 100)

        if guidance_notes:
            rationale += '. Review guidance: ' + '; '.join(guidance_notes)
        changes.append({
            **base_info,
            "action": action,
            "rationale": rationale,
            "forecast": forecast,
            "proposed_target_cpa": format_float(new_tgt) if new_tgt else "",
            "proposed_daily_budget": format_float(new_bgt) if new_bgt else "",
        })

    # Print summary
    current_iso = trend_rows[0].get("current_iso_week", "?") if trend_rows else "?"
    print(f"\nBid/Budget Recommendations — W{current_iso}")
    print(f"  {len(changes)} changes  |  {len(holds)} holds  |  {len(skipped)} skipped\n")
    if changes:
        hdr = f"  {'Campaign':<45}  {'Action':<26}  {'Cur tCPA':>10}  {'New tCPA':>10}  {'Cur Bgt':>10}  {'New Bgt':>10}"
        print(hdr)
        print("  " + "─" * (len(hdr) - 2))
        for c in changes:
            print(
                f"  {c['campaign_name']:<45}  {c['action']:<26}  "
                f"{_fmt_display(c['current_target_cpa'], 'cost', _currency_symbol(profile.get('currency', '')))  :>10}  "
                f"{_fmt_display(c.get('proposed_target_cpa', 'NA'), 'cost', _currency_symbol(profile.get('currency', ''))):>10}  "
                f"{_fmt_display(c['current_daily_budget'], 'cost', _currency_symbol(profile.get('currency', ''))):>10}  "
                f"{_fmt_display(c.get('proposed_daily_budget', 'NA'), 'cost', _currency_symbol(profile.get('currency', ''))):>10}"
            )
            if 'Review guidance:' in c['rationale']:
                print('    ' + c['rationale'].split('Review guidance:', 1)[1].strip())

    if args.dry_run:
        print("\n[dry-run] no files written")
        return

    # Write CSV
    customer = customer_id or "unknown"
    date_str = today().isoformat()
    csv_path = Path(args.output).expanduser() if args.output else (
        account_processed_dir(customer, "bid-budget-recs") / f"{customer}_{date_str}.csv"
    )
    all_rows = [{**c, **{k: "" for k in BID_BUDGET_REC_COLUMNS if k not in c}} for c in changes]
    write_csv(csv_path, all_rows, BID_BUDGET_REC_COLUMNS)
    print(f"\nSaved for this account: {csv_path}\nTo propose them, or your own version of this file: "
          f"bid-budget-propose --changes {csv_path}")


__all__ = [name for name in globals() if not name.startswith("__")]
