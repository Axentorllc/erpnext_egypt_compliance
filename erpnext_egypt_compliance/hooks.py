from . import __version__ as app_version

app_name = "erpnext_egypt_compliance"
app_title = "ERPNext ETA"
app_publisher = "Axentor, LLC"
app_description = "Integration for Egyptian Tax Authority"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "apps@axentor.co"
app_license = "CC"


doctype_js = {
    "Sales Invoice": "erpnext_eta/public/js/sales_invoice.js",
    "POS Invoice": "erpnext_eta/public/js/pos_invoice.js",
    "Item": "erpnext_eta/public/js/item.js",
	"Sales Taxes and Charges Template": "erpnext_eta/public/js/sales_taxes_and_charges_template.js",
}

doc_events = {
    "Sales Invoice": {
        "before_insert": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.clear_eta_result_on_amend",
        "before_submit": "erpnext_egypt_compliance.erpnext_eta.pre_validation.validate_eta_before_submit",
        "before_cancel": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.block_cancel_if_live_at_eta",
        # before_cancel is skipped under ignore_validate, which cancelling a POS Closing Entry sets
        "on_cancel": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.block_cancel_if_live_at_eta",
    },
    "POS Invoice": {
        "before_insert": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.clear_eta_result_on_amend",
        "before_cancel": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.block_cancel_if_live_at_eta",
        # before_cancel is skipped under ignore_validate, which cancelling a POS Closing Entry sets
        "on_cancel": "erpnext_egypt_compliance.erpnext_eta.invoice_lock.block_cancel_if_live_at_eta",
    },
    "UOM": {
        "before_insert": "erpnext_egypt_compliance.erpnext_eta.uom_mapping.set_default_eta_uom",
    },
}

after_migrate = "erpnext_egypt_compliance.migrate.after_migrate"
# after_sync, not after_install: fixtures (ETA UOM, UOM-eta_uom field) sync after after_install.
# Existing sites get the same one-time fill from patches/set_default_eta_uom.py.
after_sync = "erpnext_egypt_compliance.erpnext_eta.uom_mapping.apply_default_eta_uom"
# v15 setup wizard inserts UOMs without running before_insert, so fill them once it finishes
setup_wizard_success = "erpnext_egypt_compliance.erpnext_eta.uom_mapping.fill_after_setup_wizard"
after_uninstall = "erpnext_egypt_compliance.uninstall.after_uninstall"

# User Data Protection
# --------------------

user_data_fields = [
    {
        "doctype": "{doctype_1}",
        "filter_by": "{filter_by}",
        "redact_fields": ["{field_1}", "{field_2}"],
        "partial": 1,
    },
    {
        "doctype": "{doctype_2}",
        "filter_by": "{filter_by}",
        "partial": 1,
    },
    {
        "doctype": "{doctype_3}",
        "strict": False,
    },
    {"doctype": "{doctype_4}"},
]

scheduler_events = {
    "hourly_long": [
        "erpnext_egypt_compliance.erpnext_eta.main.autosubmit_eta_batch_process",
        "erpnext_egypt_compliance.erpnext_eta.utils.autofetch_eta_status_process",
        "erpnext_egypt_compliance.erpnext_eta.utils.check_unsigned_invoices_and_notify",
        "erpnext_egypt_compliance.erpnext_eta.utils.check_not_submitted_invoices_and_notify",
    ],
}

# Testing
# -------
# a CI site skips the setup wizard: complete it first, as ERPNext and HRMS do, so test records can be made
before_tests = "erpnext_egypt_compliance.erpnext_eta.before_tests.before_tests"


# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"erpnext_egypt_compliance.auth.validate"
# ]


fixtures = [
    {
        "dt": "Role",
        "filters": [
            [
                "name",
                "in",
                [
                    "ETA Manager",
                ],
            ]
        ],
    },
    {"dt": "ETA UOM"},
    {"dt": "ETA Activity Code"},
    {"dt": "ETA Tax Type"},
    {
        "dt": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "UOM-eta_uom",
                    "Sales Invoice Item-eta_code_type",
                    "Sales Invoice Item-eta_item_code",
                    "Sales Invoice Item-eta_uom",
                    "Sales Invoice-eta_details",
                    "Sales Invoice-eta_status",
                    "Sales Invoice-eta_submission_id",
                    "Sales Invoice-eta_uuid",
                    # "Sales Invoice-signature_status",
                    "Sales Invoice-eta_response_cb",
                    "Sales Invoice-eta_hash_key",
                    "Sales Invoice-eta_long_key",
                    "Sales Invoice-eta_signature",
                    "Sales Invoice-eta_exchange_rate",
                    "Sales Invoice-eta_cancellation_reason",
					"Sales Invoice-custom_eta_more_details",
                    "POS Invoice-eta_details",
                    "POS Invoice-custom_eta_status",
                    "POS Invoice-custom_eta_submission_id",
                    "POS Invoice-custom_eta_uuid",
                    "POS Invoice-custom_eta_long_id",
                    "POS Invoice-custom_eta_hash_key",
                    "Company-eta_details",
                    "Company-eta_issuer_type",
                    "Company-eta_tax_id",
                    "Company-eta_cb",
                    "Company-eta_issuer_name",
                    "Company-eta_default_branch",
                    "Company-eta_default_activity_code",
                    "Company-custom_enable_ereceipt",
                    "Company-show_discount_on_tax_invoice",
                    "Price List-show_discount_on_tax_invoice",
                    # "Company-eta_document_type_version",
                    # "Company-eta_company_environment",
                    "Address-building_number",
                    "Customer-eta_details",
                    "Customer-eta_receiver_type",
                    "Branch-eta_details",
                    "Branch-is_eta_branch",
                    "Branch-eta_sb",
                    "Branch-eta_branch_id",
                    "Branch-eta_cb1",
                    "Branch-eta_branch_address",
                    "Sales Taxes and Charges-eta_tax_type",
                    "Sales Taxes and Charges-eta_tax_sub_type",
                    "Sales Taxes and Charges-disable_eta",
                    "Item Group-eta_details",
                    "Item Group-eta_code_type",
                    "Item Group-eta_cb_1",
                    "Item Group-eta_item_code",
                    "Item Group-eta_cb_2",
                    "Item Group-gpc",
                    "Brand-eta_details",
                    "Brand-eta_code_type",
                    "Brand-eta_cb_1",
                    "Brand-eta_item_code",
                    "Brand-eta_cb_2",
                    "Brand-gpc",
                    "Item-eta_details_inherit",
                    "Item-eta_inherit_brand",
                    "Item-override_eta_cb",
                    "Item-eta_inherit_item_group",
                    "Item-eta_details",
                    "Item-eta_code_type",
                    "Item-eta_cb",
                    "Item-eta_item_code",
                    "Item-eta_cb_2",
                    "Item-gpc",
                ],
            ]
        ],
    },
]
