"""Cases for rules.is_page_of_another_number: which RC Scrapyard pages belong to a car by the number in their address.

    python3 -I tools/test_invariant_page_number.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import rules  # noqa: E402

TT = "brand/thunder-tiger"


def other(page, number, numbers=(), brand=TT):
    return rules.is_page_of_another_number(f"https://www.rcscrapyard.net/{page}.htm", number, numbers, brand)


def test_a_colour_of_the_car_is_the_car():
    assert not other("thunder-tiger-ts-2e-6580-f281", "6580-F")
    assert not other("thunder-tiger-ts-4e-v2-6524-f", "6524")


def test_another_version_is_another_car():
    assert other("thunder-tiger-phoenix-st-6525-k10", "6525")
    assert other("thunder-tiger-ts-2e-6580-a281", "6580")
    assert other("thunder-tiger-truck-6538-acf4", "6538")
    assert other("thunder-tiger-truck-6538-s", "6538")


def test_a_number_the_car_states_is_its_own():
    assert not other("thunder-tiger-phoenix-st-ii-6539-k10", "6539", ["6539-K10"])


def test_digits_that_go_on_are_another_number():
    assert other("hpi-cup-racer-datsun-510-100595", "10059", brand="brand/hpi")
    assert other("hpi-car-1234-f56", "1234-F5", brand="brand/hpi")
    assert not other("hpi-cup-racer-datsun-510-100595", "100595", brand="brand/hpi")
    assert not other("thunder-tiger-tractor-truck", "6718")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
