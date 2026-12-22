"""Lost impressions by reason, last week. Run: script --file impression_loss.py (needs impression_loss_period for exactly
that week). Real-time bidding line items only: Google gives YouTube's reasons on the DV360 screen alone."""

from dv360 import load, output, periods, totals

period = periods.last_week()
loss = load("impression_loss_period", period)
loss["reason"] = loss["reason"].replace("", "(no reason given)")
reasons = totals(loss, by="reason").sort_values("lost", ascending=False)
reasons["share_of_loss_percent"] = reasons["lost"] / reasons["lost"].sum() * 100
output(reasons, f"Lost impressions by reason, {period}")
orders = totals(loss, by=["insertion_order_id", "insertion_order", "reason"]).sort_values("lost", ascending=False)
output(orders, "By insertion order and reason")
