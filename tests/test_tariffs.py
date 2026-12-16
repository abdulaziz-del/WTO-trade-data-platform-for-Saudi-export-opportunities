import unittest
from unittest.mock import patch
import tariffs


class TariffTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(ProductOrSectorCode="080410", ReportingEconomyCode="392", Year=2025,
                        IndicatorCode="HS_A_0010", ProductOrSectorClassificationCode="HS",
                        PartnerEconomyCode=None, UnitCode="PCT", PeriodCode="A", Value=0)

    def test_missing_is_not_zero(self):
        rows = tariffs.validate([self.row, dict(self.row, Year=2024, Value=None)], [2024,2025])
        self.assertEqual(rows["392:080410:2025"]["Value"], 0)
        self.assertIsNone(rows["392:080410:2024"]["Value"])

    def test_contract(self):
        for change in [dict(Value=-1),dict(Year=2020),dict(Value=True),dict(UnitCode="USM"),
                       dict(PartnerEconomyCode="682"),dict(ProductOrSectorCode="80410")]:
            with self.assertRaises(ValueError):
                tariffs.validate([dict(self.row, **change)], [2025])
        with self.assertRaises(ValueError):
            tariffs.validate([self.row, self.row], [2025])

    def test_count_mismatch(self):
        with patch.object(tariffs,"storage") as db:
            with self.assertRaises(ValueError):
                tariffs.sync(lambda url,q: 2 if url.endswith("_count") else {"Dataset":[self.row]}, 2025)
            db.publish.assert_not_called()
            db.fail.assert_called_once()
