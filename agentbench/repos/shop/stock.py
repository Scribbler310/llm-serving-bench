class OutOfStock(Exception):
    pass


class Stock:
    def __init__(self, on_hand=None):
        self.on_hand = dict(on_hand or {})
        self._held = {}  # order id -> {sku: qty}

    def available(self, sku):
        """Units that can still be promised: on the shelf and not held for an order."""
        return self.on_hand.get(sku, 0) - sum(held.get(sku, 0) for held in self._held.values())

    def hold(self, order_id, lines):
        """Hold every line of an order, or none of them."""
        for sku, qty in lines.items():
            if qty > self.available(sku):
                raise OutOfStock(sku)
        held = self._held.setdefault(order_id, {})
        for sku, qty in lines.items():
            held[sku] = held.get(sku, 0) + qty

    def release(self, order_id):
        """Give an order's held units back."""
        self._held.pop(order_id, None)

    def ship(self, order_id):
        """The held units leave the building."""
        for sku, qty in self._held.pop(order_id).items():
            self.on_hand[sku] -= qty
