import unittest

from app import lib


class CalcTest(unittest.TestCase):
    def test_usual(self):
        self.assertEqual(lib.CalcPrice(1000, 3), 3000)

    def test_discount(self):
        self.assertEqual(lib.CalcPrice(1000, 7), 6300)

    def test_wrong_days(self):
        self.assertEqual(lib.CalcPrice(1000, 0), -1)

    def test_wrong_price(self):
        self.assertEqual(lib.CalcPrice(-5, 2), -1)


if __name__ == "__main__":
    unittest.main()
