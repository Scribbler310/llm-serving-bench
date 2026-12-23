"""Amounts are integer cents. No floats anywhere."""


def parse(text):
    """'1,234.50' -> 123450. Accepts a leading minus or accounting brackets: '(5.00)' -> -500."""
    s = text.strip().replace(",", "")
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("-()")
    whole, _, frac = s.partition(".")
    if not (whole + frac).isdigit() or len(frac) > 2:
        raise ValueError(f"not an amount: {text!r}")
    cents = int(whole or "0") * 100 + int(frac.ljust(2, "0"))
    return -cents if negative else cents


def fmt(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def split(total, weights):
    """Share `total` cents in proportion to `weights`.

    The parts always add up to `total`. Leftover cents go to the largest remainders, one each;
    on a tie the earlier weight wins. A negative total is split like its positive, negated.
    Raises ValueError when there are no weights, a weight is negative, or all are zero.
    """
    if not weights or min(weights) < 0 or sum(weights) == 0:
        raise ValueError("weights must be non-negative and not all zero")
    sign = -1 if total < 0 else 1
    shares = [divmod(abs(total) * w, sum(weights)) for w in weights]
    parts = [q for q, _ in shares]
    left = abs(total) - sum(parts)
    for i in sorted(range(len(parts)), key=lambda i: (-shares[i][1], i))[:left]:
        parts[i] += 1
    return [sign * p for p in parts]
