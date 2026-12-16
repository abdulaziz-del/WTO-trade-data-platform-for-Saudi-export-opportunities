import unittest
from unittest.mock import patch

import markets as m


class Markets(unittest.TestCase):
    def setUp(self):
        self.records = {
            "ITS_MTV_AX:682:2025:MACH": {"Value":20},
            "ITS_MTV_AX:682:2025:TO": {"Value":100},
            "ITS_MTV_AX:000:2025:MACH": {"Value":100},
            "ITS_MTV_AX:000:2025:TO": {"Value":1000},
            "ITS_MTV_AM:156:2024:MACH": {"Value":100},
            "ITS_MTV_AM:156:2025:MACH": {"Value":120},
        }

    def test_screen(self):
        row, = m.compare(self.records, 2025)
        self.assertEqual((row["growth"],row["rca"],row["signal"]), (20,2,True))
        self.assertFalse(row["actionable"])
        self.assertIsNone(row["score"])
        self.assertFalse(m.compare(self.records,2025,True)[0]["signal"])

    def test_missing_and_estimates(self):
        rec = self.records["ITS_MTV_AM:156:2024:MACH"]
        rec["ValueFlag"] = "Estimate"
        self.assertFalse(m.compare(self.records,2025)[0]["signal"])
        rec.clear()
        rec["Value"] = 0
        self.assertIsNone(m.compare(self.records,2025)[0]["growth"])
        del self.records["ITS_MTV_AX:000:2025:TO"]
        self.assertFalse(m.compare(self.records,2025))

    def test_mismatch(self):
        row = dict(ProductOrSectorCode="TO",ReportingEconomyCode="156",Year=2025,Value=30,
                   PartnerEconomyCode="000",IndicatorCode=m.IMPORT,PeriodCode="A",
                   UnitCode="USM",ProductOrSectorClassificationCode="SITC3")
        q = dict(i=m.IMPORT,r="156",ps="2025")
        self.assertEqual(len(m.validate([row],q)),1)
        for rows in ([row,row],[dict(row,UnitCode="PCT")],[dict(row,Year=2024)],
                     [dict(row,Value=-1)],[dict(row,PartnerEconomyCode="682")]):
            with self.assertRaises(ValueError):
                m.validate(rows,q)

    def test_incomplete(self):
        with patch.object(m,"storage") as store:
            store.begin.return_value=5
            with self.assertRaises(ValueError):
                m.sync(lambda url, params: 2 if url.endswith("_count") else {"Dataset":[]},2025)
            store.fail.assert_called_once_with(5)
            store.publish.assert_not_called()
