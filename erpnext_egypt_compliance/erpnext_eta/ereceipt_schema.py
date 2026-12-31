import collections
import hashlib
import json
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

import frappe
import frappe.utils
import pytz
from pydantic import BaseModel, Field, model_serializer, validator

from erpnext_egypt_compliance.erpnext_eta.invoice_lock import LIVE_AT_ETA, STATUS_FIELD, UUID_FIELD
from erpnext_egypt_compliance.erpnext_eta.utils import (
    eta_datetime_issued_format,
    get_company_eta_connector,
)
from frappe import _
from erpnext_egypt_compliance.erpnext_eta.ereceipt_submitter import EReceiptSubmitter

POS_INVOICE_RAW_DATA = {}
COMPANY_DATA = {}


def convert_datetime_to_utc_with_z_suffix(date_time: datetime) -> str:
    return (
        pytz.timezone("Africa/Cairo")
        .localize(date_time, is_dst=None)
        .astimezone(pytz.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def serialize(document_structure):
    """
    Serialize a document structure to a normalized string.
    see https://sdk.preprod.invoicing.eta.gov.eg/document-serialization-approach/
    """
    if isinstance(document_structure, dict):
        
        serialized_string = ""

        for name, value in document_structure.items():
            if isinstance(value, list):
                list_key = name
                serialized_string += '"' + list_key.upper() + '"'
                for item in value:
                    serialized_string += '"' + name.upper() + '"'
                    serialized_string += serialize(item)

            else:
                serialized_string += '"' + name.upper() + '"'
                serialized_string += serialize(value)
        return serialized_string
    else:
         return '"' + str(document_structure) + '"'


class Beneficiary(BaseModel):
    amount: float = Field(default=0.0, description="Amount of the beneficiary.")
    rate: float = Field(default=0.0, description="Rate of the beneficiary.")


class Contractor(BaseModel):
    name: str = Field(default="", description="Contractor name.")
    amount: float = Field(default=0.0, description="Amount of the contractor.")
    rate: float = Field(default=0.0, description="Rate of the contractor.")


class SingleTaxTotal(BaseModel):
    taxType: str
    amount: float

    @validator("amount")
    def round_float_values(cls, value):
        return frappe.utils.flt(value, 5)


class SingleExtraReceiptDiscountData(BaseModel):
    amount: float
    description: str


class SingleTaxableItems(BaseModel):
    taxType: str = Field(..., description="Tax type.")
    amount: float = Field(default=0.0)
    subType: str = Field(default="", description="Sub type.")
    rate: float = Field(..., ge=0, le=100)

    @validator("taxType")
    def validate_tax_types(cls, value, values):
        allowed_taxable_types = [
            "T1",
            "T2",
            "T3",
            "T4",
            "T5",
            "T6",
            "T7",
            "T8",
            "T9",
            "T10",
            "T11",
            "T12",
        ]
        if value not in allowed_taxable_types:
            raise ValueError(f"Invalid tax type. Allowed types are {allowed_taxable_types}")
        return value

    @validator("subType")
    def validate_sub_types(cls, value, values):
        allowed_sub_types = [
            "V001",
            "V002",
            "V003",
            "V004",
            "V005",
            "V006",
            "V007",
            "V008",
            "V009",
            "V010",
        ]
        if value not in allowed_sub_types:
            raise ValueError(f"Invalid sub type. Allowed types are {allowed_sub_types}")
        return value


class SingleItemDiscountData(BaseModel):
    amount: float = Field(default=0.0, description="Amount of the discount.")
    description: str = Field(default="", description="Description of the discount.")


class SingleCommercialDiscountData(BaseModel):
    amount: float = Field(default=0.0, description="Amount of the discount.")
    description: str = Field(default="", description="Description of the discount.")


class SingleItemData(BaseModel):
    internalCode: str = Field(..., description="Internal code of the item.")
    description: str = Field(..., description="Description of the item.")
    itemType: str = Field(..., description="Item type.")
    itemCode: str = Field(..., description="Item code.")
    unitType: str = Field(..., description="Unit type.")
    quantity: float = Field(..., description="Number of units of the defined unit type being sold.")
    unitPrice: float = Field(..., description="cost per quantity of the product.")
    netSale: float = Field(..., description="Total amount for the receipt line after applying discount.")
    taxableItems: Optional[List[SingleTaxableItems]] = Field(
        description="Structure representing the taxableItems information."
    )
    totalSale: float = Field(..., description="Total amount for the receipt line after applying discount.")
    total: float = Field(..., description="Total amount for the receipt line after applying discount.")

    # commercialDiscountData: Optional[SingleCommercialDiscountData] = Field(
    #     description="discounts applied to this item."
    # )
    # itemDiscountData: Optional[SingleItemDiscountData] = Field(
    #     description="collection of objects of non-taxable items discounts."
    # )
    # valueDifference: Optional[float] = Field(
    #     default=0, description="Value difference when selling goods already taxed."
    # )
    @validator('netSale', 'quantity', 'unitPrice', 'totalSale', 'total', pre=True, always=True)
    def round_float_values(cls, value):
        return frappe.utils.flt(value, 5)


class ReceiptBuyer(BaseModel):
    type: str = Field(
        default="P",
        description="Buyer Type Codes. B:business in Egypt, P:natural person, F:foreigner.",
    )
    id: str = Field(default="", description="Buyer ID.")
    name: str = Field(
        default="",
        description="Registration name of the company or name and surname of the person.",
    )
    mobileNumber: str = Field(default="", description="Mobile number.")
    paymentNumber: str = Field(default="", description="Payment number.")

    @validator("type")
    def validate_type(cls, value):
        allowed_types = ["B", "P", "F"]
        if value not in allowed_types:
            raise ValueError(f"Invalid type. Allowed types are {allowed_types}")
        return value

    @validator("id")
    def validate_id(cls, value, values):
        # TODO: P/F cases
        customer = POS_INVOICE_RAW_DATA.get("customer")
        customer_tax_id = frappe.db.get_value("Customer", customer, "tax_id") or ""

        if values.get("type") == "B":
            # Company Registration No. (RIN)
            if not customer_tax_id or len(str(customer_tax_id)) != 14:
                frappe.throw(
                _("Customer {0} must have a valid 14-digit Tax ID for business receipts.").format(customer),
                title=_("ETA Validation"),
            )
            return customer_tax_id
        
        if values.get("type") == "P" and POS_INVOICE_RAW_DATA.get('grand_total') >= 150000:
            if not customer_tax_id or len(str(customer_tax_id)) != 14:
                frappe.throw(
                    _("Customer {0} must have a valid Tax ID (14 digits) for e-receipts with grand total equal or above 150,000 EGP.").format(customer),
                    title=_("ETA Validation"),
                )
            return customer_tax_id

        return customer_tax_id or ""


    @validator("name")
    def get_default_name(cls, value, values):
        value = POS_INVOICE_RAW_DATA.get("customer_name") or "Walk-in Customer"
        return value


class BranchAddress(BaseModel):
    country: str = Field(default="EG", description="Country represented by ISO-3166-2 2 symbol code.")
    governate: str = Field(..., description="Governate.")
    regionCity: str = Field(..., description="Region and city information.")
    street: str = Field(..., description="Street information.")
    buildingNumber: str = Field(..., description=" Building information (number, name or both).")
    postalCode: str = Field(default="", description="Postal code.")
    floor: str = Field(default="", description="Floor information.")
    room: str = Field(default="", description="Room information.")
    landmark: str = Field(default="", description="Landmark information.")
    additionalInformation: str = Field(default="", description="Additional information.")


class ReceiptSeller(BaseModel):
    rin: str = Field(..., description="Registration number.")
    companyTradeName: str = Field(..., description="Registration name of the company.")
    branchCode: str = Field(..., description="Branch code as registered with tax authority")
    # TODO: deviceSerialNumber, syndicateLicenseNumber
    deviceSerialNumber: str = Field(default="", description="This is the POS serial number.")
    syndicateLicenseNumber: str = Field(default="", description="This is the syndicate license number.")
    activityCode: str = Field(..., description="Activity types define the allowed activities for the company.")
    branchAddress: BranchAddress = Field(..., description="Structure representing the branchAddress information.")


class ReceiptDocumentType(BaseModel):
    receiptType: str = Field(default="s", description="Receipt Type Codes. s: Sale Receipt, r: Return Receipt")
    typeVersion: str = Field(default="1.2", description="SDK Version")


class ReceiptHeader(BaseModel):
    dateTimeIssued: datetime = Field(..., description="Date and time of the receipt issue")
    receiptNumber: str = Field(..., description="Receipt Number. Unique per branch within the same submission")
    uuid: str = Field(default_factory="", description="Unique ID for the receipt")
    previousUUID: str = Field(default="", description="UUID of the previous receipt from the same POS")
    referenceUUID: Optional[str] = Field(default=None, description="UUID of the sale receipt. Only for a return")
    referenceOldUUID: str = Field(
        default="",
        description="validation failure and requirement to change something.",
    )
    currency: str = Field(default="EGP", description="Currency Code")
    # exchangeRate: float = Field(default=1.0, description="Exchange rate of the currency to EGP")
    sOrderNameCode: Optional[str] = Field(
        default="",
        description="Reference to the sales order for informational purposes.",
    )
    orderdeliveryMode: str = Field(default="FC", description="Order Delivery Mode Codes.")
    grossWeight: float = Field(default=0.0, description="Total weight of the goods delivered. Unit: KG")
    netWeight: float = Field(default=0.0, description="Net weight of the goods delivered. . Unit: KG")

    @model_serializer(mode="wrap")
    def leave_reference_out_of_a_sale(self, handler):
        """ETA allows referenceUUID only in a return receipt."""
        header = handler(self)
        if not self.referenceUUID:
            header.pop("referenceUUID", None)
        return header

    @validator("dateTimeIssued", pre=True, always=True)
    def eta_datetime_format(cls, value):
        seconds = POS_INVOICE_RAW_DATA.get("posting_time").seconds
        return eta_datetime_issued_format(value, seconds)


    # @validator("exchangeRate")
    # def exchange_rate_required(cls, value, values):
    # 	# exchange rate is required if currency is not EGP.
    # 	return POS_INVOICE_RAW_DATA.get("conversion_rate") or value or 1.0

    @validator("orderdeliveryMode")
    def check_orderdelivery_mode(cls, value):
        allowed_values = ["FC", "TO", "TC"]
        # FC, default value
        if not value:
            value = "FC"
        if value not in allowed_values:
            raise ValueError(f"orderdeliveryMode must be one of {allowed_values}")
        return value

# @validator("uuid", pre=True, always=True)
def validate_and_generate_uuid(ereceipt):
    # Serialize and normalize the receipt object
    document_structure = {key: value for key, value in ereceipt.items() if key != "uuid"}
    serialized_text = serialize(document_structure)
    
    # Hash the normalized text using SHA256
    hash_value = hashlib.sha256(serialized_text.encode("utf-8")).digest()
    # Convert the hash value to a hexadecimal string of 64 characters
    uuid = hash_value.hex()

    return uuid

class Receipt(BaseModel):
    header: ReceiptHeader
    documentType: ReceiptDocumentType
    seller: ReceiptSeller
    buyer: ReceiptBuyer
    itemData: List[SingleItemData]
    totalSales: float
    # totalCommercialDiscount: float
    # totalItemsDiscount: float
    # extraReceiptDiscountData: List[SingleExtraReceiptDiscountData]
    netAmount: float
    # feesAmount: float
    totalAmount: float
    taxTotals: List[SingleTaxTotal]
    paymentMethod: str
    # adjustment: float
    contractor: Contractor
    beneficiary: Beneficiary


class SingleSignature(BaseModel):
    signatureType: str = Field(default="T", description="Signature Type Codes.")
    value: str = Field(default="ANY", description="Signature value.")


class ReceiptsResponse(BaseModel):
    receipts: List[Receipt]
    # signatures: List[SingleSignature]


class ItemWiseTaxDetails(BaseModel):
    """
    `__root__` is used to indicate that the model's structure is a simple dictionary with no additional named fields.
    """

    data : Dict[str, List[float]]


def build_erceipt_json(docname: str, doctype: str):
    """Entry point for creating the POS E-Receipt json."""

    # Set the global raw data: POS_INVOICE_RAW_DATA, COMPANY_DATA
    set_global_raw_data(docname, doctype)

    header: ReceiptHeader = get_pos_ereceipt_header()
    document_type: ReceiptDocumentType = ReceiptDocumentType(
        receiptType="r" if POS_INVOICE_RAW_DATA.get("is_return") else "s"
    )
    seller: ReceiptSeller = get_pos_receipt_seller()
    buyer: ReceiptBuyer = get_pos_receipt_buyer()
    item_data: List[SingleItemData] = get_pos_receipt_item_data()
    total_sales: float = frappe.utils.flt(sum([item.totalSale for item in item_data]), 5)
    net_amount: float = frappe.utils.flt(sum([item.netSale for item in item_data]), 5)
    total_amount: float = sum([item.total for item in item_data])
    # TODO make payment method dynamic
    payment_method: str = "C"
    adjustment: float = 0.0
    contractor: Contractor = Contractor()
    beneficiary: Beneficiary = Beneficiary()

    # total_commercial_discount: float = get_pos_receipt_total_commercial_discount()
    # total_items_discount: float = get_pos_receipt_total_items_discount()
    # extra_receipt_discount_data: List[SingleExtraReceiptDiscountData] = get_extra_receipt_discount_data()
    # fees_amount: float = get_pos_receipt_fees_amount()
    
    # List comprehension to extract taxableItems
    taxable_items_list = [item.taxableItems for item in item_data]
    taxable_items_list = [taxable_item for sublist in taxable_items_list for taxable_item in sublist]
    tax_totals: List[SingleTaxTotal] = get_pos_receipt_tax_totals(taxable_items_list)
    receipts: List[Receipt] = []
    receipt = Receipt(
            header=header,
            documentType=document_type,
            seller=seller,
            buyer=buyer,
            itemData=item_data,
            totalSales=total_sales,
            # totalCommercialDiscount=total_commercial_discount,
            # totalItemsDiscount=total_items_discount,
            # extraReceiptDiscountData=extra_receipt_discount_data,
            netAmount=net_amount,
            # feesAmount=fees_amount,
            totalAmount=total_amount,
            taxTotals=tax_totals,
            paymentMethod=payment_method,
            adjustment=adjustment,
            contractor=contractor,
            beneficiary=beneficiary,
        )
    
    seconds = POS_INVOICE_RAW_DATA.get("posting_time").seconds
    date_formated = eta_datetime_issued_format(POS_INVOICE_RAW_DATA.get("posting_date"), seconds)
    receipt.header.dateTimeIssued = date_formated
    uuid = validate_and_generate_uuid(receipt.model_dump())
    receipt.header.uuid = uuid
    receipts.append(receipt)
    # signatures: List[SingleSignature] = [SingleSignature()]
    receipts_response: ReceiptsResponse = ReceiptsResponse(receipts=receipts)

    receipts_response: str = receipts_response
    
    return receipts_response

def check_ereceipt_permission(doctype, docname, ptype):
    if doctype not in ("POS Invoice", "Sales Invoice"):
        frappe.throw(_("e-Receipt is only for POS Invoice and Sales Invoice"))
    frappe.has_permission(doctype, ptype, doc=docname, throw=True)


def throw_ereceipt_error(e: Exception, title: str) -> None:
    """Show the user once, and in clear words, why a receipt failed."""
    # imported here: on v15 pre_validation imports einvoice_schema, which imports this file
    from erpnext_egypt_compliance.erpnext_eta.pre_validation import get_error_text

    if isinstance(e, frappe.DoesNotExistError):
        # raised again, this is a 404, and the browser adds its own "Not found" message to it
        frappe.clear_last_message()
    elif isinstance(e, frappe.ValidationError):
        raise e  # frappe.throw already has the message for the user
    # text, not the exception itself: that cannot be sent to the browser
    frappe.throw(get_error_text(e), title=title)


@frappe.whitelist()
def download_ereceipt_json(docname, doctype):
    check_ereceipt_permission(doctype, docname, "read")
    try:
        file_content = build_erceipt_json(docname, doctype)
        ereceipt_as_json = file_content.model_dump_json()
        return download_eta_ereceipt_json(docname, ereceipt_as_json)
    except ValueError as e:
        frappe.log_error(title="Download E-Receipt", message=e, reference_doctype="POS Invoice", reference_name=docname)
        frappe.throw(
                _(str(e)),
                title=_("Download e-Receipt Failed"),
            )
    
def download_eta_ereceipt_json(docname, file_content):
    frappe.local.response.filename = f"eReceipt-{docname}.json"
    frappe.local.response.filecontent = file_content
    frappe.local.response.type = "download"


@frappe.whitelist()
def submit_ereceipt(docname: str, pos_profile: str | None, doctype: str, raise_throw: bool = True) -> None:
    """Submit the POS E-Receipt to the API."""
    check_ereceipt_permission(doctype, docname, "submit")
    # sending again could wipe the accepted result, or replace a Sales Invoice's e-invoice UUID
    status = frappe.db.get_value(doctype, docname, "eta_status" if doctype == "Sales Invoice" else "custom_eta_status")
    if status in ("Submitted", "Valid"):
        if raise_throw:
            frappe.throw(_("{0} {1} is already at ETA with status {2}").format(_(doctype), docname, status))
        return
    if frappe.db.get_value(doctype, docname, "docstatus") != 1:
        # a draft can still change and a cancelled invoice is not a sale, but ETA keeps the receipt
        if raise_throw:
            frappe.throw(
                _("{0} {1} is not submitted, so its e-receipt cannot be sent to ETA.").format(_(doctype), docname),
                title=_("Invoice Not Submitted"),
            )
        return
    try:
        ereceipt = build_erceipt_json(docname, doctype)
        # the connector comes from the invoice, not from the caller
        pos_profile = frappe.db.get_value(doctype, docname, "pos_profile")
        connector = frappe.get_doc("ETA POS Connector", pos_profile)
        if connector:
            eta_submitter = EReceiptSubmitter(connector)
            processed_docs = eta_submitter.submit_ereceipt(ereceipt.model_dump(), doctype)
    except Exception as e:
        frappe.log_error(title="Submit E-Receipt", message=e, reference_doctype="POS Invoice", reference_name=docname)
        if raise_throw:
            throw_ereceipt_error(e, _("Submitting e-Receipt Failed"))
        
@frappe.whitelist()      
def fetch_ereceipt_status(docname: str, raise_throw: bool = True):
    frappe.has_permission("POS Invoice", "read", doc=docname, throw=True)
    try:
        pos_profile = frappe.db.get_value("POS Invoice", docname, "pos_profile")
        connector = frappe.get_doc("ETA POS Connector", pos_profile)
        if connector:
            result = connector.get_receipt_submission(docname)
            if raise_throw:
                frappe.msgprint(_(str(result)))
    except Exception as e:
        frappe.log_error(title="Fetch e-Receipt Status", message=e, reference_doctype="POS Invoice", reference_name=docname)
        if raise_throw:
            throw_ereceipt_error(e, _("Fetch e-Receipt Failed"))


def _pos_total_qty():
    """Add _total_qty to the POS Invoice Item."""
    total = collections.defaultdict(int)
    for item in POS_INVOICE_RAW_DATA.get("items"):
        total[item.get("item_code")] += item.get("qty")
    POS_INVOICE_RAW_DATA["_total_qty"] = total


def set_global_raw_data(docname: str, doctype: str) -> None:
    """Get the raw POS data from the database."""
    global POS_INVOICE_RAW_DATA
    global COMPANY_DATA

    # Change the amounts first: another request can use the global as soon as it is set
    invoice = frappe.get_doc(doctype, docname).as_dict()
    if invoice.get("is_return"):
        _make_return_amounts_positive(invoice)

    # Set the global POS data
    POS_INVOICE_RAW_DATA = invoice
    _pos_total_qty()

    # Set the global company data
    COMPANY_DATA = frappe.get_doc("Company", POS_INVOICE_RAW_DATA.get("company")).as_dict()


def _make_return_amounts_positive(invoice: dict) -> None:
    """ERPNext saves a return with negative amounts, ETA wants them above zero."""
    # 0 - x and not -x: a zero tax must not be sent as -0.0
    invoice["grand_total"] = 0 - invoice["grand_total"]
    for item in invoice["items"]:
        item["qty"] = 0 - item["qty"]
        item["net_amount"] = 0 - item["net_amount"]
    for tax_detail in invoice.get("item_wise_tax_details") or []:
        tax_detail["amount"] = 0 - tax_detail["amount"]


def get_sale_receipt_uuid(doctype: str, sale: Optional[str]) -> Optional[str]:
    """Get the UUID of a sale receipt, only if ETA has the receipt."""
    if not sale:
        return None
    # a rejected receipt has a UUID too, so the status decides
    fields = [STATUS_FIELD[doctype], UUID_FIELD[doctype]]
    status, uuid = frappe.db.get_value(doctype, sale, fields) or (None, None)
    if status not in LIVE_AT_ETA:
        return None
    # an e-invoice saves its UUID in the same field, but only for a Sales Invoice
    return uuid if doctype == "POS Invoice" or _was_sent_as_receipt(sale, uuid) else None


def _was_sent_as_receipt(sales_invoice: str, uuid: str) -> bool:
    """The ETA Log of a receipt has a POS Profile, the log of an e-invoice has none."""
    row = {"reference_doctype": "Sales Invoice", "reference_document": sales_invoice, "uuid": uuid}
    logs = frappe.get_all("ETA Log Documents", filters=row, pluck="parent")
    return bool(logs and frappe.db.exists("ETA Log", {"name": ["in", logs], "pos_profile": ["is", "set"]}))


def _get_reference_uuid() -> Optional[str]:
    """Get the UUID of the sale receipt that this return is against. A sale has none."""
    if not POS_INVOICE_RAW_DATA.get("is_return"):
        return None

    docname = POS_INVOICE_RAW_DATA.get("name")
    if POS_INVOICE_RAW_DATA.get("is_consolidated"):
        # its POS Invoices are sent one by one, so ETA would get the same return twice
        frappe.throw(
            _("{0} was made by POS Closing. Send the e-receipt of each return POS Invoice instead.").format(docname),
            title=_("Consolidated Credit Note"),
        )

    sale = POS_INVOICE_RAW_DATA.get("return_against")
    if not sale:
        frappe.throw(
            _(
                "{0} is not linked to a sale, and ETA needs the original receipt to accept a return. "
                "Cancel this return and create it again from the original sale."
            ).format(docname),
            title=_("Original Receipt Missing"),
        )

    doctype = POS_INVOICE_RAW_DATA.get("doctype")
    return get_sale_receipt_uuid(doctype, sale) or _throw_no_sale_receipt(doctype, sale)


def _throw_no_sale_receipt(doctype: str, sale: str) -> None:
    """Tell the user what to do when ETA has no receipt of the sale."""
    if frappe.db.get_value(doctype, sale, STATUS_FIELD[doctype]) in LIVE_AT_ETA:
        frappe.throw(
            _("{0} was sent to ETA as an e-invoice, not as an e-receipt. Send its return as an e-invoice too.").format(
                sale
            ),
            title=_("Original Sale Is an E-Invoice"),
        )
    frappe.throw(
        _(
            "Send the e-receipt of {0} to ETA first, then send its return. ETA accepts a receipt only within "
            "24 hours of the sale. For an older sale, make a late submission request at ETA first."
        ).format(sale),
        title=_("Original Receipt Not at ETA"),
    )


def get_pos_ereceipt_header() -> ReceiptHeader:
    """Get the POS E-Receipt header."""
    header = ReceiptHeader(
        dateTimeIssued=POS_INVOICE_RAW_DATA.get("posting_date"),
        receiptNumber=POS_INVOICE_RAW_DATA.get("name"),
        currency=POS_INVOICE_RAW_DATA.get("currency"),
        referenceUUID=_get_reference_uuid(),
        uuid=""
    )
    return header


def get_pos_receipt_seller() -> ReceiptSeller:
    """Get the POS E-Receipt Seller."""
    branch = frappe.get_doc("Branch", COMPANY_DATA.get("eta_default_branch")).as_dict()
    branch_address = frappe.get_doc("Address", branch.get("eta_branch_address")).as_dict()
    country_code = frappe.db.get_value("Country", branch_address.country, "code")
    device_serial = str(frappe.db.get_value("ETA POS Connector", POS_INVOICE_RAW_DATA.get("pos_profile"), "serial_number"))
    seller = ReceiptSeller(
        rin=COMPANY_DATA.get("eta_tax_id"),
        companyTradeName=COMPANY_DATA.get("eta_issuer_name"),
        branchCode=branch.get("eta_branch_id"),
        deviceSerialNumber=device_serial,
        # syndicateLicenseNumber=company.get("company"),
        activityCode=COMPANY_DATA.get("eta_default_activity_code"),
        branchAddress=BranchAddress(
            country=country_code,
            governate=branch_address.get("state"),
            regionCity=branch_address.get("city"),
            street=branch_address.get("address_line1"),
            buildingNumber=branch_address.get("building_number"),
            # postalCode=company.get("company"),
            # floor=company.get("company"),
            # room=company.get("company"),
            # landmark=company.get("company"),
            # additionalInformation=company.get("company"),
        ),
    )
    return seller


def get_pos_receipt_buyer() -> ReceiptBuyer:
    """Get the POS E-Receipt Buyer."""
    customer = frappe.get_doc("Customer", POS_INVOICE_RAW_DATA.get("customer")).as_dict()
        
    buyer = ReceiptBuyer(
        type=customer.get("eta_receiver_type"),
        id=customer.get("tax_id"),
        name=customer.get("customer_name") or "Walk-in Customer"
    )
    return buyer


def _calculate_item_total(_item: dict, _net_sale: float, _taxable_items: List[SingleTaxableItems]) -> float:
    """Get the item total."""
    calculation_parts = [_net_sale]
    calculation_parts.extend([tax.amount for tax in _taxable_items])
    _item_total = sum(calculation_parts)
    return _eta_round(_item_total)


def _get_tax_amount(item_tax_detail: float, net_rate: float, qty: float, _exchange_rate: float) -> float:
    return _eta_round(item_tax_detail * net_rate * qty * _exchange_rate)


def _get_taxable_items(_item: dict) -> List[SingleTaxableItems]:
    """Get the item tax data."""
    taxable_items = []
    if POS_INVOICE_RAW_DATA.get("taxes"):
        for tax in POS_INVOICE_RAW_DATA.get("taxes"):
            # TODO: Hardcoded, Type: T1, SubType: V009, amount=_get_tax_amount()
            item_wise_tax_detail_asjson = json.loads(tax.item_wise_tax_detail)
            items_tax_detail_list = ItemWiseTaxDetails(data=item_wise_tax_detail_asjson)

            item_tax_detail = items_tax_detail_list.data.get(_item.get("item_code"))
            amount = _get_tax_amount(
                (item_tax_detail[0] / 100),
                _item.get("net_rate"),
                _item.get("qty"),
                _item.get("_exchange_rate") or 1,
            )
            taxable_items.append(
                SingleTaxableItems(
                    taxType="T1",
                    subType="V001",
                    amount=amount,
                    rate=item_tax_detail[0],
                )
            )

    return taxable_items


def _eta_round(_value: float, decimal: int = 2) -> float:
    """
    Round unit price to the specified number of decimal places, with a maximum of 5 decimal places.
    If the precision is not provided, it is fetched from the precision settings for "Sales Invoice Item net_rate".
    """
    if not decimal:
        decimal = frappe.get_precision("Sales Invoice Item", "net_rate") or 2

    precision = min(decimal, 5)  # Ensure decimal places is not more than 5
    return round(_value, precision)


def _get_unit_price(_item: dict) -> float:
    """Get the unit price of an item."""
    if not _item.get("qty"):
        return _eta_round(_item.get("net_rate"))
    # net_rate is rounded, so with many units it no longer gives the amount of the line
    unit_price = _item.get("net_amount") / _item.get("qty") * (_item.get("_exchange_rate") or 1)
    return _eta_round(unit_price, 5)


def _get_item_metrics(_item: dict) -> Dict:
    unit_price = _get_unit_price(_item)
    exchange_rate = _item.get("_exchange_rate") or 1

    net_sale = _item.get("net_amount")
    # net_sale already has the discount of the line in it, as unit_price does. ETA checks that
    # totalSale is quantity x unitPrice, and that netSale is totalSale less the discounts we send (none).
    total_sale = net_sale

    taxable_items = _get_taxable_items(_item)
    # ETA checks that the total is the net amount plus the taxes of the line
    item_total = _calculate_item_total(_item, net_sale, taxable_items)

    item_unit_type = frappe.get_value("UOM", _item.get("uom"), "eta_uom") or frappe.get_value(
        "ETA Settings", "ETA Settings", "eta_uom"
    )
    item_code = (
        _item.get("eta_item_code")
        or frappe.get_value("Item", _item.get("item_code"), "eta_item_code")
        or _item.get("item_code")
    )
    return {
        "unit_price": unit_price,
        "exchange_rate": exchange_rate,
        "net_sale": net_sale,
        "taxable_items": taxable_items,
        "item_total": item_total,
        "item_unit_type": item_unit_type,
        "item_code": item_code,
        "total_sale": total_sale,
    }


def get_pos_receipt_item_data() -> List[SingleItemData]:
    """Get the POS E-Receipt ItemData."""
    item_data = []
    for item in POS_INVOICE_RAW_DATA.get("items"):
        item_metrics = _get_item_metrics(item)
        item_data.append(
            SingleItemData(
                internalCode=item.get("item_code"),
                description=item.get("item_name"),
                itemType=item.get("eta_code_type", "EGS"),
                quantity=item.get("qty"),
                itemCode=item_metrics.get("item_code"),
                unitType=item_metrics.get("item_unit_type"),
                unitPrice=item_metrics.get("unit_price"),
                # TODO: Semi-validated, Hardcoded
                netSale=item_metrics.get("net_sale"),
                totalSale=item_metrics.get("total_sale"),
                taxableItems=item_metrics.get("taxable_items"),
                total=item_metrics.get("item_total"),
                # commercialDiscountData=[],
                # valueDifference=0,
                # itemDiscountData=[],
            )
        )
    return item_data

def get_pos_receipt_tax_totals(taxableItems):
    total = collections.defaultdict(int)
    for item in taxableItems:
        total[item.taxType] += frappe.utils.flt(item.amount, 5)

    tax_totals = []
    for tax_type, amount in total.items():
        tax_totals.append(SingleTaxTotal(
            taxType=tax_type,
            amount=amount
        )) 
    return tax_totals