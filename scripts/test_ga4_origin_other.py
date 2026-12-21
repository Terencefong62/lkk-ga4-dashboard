#!/usr/bin/env python3
import unittest

from fetch_product_origin import _referrer_key, referrer_class
from ga4_origin_other import OriginOtherError, parse_origin_other_request


class OriginOtherParseTest(unittest.TestCase):
    def test_product_other_classification(self):
        self.assertEqual(referrer_class("https://hk.lkk.com/recipes/oyster-sauce-chicken"), "recipe")
        self.assertEqual(referrer_class("https://hk.lkk.com/products"), "listing")
        self.assertEqual(referrer_class("https://hk.lkk.com/"), "other")
        self.assertEqual(_referrer_key("https://www.google.com/"), "www.google.com")
        self.assertEqual(_referrer_key("https://hk.lkk.com/about-us"), "/about-us")

    def test_valid_request(self):
        query = parse_origin_other_request({
            "host": "HK.lkk.com",
            "path": "/products/oyster-sauce",
            "kind": "product",
            "start": "2026-12-01",
            "end": "2026-12-07",
        })
        self.assertEqual(query["property_id"], "377253102")
        self.assertEqual(query["host"], "hk.lkk.com")

    def test_rejects_unknown_market_and_bad_path(self):
        with self.assertRaises(OriginOtherError):
            parse_origin_other_request({
                "host": "example.com",
                "path": "/products/oyster-sauce",
                "kind": "product",
                "start": "2026-12-01",
                "end": "2026-12-07",
            })
        with self.assertRaises(OriginOtherError):
            parse_origin_other_request({
                "host": "hk.lkk.com",
                "path": "products/oyster-sauce",
                "kind": "product",
                "start": "2026-12-01",
                "end": "2026-12-07",
            })


if __name__ == "__main__":
    unittest.main()
