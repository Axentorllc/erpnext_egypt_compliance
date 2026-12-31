frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["ETA Invoice Status"] = {
	method: "erpnext_egypt_compliance.erpnext_eta.dashboard_chart_source.eta_invoice_status.eta_invoice_status.get",
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
	],
};
