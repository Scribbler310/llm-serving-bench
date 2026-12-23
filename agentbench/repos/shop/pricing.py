from dataclasses import dataclass


def percent(cents, pct):
    """pct percent of cents, half a cent rounds up."""
    return (cents * pct + 50) // 100


def tier_price(qty, tiers):
    """Unit price for `qty` units.

    `tiers` is a list of (minimum quantity, unit price) in any order. The tier with the highest
    minimum that `qty` reaches applies. Raises ValueError when qty is below 1 or reaches no tier.
    """
    if qty < 1:
        raise ValueError("quantity must be at least 1")
    reached = [t for t in tiers if t[0] <= qty]
    if not reached:
        raise ValueError(f"no price for {qty} units")
    return max(reached)[1]


@dataclass(frozen=True)
class BuyGetFree:
    """Of every `buy` + `free` units of a product, `free` are free. Buy 2 get 1: 3 units cost 2."""

    sku: str
    buy: int
    free: int = 1

    def discount(self, qty, unit_price):
        return qty // (self.buy + self.free) * self.free * unit_price


def subtotal(lines, prices, offers=()):
    """`lines` is {sku: qty}, `prices` is {sku: tiers}. Offers apply on top of the tier price."""
    total = 0
    for sku, qty in lines.items():
        unit = tier_price(qty, prices[sku])
        total += qty * unit - sum(o.discount(qty, unit) for o in offers if o.sku == sku)
    return total
