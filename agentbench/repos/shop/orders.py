from pricing import subtotal


class WrongState(Exception):
    pass


class Shop:
    def __init__(self, stock, prices, offers=()):
        self.stock = stock
        self.prices = prices
        self.offers = offers
        self.orders = {}

    def place(self, order_id, lines):
        """Hold the stock, fix the price and return it."""
        if order_id in self.orders:
            raise WrongState(f"{order_id} already exists")
        total = subtotal(lines, self.prices, self.offers)
        self.stock.hold(order_id, lines)
        self.orders[order_id] = {"lines": dict(lines), "total": total, "state": "placed"}
        return total

    def _move(self, order_id, state):
        order = self.orders[order_id]
        if order["state"] != "placed":
            raise WrongState(f"{order_id} is {order['state']}")
        order["state"] = state

    def cancel(self, order_id):
        self._move(order_id, "cancelled")
        self.stock.release(order_id)

    def ship(self, order_id):
        self._move(order_id, "shipped")
        self.stock.ship(order_id)
