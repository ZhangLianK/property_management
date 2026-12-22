from frappe import _


def boot_session(bootinfo):
	default_module_labels = {
		"Property": (None, "", "Property", "属性", "资产"),
		"Billing": (None, "", "Billing", "发票", "账单"),
		"Payment": (None, "", "Payment", "收款"),
	}
	for sidebar in (bootinfo.get("module_sidebars") or {}).values():
		module = sidebar.get("module")
		if (
			sidebar.get("app") == "property_management"
			and module in default_module_labels
			and sidebar.get("label") in default_module_labels[module]
		):
			sidebar["label"] = _(module, context="Property Management Module")
