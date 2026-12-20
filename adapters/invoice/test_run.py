from adapters.invoice.run import PATHWAY, engagement, run_cases
from polaris_runner import egress_rejection, validate_case


class Recorder:
    def __init__(self):
        self.seen = []

    def run_case(self, case):
        self.seen.append(case)
        return {"case_id": case["case_id"], "response": None, "failure": None, "latency_s": 0.0, "usage": None}


def test_driver_warms_up_then_sends_each_case_once():
    backend = Recorder()
    cases = [{"case_id": f"invoice-{n}", "pathway": PATHWAY, "note": "Fixture invoice."} for n in (1, 2)]
    envelopes = run_cases(backend, cases)
    assert [c["case_id"] for c in backend.seen] == ["warmup", "invoice-1", "invoice-2"]
    assert [e["case_id"] for e in envelopes] == ["invoice-1", "invoice-2"]


def test_the_egress_gate_admits_only_the_invoice_pathway():
    spec = engagement()
    note = "Fixture invoice INV-A-009. Currency USD. Payable total 10.00."
    assert egress_rejection(validate_case({"case_id": "a", "pathway": PATHWAY, "note": note}), spec) is None
    assert egress_rejection(validate_case({"case_id": "b", "pathway": "LUMBAR_MRI", "note": note}), spec)
