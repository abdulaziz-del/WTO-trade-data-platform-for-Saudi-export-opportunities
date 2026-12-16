import unittest
from unittest.mock import patch
import comtrade as un


class Bilateral(unittest.TestCase):
    def row(self, partner, value, year=2025):
        return dict(cmdCode="080410", reporterCode=699, partnerCode=partner,
                    primaryValue=value, refYear=year, flowCode="M", freqCode="A",
                    typeCode="C", customsCode="C00", motCode=0, partner2Code=0,
                    classificationCode="H6")

    def test_share(self):
        rows = [self.row(0,100),self.row(682,30),self.row(156,70),
                self.row(0,50,2024),self.row(682,10,2024),self.row(156,40,2024)]
        r, = un.summarize(rows,2025)
        self.assertEqual((r["country"],r["share"],r["growth"],r["change"]),("الهند",30,100,10))
        self.assertEqual(r["competitors"][0]["share"],70)

    def test_missing_and_inconsistent(self):
        for value in (100,60):
            r, = un.summarize([self.row(0,100),self.row(156,value)],2025)
            self.assertIsNone(r["share"])
            self.assertIsNone(r["change"])
        r, = un.summarize([self.row(0,100),self.row(682,40)],2025)
        self.assertFalse(r["balanced"])
        self.assertIsNone(r["share"])

    def test_dimensions(self):
        row = self.row(682,15)
        query = un.params(2025,"080410",[699])
        self.assertEqual(len(un.validate(query,[row])),1)
        for items in [[row,row], [dict(row,flowCode="X")], [dict(row,classificationCode="H5")],
                      [dict(row,primaryValue=-1)], [dict(row,reporterCode=356)]]:
            with self.assertRaises(ValueError):
                un.validate(query,items)

    def test_failure(self):
        with patch.object(un,"storage") as db:
            with self.assertRaises(ValueError):
                un.sync(2025,lambda q: [])
            db.fail.assert_called_once()
            db.publish.assert_not_called()
