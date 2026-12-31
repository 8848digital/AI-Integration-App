import frappe
import requests
from frappe import _


def get_system_a_config():
	conf = frappe.conf
	url = conf.get("ai_integration_system_a_url")
	api_key = conf.get("ai_integration_system_a_api_key")
	api_secret = conf.get("ai_integration_system_a_api_secret")
	if not url:
		frappe.throw(_("System A URL is not configured (ai_integration_system_a_url)"))
	return url, api_key, api_secret


def extract_fields_from_email(subject, sender_email, sender_name, body, received_on=None, attachment=None):
	"""Send raw email content to System A's analyze_email_remote and return the extracted fields.
	`attachment` (extracted attachment text, if any) is sent as its own field, separate from
	`body`, so System A's prompt can give it its own clearly-labelled section instead of it being
	buried at the end of a long concatenated body."""
	url, api_key, api_secret = get_system_a_config()
	endpoint = url.rstrip("/") + "/api/method/ai_integration_app.ai_integration_app.api.analyze_email_remote"

	known_departments = frappe.get_all("Departments IITB", pluck="name")

	payload = {
		"subject": subject,
		"sender_email": sender_email,
		"sender_name": sender_name,
		"body": body,
		"attachment": attachment or "",
		"received_on": str(received_on) if received_on else frappe.utils.now(),
		"known_departments": known_departments,
	}

	headers = {"Content-Type": "application/json"}
	if api_key and api_secret:
		headers["Authorization"] = f"token {api_key}:{api_secret}"

	try:
		response = requests.post(endpoint, json=payload, headers=headers, timeout=180)
		response.raise_for_status()
	except requests.exceptions.RequestException as e:
		frappe.throw(_("Could not reach System A for email extraction: {0}").format(str(e)))

	# Frappe whitelisted methods wrap the return value in {"message": ...}
	return response.json().get("message", {})
