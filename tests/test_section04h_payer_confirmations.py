"""04H confirmed identity records — no tenancy allocations and no duplicate writes."""
import tempfile
import unittest
from pathlib import Path
import pandas as pd
from section04h_payer_confirmations import (
    checked_identifications, save_identifications, read_confirmations, status_rows,
)


def _focus():
    entries = [
        ("14.10.2025", "Mobi 522522 MPESA TJEGR7CDQT 254723919818 LINE /",
         "FT2528767DPJ", "line1:1", "Needs manual review"),
        ("10.11.2025", "Mobi 522522 MPESA TKAGR9QMKV 254723919818 LINE /",
         "FT25314KHJG3", "line2:1", "Needs manual review"),
        ("13.11.2025", "Agent Deposit SZN0VKEW5322 Agency Transaction 999999",
         "FT25317KYGTV", "patricia:1", "Needs manual review"),
        ("10.11.2025", "Chq Dep CHQ004680 DREAMLINE EXPRESS LIMITED BANK",
         "FT25314B23L2", "dream:1", "Resolved / History — original returned cheque"),
        ("10.11.2025", "Chq Dep CHQ004525 MASH EAST AFRICA LIMITED BANK",
         "FT25314D32ZC", "mash:1", "Resolved / History — original returned cheque"),
    ]
    return pd.DataFrame([
        {"Transaction date": date, "Bank particulars": particulars,
         "Bank reference": ref, "Bank row ID": row_id,
         "Case type": category, "Money in (KSh)": 25000 if "manual" in category else (30000 if "dream" in row_id else 60000)}
        for date, particulars, ref, row_id, category in entries
    ])


class IdentityEvidenceTests(unittest.TestCase):
    def test_identity_confirmation_not_rent_posting(self):
        result = checked_identifications(_focus())
        self.assertEqual({v["payer_name_confirmed"] for v in result.values()}, {"Linet", "Patricia"})
        self.assertEqual(len(result), 3)
        for item in result.values():
            self.assertIsNone(item["rental_period"])
            self.assertFalse(item["rent_posted"])
            self.assertFalse(item["tenancy_allocation_approved"])

    def test_idempotent_history_and_conflict_block(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "identities.json"
            proposed = checked_identifications(_focus())
            self.assertEqual(save_identifications(proposed, path), 3)
            self.assertEqual(save_identifications(proposed, path), 0)
            self.assertEqual(len(read_confirmations(path)["records"]), 3)
            copy = {key: dict(value) for key, value in proposed.items()}
            copy["line1:1"]["payer_name_confirmed"] = "Other"
            with self.assertRaisesRegex(ValueError, "conflicts"):
                save_identifications(copy, path)
            self.assertEqual(len(read_confirmations(path)["records"]), 3)
            rows = status_rows(_focus().iloc[:3], path)
            self.assertTrue(rows["Identity status"].eq("RESOLVED / HISTORY").all())

    def test_datetime_dates_match_original_bank_evidence(self):
        frame = _focus()
        frame["Transaction date"] = frame["Transaction date"].map(
            lambda x: pd.to_datetime(x, format="%d.%m.%Y")
        )
        verified = checked_identifications(frame)
        self.assertEqual(len(verified), 3)
        self.assertEqual(
            sorted(x["payer_name_confirmed"] for x in verified.values()),
            ["Linet", "Linet", "Patricia"],
        )

    def test_bank_amount_or_date_change_blocks(self):
        frame = _focus()
        frame.loc[frame["Bank row ID"] == "patricia:1", "Money in (KSh)"] = 30000
        with self.assertRaisesRegex(ValueError, "bank amount .* differs from confirmed"):
            checked_identifications(frame)

    def test_incorrect_case_count_blocks(self):
        with self.assertRaisesRegex(ValueError, "five"):
            checked_identifications(_focus().iloc[:3])


if __name__ == "__main__":
    unittest.main()
