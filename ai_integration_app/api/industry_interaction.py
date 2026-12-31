import frappe

from ai_integration_app.api.email_attachments import copy_attachments_to_doc
from ai_integration_app.api.industry_interaction_request import (
	create_industry_interaction_request,
)
from ai_integration_app.api.system_a_client import extract_fields_from_email


@frappe.whitelist()
def process_email(subject, sender_email, sender_name=None, body=None, received_on=None):
	"""
	Whitelisted entrypoint: takes raw email fields, sends them to System A for
	extraction, and creates an Industry Interaction Request from the result.

	Call as: POST /api/method/ai_integration_app.api.industry_interaction.process_email
	"""
	extracted = extract_fields_from_email(subject, sender_email, sender_name, body, received_on)
	doc = create_industry_interaction_request(extracted)
	return {
		"success": True,
		"industry_interaction_request": doc.name,
		"extracted": extracted,
	}


def should_process_communication(doc):
	if doc.communication_type != "Communication":
		return False
	if doc.sent_or_received != "Received":
		return False
	if not doc.email_account:
		return False

	monitored_accounts = frappe.conf.get("ai_integration_monitored_email_accounts") or []
	if monitored_accounts and doc.email_account not in monitored_accounts:
		return False

	return True


def on_communication_received(doc, method):
	"""Hook: Communication.after_insert — fired for every pulled/received email."""
	if not should_process_communication(doc):
		return

	frappe.enqueue(
		"ai_integration_app.api.industry_interaction.process_communication",
		queue="long",
		communication_name=doc.name,
		enqueue_after_commit=True,
	)


def process_communication(communication_name):
	"""Background job: reuses extract_fields_from_email / create_industry_interaction_request
	for a Communication, without an HTTP round-trip."""
	comm = frappe.get_doc("Communication", communication_name)

	if frappe.db.exists("Industry Interaction Request", {"source_communication": comm.name}):
		return

	# Attachment content is deliberately NOT sent to System A for extraction right
	# now (only the raw email body is) - the file itself is still copied onto the
	# created record below, just not processed by the AI model.
	try:
		extracted = extract_fields_from_email(
			subject=comm.subject,
			sender_email=comm.sender,
			sender_name=comm.sender_full_name,
			body=comm.content,
			received_on=comm.communication_date,
		)
		doc = create_industry_interaction_request(extracted, source_communication=comm.name)
	except Exception:
		frappe.log_error(
			title="Industry Interaction Request creation failed",
			message=frappe.get_traceback(),
		)
		return

	copy_attachments_to_doc("Communication", communication_name, "Industry Interaction Request", doc.name)

	try:
		comm.reference_doctype = doc.doctype
		comm.reference_name = doc.name
		comm.save(ignore_permissions=True)
		frappe.db.commit()
	except frappe.DoesNotExistError:
		frappe.db.commit()
