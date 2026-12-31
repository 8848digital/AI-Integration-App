import io

import frappe


def extract_pdf_text(file_bytes):
	import pdfplumber

	text_parts = []
	try:
		with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
			for page in pdf.pages:
				page_text = page.extract_text()
				if page_text:
					text_parts.append(page_text)
	except Exception:
		frappe.log_error(title="PDF text extraction failed", message=frappe.get_traceback())
	return "\n".join(text_parts)


def extract_docx_text(file_bytes):
	import docx

	try:
		document = docx.Document(io.BytesIO(file_bytes))
		return "\n".join(p.text for p in document.paragraphs if p.text)
	except Exception:
		frappe.log_error(title="DOCX text extraction failed", message=frappe.get_traceback())
		return ""


def extract_text_from_file(file_name, content):
	"""Dispatch to the right extractor for one file's bytes, based on its extension."""
	ext = (file_name or "").lower().rsplit(".", 1)[-1] if "." in (file_name or "") else ""
	if ext == "pdf":
		return extract_pdf_text(content)
	if ext == "docx":
		return extract_docx_text(content)
	if ext == "txt":
		return content.decode("utf-8", errors="ignore")
	return ""


def get_communication_files(communication_name):
	"""Fetch File rows attached to a Communication, text-extractable types only."""
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Communication", "attached_to_name": communication_name},
		fields=["name", "file_name"],
	)
	return [f for f in files if f.file_name and f.file_name.lower().rsplit(".", 1)[-1] in ("pdf", "docx", "txt")]


def build_attachment_text(communication_name):
	"""Fetch Files attached to a Communication and extract text content where possible.
	Unknown/unsupported file types (images, xlsx, etc.) are skipped, not an error."""
	chunks = []
	for f in get_communication_files(communication_name):
		try:
			file_doc = frappe.get_doc("File", f.name)
			content = file_doc.get_content()
		except Exception:
			frappe.log_error(title="Attachment read failed", message=frappe.get_traceback())
			continue

		text = extract_text_from_file(f.file_name, content)
		if text and text.strip():
			chunks.append(f"--- Attachment: {f.file_name} ---\n{text.strip()}")

	return "\n\n".join(chunks)


def copy_attachments_to_doc(source_doctype, source_name, target_doctype, target_name):
	"""Duplicate File records from a source doc onto a target doc (e.g. Communication -> Industry Interaction Request)."""
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": source_doctype, "attached_to_name": source_name},
		fields=["name"],
	)

	for f in files:
		try:
			file_doc = frappe.get_doc("File", f.name)
			new_file = frappe.copy_doc(file_doc)
			new_file.attached_to_doctype = target_doctype
			new_file.attached_to_name = target_name
			new_file.attached_to_field = None
			new_file.insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Attachment copy failed", message=frappe.get_traceback())
