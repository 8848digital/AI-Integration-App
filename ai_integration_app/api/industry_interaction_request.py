import frappe

LINK_FIELD_MAP = {
	"industry_name": ("industry", "Prospect"),
	"interaction_type": ("interaction_type", "Industry Interaction Type"),
	"industry_sector": ("industry_sector", "Industry Type"),
	"industry_classification": ("industry_classification", "Industry Classification"),
	"industry_category": ("industry_category", "Market Segment"),
}


def resolve_or_create_link(doctype, value):
	"""Match extracted text to an existing Link record by name, else create one."""
	if not value:
		return None
	if frappe.db.exists(doctype, value):
		return value

	match = frappe.db.get_value(doctype, {"name": ["like", f"%{value}%"]}, "name")
	if match:
		return match

	meta = frappe.get_meta(doctype)
	autoname = meta.autoname or ""
	if autoname.startswith("field:"):
		naming_field = autoname.split(":", 1)[1]
	else:
		naming_field = meta.get("title_field") or "name"

	new_doc = frappe.new_doc(doctype)
	new_doc.set(naming_field, value)
	new_doc.insert(ignore_permissions=True)
	return new_doc.name


def resolve_or_create_contact(contact_name, contact_email, contact_phone, prospect_name=None):
	"""Match an extracted contact to an existing Contact by email, else create one.
	Unlike resolve_or_create_link, this matches by email only (never by fuzzy name)
	since misattributing a person to the wrong Contact record is worse than leaving
	it blank for a human to fix."""
	if not contact_email:
		return None

	existing_name = frappe.db.get_value(
		"Contact Email", {"email_id": contact_email}, "parent"
	)
	if existing_name:
		contact = frappe.get_doc("Contact", existing_name)
	else:
		contact = frappe.new_doc("Contact")
		first_name = (contact_name or contact_email).split(" ")[0]
		contact.first_name = first_name
		if contact_name and " " in contact_name:
			contact.last_name = contact_name.split(" ", 1)[1]
		contact.append("email_ids", {"email_id": contact_email, "is_primary": 1})
		if contact_phone:
			contact.append("phone_nos", {"phone": contact_phone, "is_primary_phone": 1})

	if prospect_name:
		already_linked = any(
			link.link_doctype == "Prospect" and link.link_name == prospect_name
			for link in contact.links
		)
		if not already_linked:
			contact.append("links", {"link_doctype": "Prospect", "link_name": prospect_name})

	contact.save(ignore_permissions=True)
	return contact.name

def set_simple_fields(doc, extracted):
	simple_fields = [
		"industry_name", "contact_name", "contact_designation",
		"contact_email", "contact_phone", "locality", "website",
		"keywords", "problem_statement", "problem_summary",
	]
	for fieldname in simple_fields:
		value = extracted.get(fieldname)
		if not value:
			continue
		if fieldname == "website" and not value.startswith(("http://", "https://")):
			value = "https://" + value
		doc.set(fieldname, value)


def set_link_fields(doc, extracted):
	for source_field, (doc_field, link_doctype) in LINK_FIELD_MAP.items():
		value = extracted.get(source_field)
		if value:
			doc.set(doc_field, resolve_or_create_link(link_doctype, value))


FACULTY_EMPLOYEE_GROUP = "1"  # SAP Employee Group "1" = Group A Faculty, matching drona industry_interaction_request_utils.py


def set_departments_and_faculty(doc, extracted):
    for dept_name in extracted.get("departments") or []:
        if not frappe.db.exists("Departments IITB", dept_name):
            continue
        doc.append("departments", {"department": dept_name})

        faculty_employees = frappe.get_all(
            "Employee",
            filters={
                "custom_org_unit": dept_name,
                "status": "Active",
                "custom_employee_group": FACULTY_EMPLOYEE_GROUP,
            },
            pluck="name",
        )
        for employee in faculty_employees:
            doc.append("faculty", {"employee": employee, "department": dept_name})


def create_industry_interaction_request(extracted, source_communication=None):
	"""Create an Industry Interaction Request from System A's extracted JSON."""
	doc = frappe.new_doc("Industry Interaction Request")

	set_simple_fields(doc, extracted)
	set_link_fields(doc, extracted)
	set_departments_and_faculty(doc, extracted)

	contact_name_value = resolve_or_create_contact(
		extracted.get("contact_name"),
		extracted.get("contact_email"),
		extracted.get("contact_phone"),
		prospect_name=doc.industry,
	)
	if contact_name_value:
		doc.contact = contact_name_value

	if source_communication:
		doc.source_communication = source_communication
		doc.request_date = frappe.utils.today()

	# liaison_user is mandatory on this doctype but can't be determined from the
	# email alone (it needs institutional judgment on routing) - saved incomplete
	# for a human to complete. contact is now auto-resolved above when an email
	# was extracted; it stays blank only if contact_email was missing.
	doc.insert(ignore_permissions=True, ignore_mandatory=True)
	frappe.db.commit()
	return doc
