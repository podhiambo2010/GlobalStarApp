import unittest
from section04i_posting_readiness import cheque_posting_readiness


def events():
    data = []
    for cheque, amount, rid, months in [
        ("4680", "30000.00", "cleared-dream", [("2025-11-01", "30000.00")]),
        ("4525", "60000.00", "cleared-mash", [
            ("2025-11-01", "20000.00"), ("2025-12-01", "20000.00"),
            ("2026-01-01", "20000.00")
        ]),
    ]:
        data.append({
            "source_kind": "cheque_clearance",
            "decision_payload": {
                "successful_credit_row_id": rid, "cheque_number": cheque,
                "status": "bank_cleared_pending_allocation",
                "verified_bank_posting": True, "checked_no_later_reversal": True,
            }
        })
        allocation = {
            "source_kind": "cheque_allocation",
            "posting_state": "approved_ledger_pending",
            "decision_payload": {
                "cheque_number": cheque, "successful_credit_row_id": rid,
                "successful_credit_reference": "REF-" + cheque,
                "successful_credit_date": "2025-11-11",
                "status": "allocation_approved_ledger_pending",
                "amount_ksh": amount, "tenancy_id": "t-" + cheque,
                "tenant_name": cheque, "rent_posted": False,
                "rent_period": "2025-11-01",
                "allocations": [{"rent_period": m, "amount_ksh": a} for m, a in months],
            }
        }
        data.append(allocation)
    return data


class PostingReadinessTests(unittest.TestCase):
    def test_four_month_components_are_checked_without_posting(self):
        rows = cheque_posting_readiness(events())
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows["Approval status"].eq("APPROVED — NOT POSTED").all())
        self.assertEqual(rows[rows["Cheque"] == "4525"]["Rent month"].tolist(),
                         ["2025-11-01", "2025-12-01", "2026-01-01"])

    def test_conflicting_month_total_blocks(self):
        src = events()
        src[-1]["decision_payload"]["allocations"][0]["amount_ksh"] = "10000.00"
        with self.assertRaisesRegex(ValueError, "differ"):
            cheque_posting_readiness(src)

    def test_ledger_posted_flag_blocks(self):
        src = events()
        src[-1]["decision_payload"]["rent_posted"] = True
        with self.assertRaisesRegex(ValueError, "posting status"):
            cheque_posting_readiness(src)

    def test_missing_clearance_verification_blocks(self):
        src = events()
        src[0]["decision_payload"]["verified_bank_posting"] = False
        with self.assertRaisesRegex(ValueError, "Stage 1H"):
            cheque_posting_readiness(src)


if __name__ == "__main__":
    unittest.main()
