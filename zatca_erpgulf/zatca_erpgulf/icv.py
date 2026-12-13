import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import frappe
from .issuing_reads import read_issuing_doc
from frappe import _
from frappe.utils import now_datetime, cint
from .issuing_attempt import IssuingAttemptError


COUNTER_REVIEW = 'The selected ZATCA ICV counter is inactive or could not be verified. No new ICV was allocated and no counter was seeded. Review the issuing unit before continuing.'
NATIVE_SEED_REVIEW = 'These saved ZATCA credentials or their owner are registered in native issuance custody. Legacy counter seeding is not allowed. Existing counters and issuance history were preserved.'


class LegacyCounterError(IssuingAttemptError):
	def __init__(self, code, message=COUNTER_REVIEW):
		super().__init__(code)
		self.template = message
		self.args = (message,)


def _counter_review(code, message=COUNTER_REVIEW):
	# Static English diagnostics; translate only the one operator message.
	error = LegacyCounterError(code, message)
	try:
		frappe.log_error(title='ZATCA legacy ICV counter review', message=code)
		error.diagnostic_logged = True
	except Exception:
		pass
	frappe.throw(_(message), exc=error)
	raise error


def _locked_counter(name):
	"""Read active state and value under the same allocation/seeding lock.

	The caller owns its existing transaction. No commit, rollback, row creation
	or reactivation happens here. A missing active value is not an active row.
	"""
	failed = False
	try:
		rows = frappe.db.sql('select last_issued_icv, active from `tabZATCA ICV Counter` '
			'where name=%s for update', (name,), as_dict=True)
	except Exception:
		failed = True
	if failed:
		_counter_review('legacy_icv_counter_storage')
	if len(rows) != 1:
		_counter_review('legacy_icv_counter_missing')
	row = rows[0]
	getter = row.get if callable(getattr(row, 'get', None)) else lambda field: getattr(row, field, None)
	active = getter('active')
	if type(active) not in (int, str, bool) or active not in (1, '1', True):
		_counter_review('legacy_icv_counter_inactive')
	from .dispatch_store import _counter, DispatchStoreError
	value = getter('last_issued_icv')
	invalid = type(value) not in (int, str)
	if not invalid:
		try:
			value = _counter(str(value), zero=True)
		except DispatchStoreError:
			invalid = True
	if invalid:
		_counter_review('legacy_icv_counter_value')
	return value


def _setting_for(doc):
	name = getattr(doc, "custom_zatca_pos_name", None)
	if name:
		return read_issuing_doc(frappe, "ZATCA Multiple Setting", name)
	return None


def _issuing_unit(doc, environment):
	setting = _setting_for(doc)
	if setting:
		credential = setting.get("custom_final_auth_csid") or setting.get("custom_basic_auth_from_csid") or setting.name
		return "setting:" + hashlib.sha256(str(credential).encode()).hexdigest()[:24]
	company = read_issuing_doc(frappe, "Company", doc.company)
	credential = company.get("custom_basic_auth_from_production") if environment == "Production" else company.get("custom_basic_auth_from_csid")
	return "company:" + hashlib.sha256(str(credential or doc.company).encode()).hexdigest()[:24]


def _counter_key(company, issuing_unit, environment):
	return "{}-{}-{}".format(company, issuing_unit, environment).replace("/", "-")[:140]


def _get_or_create_counter(company, issuing_unit, environment):
	key = _counter_key(company, issuing_unit, environment)
	if not frappe.db.exists("ZATCA ICV Counter", key):
		try:
			frappe.get_doc({
				"doctype": "ZATCA ICV Counter",
				"name": key,
				"counter_key": key,
				"company": company,
				"issuing_unit": issuing_unit,
				"environment": environment,
				"last_issued_icv": 0,
				"active": 1,
			}).insert(ignore_permissions=True)
		except frappe.DuplicateEntryError:
			pass
	return key


def get_icv(doc, environment="Production", debug=False):
	"""Allocate within the selected chain; only production owns invoice fields.

	Compliance keeps its dedicated counter for compatibility, but must never
	overwrite the source invoice's live ICV or issuing unit. Debug only reads.
	"""
	from .native_preparation import active_preparation, NativePreparationError
	prepared=active_preparation(frappe)
	if prepared is not None:
		prepared.require_source(doc,frappe)
		if environment!='Production' or debug:
			raise NativePreparationError('native_preparation_purpose')
		return prepared.icv

	if environment == "Debug" or debug:
		from .issuing_attempt import ACTIVE
		current = ACTIVE.get()
		if current is not None and current.purpose == 'debug':
			identity = current.debug_identity(doc)
			if identity is not None:
				return identity[0]
		if doc and frappe.get_meta(doc.doctype).has_field(fieldname := "custom_zatca_icv") and doc.get(fieldname):
			return str(cint(doc.get(fieldname)))
		issuing_unit = _issuing_unit(doc, "Production")
		name = _counter_key(doc.company, issuing_unit, "Production")
		last = frappe.db.get_value("ZATCA ICV Counter", name, "last_issued_icv") or 0
		return str(cint(last) + 1)

	if not doc or not getattr(doc, "company", None):
		frappe.throw(_("Company is required before generating ZATCA ICV."))

	if environment == "Production":
		from .native_preparation import reject_legacy_native_preparation
		reject_legacy_native_preparation(doc,frappe)

	fieldname = "custom_zatca_icv"
	if environment == "Production" and frappe.get_meta(doc.doctype).has_field(fieldname) and doc.get(fieldname):
		return str(cint(doc.get(fieldname)))

	issuing_unit = _issuing_unit(doc, environment)
	name = _get_or_create_counter(doc.company, issuing_unit, environment)
	# Refuse an inactive/missing row before owner-pointer or source writes.
	current = _locked_counter(name)
	if environment == "Production":
		setting = _setting_for(doc)
		if setting and frappe.get_meta("ZATCA Multiple Setting").has_field("custom_zatca_icv_counter"):
			frappe.db.set_value("ZATCA Multiple Setting", setting.name, "custom_zatca_icv_counter", name, update_modified=False)
		elif frappe.get_meta("Company").has_field("custom_zatca_icv_counter"):
			frappe.db.set_value("Company", doc.company, "custom_zatca_icv_counter", name, update_modified=False)

	next_icv = cint(current) + 1
	frappe.db.set_value("ZATCA ICV Counter", name, {
		"last_issued_icv": next_icv,
		"last_invoice": doc.name,
		"last_invoice_doctype": doc.doctype,
		"last_issued_at": now_datetime(),
	}, update_modified=False)
	if environment == "Production" and frappe.get_meta(doc.doctype).has_field(fieldname):
		doc.db_set(fieldname, next_icv, commit=True, update_modified=False)
	if environment == "Production" and frappe.get_meta(doc.doctype).has_field("custom_zatca_issuing_unit"):
		doc.db_set("custom_zatca_issuing_unit", issuing_unit, commit=True, update_modified=False)
	return str(next_icv)


def seed_company_counter(company, last_icv):
	"""One-time migration helper; never lowers an existing production counter."""
	company_doc = frappe.get_doc("Company", company)
	from .credential_material import NATIVE_OWNER_MARKER, CredentialConfigurationError
	from .native_owner_registry import has_registered_native_material
	# Native ownership survives rollout-off and credential copies. Refuse before
	# even creating a parallel legacy counter or publishing its owner pointer.
	native = company_doc.get(NATIVE_OWNER_MARKER) not in (None, '')
	failed = False
	if not native:
		try:
			native = has_registered_native_material(frappe, company_doc, environment=company_doc.get('custom_select'))
		except CredentialConfigurationError:
			failed = True
	if failed:
		_counter_review('legacy_icv_native_registry_review')
	if native:
		_counter_review('legacy_icv_native_seed', NATIVE_SEED_REVIEW)
	class _Doc:
		pass
	doc = _Doc()
	doc.company = company
	doc.custom_zatca_pos_name = None
	issuing_unit = _issuing_unit(doc, "Production")
	name = _get_or_create_counter(company, issuing_unit, "Production")
	# A concurrent allocator cannot advance between this comparison and write.
	# Seeding must never overwrite that already generated increase.
	current = cint(_locked_counter(name))
	if cint(last_icv) > current:
		frappe.db.set_value("ZATCA ICV Counter", name, "last_issued_icv", cint(last_icv), update_modified=False)
	if frappe.get_meta("Company").has_field("custom_zatca_icv_counter"):
		frappe.db.set_value("Company", company, "custom_zatca_icv_counter", name, update_modified=False)
	return {"counter": name, "last_issued_icv": max(current, cint(last_icv))}


def seed_phase2_counters_from_existing_xml():
	"""Initialize Phase-2 company counters from stored production XML, never lowering values."""
	files_path = Path(frappe.get_site_path("private", "files"))
	max_by_company = {}
	results = []
	for path in files_path.glob("*.xml"):
		if "DEBUG" in path.name.upper() or not ("Cleared xml file" in path.name or "final_xml_after_indent" in path.name):
			continue
		try:
			content = path.read_text(encoding="utf-8", errors="ignore")
			content = content[content.find("<Invoice"):]
			root = ET.fromstring(content)
			ns = "urn:oasis:names:specification:ubl:schema:xsd:"
			vat_node = root.find(".//{" + ns + "CommonBasicComponents-2}CompanyID")
			if vat_node is None or not vat_node.text:
				continue
			company = frappe.db.get_value("Company", {"tax_id": vat_node.text.strip()}, "name")
			if not company:
				continue
			for ref in root.findall(".//{" + ns + "CommonAggregateComponents-2}AdditionalDocumentReference"):
				id_node = ref.find("{" + ns + "CommonBasicComponents-2}ID")
				value_node = ref.find("{" + ns + "CommonBasicComponents-2}UUID")
				if id_node is not None and id_node.text == "ICV" and value_node is not None and re.fullmatch(r"\d+", value_node.text or ""):
					max_by_company[company] = max(max_by_company.get(company, 0), cint(value_node.text))
		except (OSError, ET.ParseError, ValueError, TypeError):
			continue

	for company in frappe.get_all("Company", filters={"custom_phase_1_or_2": "Phase-2"}, pluck="name"):
		# Do not initialize an unknown company to zero: absence of a stored XML
		# file is not proof that no production invoice was issued.
		if company in max_by_company:
			results.append(seed_company_counter(company, max_by_company[company]))
	return {"companies": len(results), "results": results, "xml_companies": len(max_by_company)}
