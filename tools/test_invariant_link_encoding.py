"""Cases for snapshot.norm_url: which addresses are one page to the checks on links and documents.

    python3 -I tools/test_invariant_link_encoding.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import snapshot  # noqa: E402

SHOP = "https://suchiyurc.com/products/12-"
PLAIN = SHOP + "\u6d4b\u8bd5\u6dfb\u52a0\u7684\u4ea7\u54c1\u540d\u79f0.html"
ESCAPED = SHOP + "%E6%B5%8B%E8%AF%95%E6%B7%BB%E5%8A%A0%E7%9A%84%E4%BA%A7%E5%93%81%E5%90%8D%E7%A7%B0.html"


def same(a, b):
    return snapshot.norm_url(a) == snapshot.norm_url(b)


def test_escaped_and_plain_letters_are_one_page():
    assert same(PLAIN, ESCAPED)
    assert same(ESCAPED, ESCAPED.lower())
    assert same("https://a.example/tires-%282%29%3A-front", "https://a.example/tires-(2):-front")
    assert same("https://a.example/p?name=%C3%A9t%C3%A9", "http://www.a.example/p?name=\u00e9t\u00e9")


def test_an_escaped_delimiter_is_no_delimiter():
    assert not same("https://a.example/1%2F10", "https://a.example/1/10")
    assert not same("https://a.example/p?q=a%26b=1", "https://a.example/p?q=a&b=1")
    assert not same("https://a.example/100%25", "https://a.example/100%2525")


def test_other_pages_stay_apart():
    assert not same(PLAIN, PLAIN.replace("12-", "13-"))
    assert not same("https://a.example/Part", "https://a.example/part")


def test_a_unique_link_check_sees_both_spellings():
    db = snapshot.connect()
    count = "SELECT count(DISTINCT norm_url(column1)) FROM (VALUES (?), (?))"
    assert db.execute(count, (PLAIN, ESCAPED)).fetchone() == (1,)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
