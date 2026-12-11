import frappe
from erpnext_egypt_compliance.erpnext_eta.doctype.eta_pos_connector.eta_pos_connector import ETASession
import json
from erpnext_egypt_compliance.erpnext_eta.utils import create_eta_log
import requests

class EReceiptSubmitter:
    """
    A class to submit e-receipts to the ETA portal.

    Attributes:
        eta_connector: An instance of ETA connector to handle sessions and tokens.
    """

    def __init__(self, eta_connector):
        """
        Initialize the EReceiptSubmitter with an ETA connector.
        """
        self.eta_connector = eta_connector

    def submit_ereceipt(self, ereceipts, doctype):
        """
        Submit e-receipts to the ETA portal.

        Args:
            ereceipts (dict): A dictionary of e-receipts to be submitted.
            doctype (str): The document type of the receipts.

        Returns:
            dict: The response from the ETA portal.
        """
        headers = self._get_headers()
        url = self._get_submission_url()
        data = self._prepare_data(ereceipts)

        try:
            eta_response = self._send_submit_request(url, headers, data)
            processed_response = self._process_response(eta_response, ereceipts, doctype)
            frappe.db.commit()
            return processed_response
        except Exception as e:
            self._handle_exception(e)
            return {"error": str(e)}
    
    def get_receipt_submission(self, submission_id):
        """
        Get the submission details from the ETA portal.
        """
        try:
            access_token = self.eta_connector.get_access_token()
            headers = self._get_headers()

            url = f"{self.eta_connector.ETA_BASE}/receiptsubmissions/{submission_id}/details?PageNo=1&PageSize=100"
            eta_session = ETASession().get_session()
            eta_response = eta_session.get(url, headers=headers)
            eta_response.raise_for_status()
            eta_data = eta_response.json()

            return eta_data

        except requests.RequestException as e:
            frappe.log_error(title="Get e-receipt submission", message=str(e))
            return f"Error when Get e-receipt submission: {str(e)}"

        except Exception as e:
            frappe.log_error(title="Unexpected error in get_receipt_submission", message=str(e))
    
    def get_receipt_status(self, uuid):
        try:
            access_token = self.eta_connector.get_access_token()
            headers = self._get_headers()

            url = f"{self.eta_connector.ETA_BASE}/receipts/{uuid}/raw/"
            eta_session = ETASession().get_session()
            eta_response = eta_session.get(url, headers=headers)
            eta_response.raise_for_status()
            eta_data = eta_response.json()
            return eta_data

        except requests.RequestException as e:
            frappe.log_error(title="Get e-receipt Status", message=str(e))
            return f"Error when Get e-receipt status: {str(e)}"

    def _get_headers(self):
        """
        Get the headers required for the request.

        Returns:
            dict: A dictionary of headers.
        """
        return {
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer " + self.eta_connector.get_access_token(),
        }

    def _get_submission_url(self):
        return self.eta_connector.ETA_BASE + "/receiptsubmissions"

    def _prepare_data(self, ereceipts):
        """
        Prepare the e-receipts data for submission.

        Args:
            ereceipts (dict): A dictionary of e-receipts.

        Returns:
            bytes: The JSON-encoded data.
        """
        return json.dumps(ereceipts, ensure_ascii=False).encode("utf8")

    def _send_submit_request(self, url, headers, data):
        """
        Send the request to the ETA portal.

        Args:
            url (str): The submission URL.
            headers (dict): The request headers.
            data (bytes): The JSON-encoded data.

        Returns:
            dict: The response from the ETA portal.
        """
        eta_session = ETASession().get_session()
        response = eta_session.post(url, headers=headers, data=data)
        _eta_response = frappe._dict(response.json())
        _eta_response["status_code"] = response.status_code or None
        return _eta_response

    def _process_response(self, eta_response, ereceipts, doctype):
        """
        Process the response from the ETA portal.

        Args:
            eta_response (dict): The response from the ETA portal.
            ereceipts (dict): The submitted e-receipts.
            doctype (str): The document type of the receipts.

        Returns:
            dict: The processed response.
        """
        documents = [
            {"reference_doctype": doctype, "reference_document": d.get("header")["receiptNumber"]}
            for d in ereceipts.get("receipts", [])
        ]
        initial_eta_log = create_eta_log(
            from_doctype=doctype,
			pos_profile=self.eta_connector.pos_profile,
            documents=documents,
            submission_summary=f"Total no of receipts: {len(ereceipts.get('receipts'))}"
        )
        # Same handling as e-invoices: update documents, then save the log
        return initial_eta_log._process_response(eta_response)

    def _handle_exception(self, exception):
        """
        Handle exceptions that occur during the submission process.

        Args:
            exception (Exception): The caught exception.
        """
        traceback = frappe.get_traceback()
        frappe.log_error("Submit E-Receipt", message=traceback)
