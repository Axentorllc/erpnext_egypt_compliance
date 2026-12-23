from types import SimpleNamespace
from unittest.mock import Mock

from erpnext_egypt_compliance.erpnext_eta import main


def test_batch_continues_after_document_preparation_failure(monkeypatch):
    connector = SimpleNamespace(submission_mode="Batch", eta_batch_size=1, delay_in_hours=0)
    payload = {"internalID": "INV-001"}
    prepare = Mock(side_effect=[ValueError("Missing original invoice UUID"), payload])
    submit = Mock()
    log_error = Mock()

    monkeypatch.setattr(main, "get_company_eta_connector", lambda company: connector)
    monkeypatch.setattr(main, "nowdate", lambda: "2026-12-23")
    monkeypatch.setattr(main.frappe, "get_all", lambda *args, **kwargs: ["DN-001", "INV-001", "INV-002"])
    monkeypatch.setattr(main.frappe, "log_error", log_error)
    monkeypatch.setattr(main, "get_invoice_asjson", prepare)
    monkeypatch.setattr(main, "submit_einvoice_background_logger", submit)

    main.get_batch_invoices("Test Company")

    assert prepare.call_count == 2
    assert log_error.call_args.kwargs["title"] == "ETA batch preparation failed for DN-001"
    submit.assert_called_once_with([payload], connector, submitted_by="Agent")
