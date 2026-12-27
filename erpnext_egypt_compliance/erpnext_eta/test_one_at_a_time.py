import threading
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from erpnext_egypt_compliance.erpnext_eta import einvoice_schema, ereceipt_schema


class TestOneAtATime(IntegrationTestCase):
    """Two users of the same worker must not build at the same time: the schemas share one module variable."""

    def assert_one_at_a_time(self, module, build, *args):
        """Start `build` in two threads, and check that they are never inside it at the same time."""
        both_inside = threading.Barrier(2)
        met = []
        finished = []

        def load(*args):
            # passes only if the other thread is inside too, and gives up if it does not come
            try:
                both_inside.wait(timeout=1)
                met.append(True)
            except threading.BrokenBarrierError:
                pass
            raise StopIteration  # the rest of the build is not needed

        def run():
            try:
                build(*args)
            except StopIteration:
                finished.append(True)

        with patch.object(module, "set_global_raw_data", load):
            threads = [threading.Thread(target=run) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)

        self.assertEqual(met, [])
        # an error in one build must not block the next one
        self.assertEqual(len(finished), 2)

    def test_ereceipts(self):
        build = ereceipt_schema.build_erceipt_json
        self.assert_one_at_a_time(ereceipt_schema, build, "any", "Sales Invoice")

    def test_einvoices(self):
        build = einvoice_schema.get_invoice_asjson
        self.assert_one_at_a_time(einvoice_schema, build, "any")
