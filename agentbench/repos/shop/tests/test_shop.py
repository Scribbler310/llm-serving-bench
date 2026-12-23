import pytest
from orders import Shop, WrongState
from pricing import BuyGetFree, percent, subtotal
from stock import OutOfStock, Stock

PRICES = {"tea": [(1, 500), (10, 450)], "cup": [(1, 800)]}


def shop():
    return Shop(Stock({"tea": 20, "cup": 3}), PRICES, [BuyGetFree("cup", 2)])


def test_percent():
    assert percent(999, 10) == 100


def test_subtotal():
    assert subtotal({"tea": 2, "cup": 1}, PRICES) == 1800
    assert subtotal({"cup": 3}, PRICES, [BuyGetFree("cup", 2)]) == 1600


def test_place_and_cancel():
    s = shop()
    assert s.place("o1", {"cup": 2}) == 1600
    assert s.stock.available("cup") == 1
    with pytest.raises(OutOfStock):
        s.place("o2", {"cup": 2})
    s.cancel("o1")
    assert s.stock.available("cup") == 3


def test_ship():
    s = shop()
    s.place("o1", {"tea": 5})
    s.ship("o1")
    assert s.stock.on_hand["tea"] == 15
    with pytest.raises(WrongState):
        s.cancel("o1")
