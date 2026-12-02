"""Legacy counter state/precision and one-message boundaries, no site or HTTP."""

import csv
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import icv
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


@pytest.fixture
def counter(monkeypatch):
    company = Document(doctype='Company', name='SYNTHETIC', custom_basic_auth_from_production='SYNTHETIC-P',
        custom_basic_auth_from_csid='SYNTHETIC-C')
    source = Document(doctype='Sales Invoice', name='SYNTHETIC-INV', company=company.name,
        custom_zatca_pos_name=None, custom_zatca_icv=None, db_set=Mock())
    db = SimpleNamespace(exists=Mock(return_value=True), sql=Mock(return_value=[dict(last_issued_icv=100, active=1)]),
        get_value=Mock(return_value=100), set_value=Mock(), commit=Mock(), rollback=Mock())
    def throw(message, *, exc):
        runtime.messages.append(message)
        raise exc
    runtime = SimpleNamespace(db=db, get_doc=Mock(return_value=company),
        get_meta=lambda dt: SimpleNamespace(has_field=lambda field: True), log_error=Mock(),
        throw=throw, messages=[])
    monkeypatch.setattr(icv, 'frappe', runtime)
    monkeypatch.setattr(icv, '_', str)
    monkeypatch.setattr(icv, 'now_datetime', lambda: '2026-12-02 10:00:00')
    return SimpleNamespace(runtime=runtime, db=db, source=source, company=company)


def unchanged(c):
    c.db.set_value.assert_not_called()
    c.db.commit.assert_not_called()
    c.db.rollback.assert_not_called()
    c.source.db_set.assert_not_called()


@pytest.mark.parametrize('purpose', ['Production', 'Compliance'])
@pytest.mark.parametrize('active', [0, '0', False, None, '', 'unknown', 1.0])
def test_inactive_or_unverified_rows_hold_before_counter_owner_or_source_writes(counter, purpose, active):
    c = counter
    c.db.sql.return_value = [dict(last_issued_icv=100, active=active)]
    with pytest.raises(icv.LegacyCounterError) as caught:
        icv.get_icv(c.source, purpose)
    assert caught.value.code == 'legacy_icv_counter_inactive'
    assert c.runtime.messages == [icv.COUNTER_REVIEW]
    assert c.runtime.log_error.call_args.kwargs['message'] == caught.value.code
    unchanged(c)


@pytest.mark.parametrize('value', [None, -1, True, 1.5, '01', '1.0', '١', '9' * 65])
@pytest.mark.parametrize('operation', ['allocate', 'seed'])
def test_missing_or_noncanonical_position_cannot_be_inferred_to_be_zero(counter, value, operation):
    c = counter
    c.db.sql.return_value = [dict(last_issued_icv=value, active=1)]
    with pytest.raises(icv.LegacyCounterError) as caught:
        if operation == 'allocate': icv.get_icv(c.source)
        else: icv.seed_company_counter(c.company.name, 200)
    assert caught.value.code == 'legacy_icv_counter_value'
    unchanged(c)


@pytest.mark.parametrize('active', [1, '1', True])
def test_active_zero_and_large_integer_values_keep_exact_next_allocation(counter, active):
    c = counter
    for current in (0, 9007199254740993):
        c.db.sql.return_value = [dict(last_issued_icv=current, active=active)]
        assert icv.get_icv(c.source, 'Compliance') == str(current + 1)
        assert c.db.set_value.call_args.args[2]['last_issued_icv'] == current + 1
    c.source.db_set.assert_not_called()
    c.db.commit.assert_not_called()


@pytest.mark.parametrize('operation', ['allocate', 'seed'])
def test_storage_failure_is_static_without_private_exception_context(counter, operation):
    c = counter
    c.db.sql.side_effect = RuntimeError('PRIVATE DATABASE PARAMETERS')
    with pytest.raises(icv.LegacyCounterError) as caught:
        if operation == 'allocate': icv.get_icv(c.source)
        else: icv.seed_company_counter(c.company.name, 200)
    assert caught.value.code == 'legacy_icv_counter_storage' and caught.value.__context__ is None
    assert 'PRIVATE' not in str(caught.value) and 'PRIVATE' not in repr(c.runtime.log_error.call_args)
    unchanged(c)


@pytest.mark.parametrize('rows', [[], [dict(active=1), dict(active=1)]])
def test_missing_or_ambiguous_locked_row_never_grants_new_allocation(counter, rows):
    c = counter
    c.db.sql.return_value = rows
    with pytest.raises(icv.LegacyCounterError, match=icv.COUNTER_REVIEW):
        icv.get_icv(c.source)
    unchanged(c)


def test_seed_uses_the_locked_value_instead_of_a_stale_unlocked_read(counter):
    c = counter
    c.db.get_value.return_value = 10
    assert icv.seed_company_counter(c.company.name, 99)['last_issued_icv'] == 100
    c.db.get_value.assert_not_called()
    assert all(call.args[0] != 'ZATCA ICV Counter' for call in c.db.set_value.call_args_list)
    c.db.commit.assert_not_called()


@pytest.mark.parametrize('stored', [None, 77])
def test_debug_and_recorded_production_identity_reads_do_not_allocate_or_reactivate(counter, stored):
    c = counter
    c.source.custom_zatca_icv = stored
    c.db.sql.side_effect = AssertionError('No locking writer for local identity reads')
    assert icv.get_icv(c.source, debug=True) == ('101' if stored is None else '77')
    if stored is not None:
        assert icv.get_icv(c.source) == '77'
    unchanged(c)


def test_arabic_display_keeps_one_english_diagnostic_and_does_not_depend_on_logging(counter, monkeypatch):
    c = counter
    path = Path(__file__).resolve().parents[2] / 'translations/ar.csv'
    with path.open(newline='', encoding='utf-8') as file:
        catalog = {row[0]: row[1] for row in csv.reader(file) if len(row) > 1}
    assert icv.NATIVE_SEED_REVIEW in catalog and any('\u0600' <= character <= '\u06ff' for character in catalog[icv.NATIVE_SEED_REVIEW])
    monkeypatch.setattr(icv, '_', lambda text: catalog.get(text, text))
    c.db.sql.return_value = [dict(last_issued_icv=100, active=0)]
    with pytest.raises(icv.LegacyCounterError) as caught:
        icv.get_icv(c.source)
    assert c.runtime.messages == [catalog[icv.COUNTER_REVIEW]]
    assert str(caught.value) == icv.COUNTER_REVIEW
    assert c.runtime.log_error.call_args.kwargs['message'] == 'legacy_icv_counter_inactive'
    c.runtime.log_error.side_effect = RuntimeError('PRIVATE LOG FAILURE')
    with pytest.raises(icv.LegacyCounterError) as caught:
        icv.get_icv(c.source)
    assert caught.value.__context__ is None and 'PRIVATE' not in str(caught.value)
    unchanged(c)


@pytest.mark.parametrize('marker', ['30000000-0000-4000-8000-000000000001', 'MALFORMED-NATIVE-MARKER'])
def test_native_owner_marker_prevents_legacy_counter_creation_or_seeding(counter, marker):
    c = counter
    c.company.custom_zatca_native_chain = marker
    with pytest.raises(icv.LegacyCounterError) as caught:
        icv.seed_company_counter(c.company.name, 200)
    assert caught.value.code == 'legacy_icv_native_seed' and str(caught.value) == icv.NATIVE_SEED_REVIEW
    c.db.exists.assert_not_called()
    c.db.sql.assert_not_called()
    unchanged(c)


def test_an_unmarked_copy_of_registered_native_material_cannot_be_seeded(counter, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import native_owner_registry
    c = counter
    lookup = Mock(return_value=True)
    monkeypatch.setattr(native_owner_registry, 'has_registered_native_material', lookup)
    with pytest.raises(icv.LegacyCounterError):
        icv.seed_company_counter(c.company.name, 200)
    lookup.assert_called_once_with(c.runtime, c.company, environment=None)
    c.db.exists.assert_not_called()
    unchanged(c)


def test_native_registry_failure_is_review_before_any_counter_creation(counter, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import native_owner_registry
    from zatca_erpgulf.zatca_erpgulf.credential_material import CredentialConfigurationError
    c = counter
    monkeypatch.setattr(native_owner_registry, 'has_registered_native_material',
        Mock(side_effect=CredentialConfigurationError('native_owner_registry_review')))
    with pytest.raises(icv.LegacyCounterError) as caught:
        icv.seed_company_counter(c.company.name, 200)
    assert caught.value.code == 'legacy_icv_native_registry_review' and caught.value.__context__ is None
    c.db.exists.assert_not_called()
    unchanged(c)
