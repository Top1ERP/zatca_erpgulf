"""Actual legacy counter locks on fixture-owned Unix-only InnoDB.

Masters/source writes are explicit framework doubles. No installed ERP, live
Company, authority HTTP, cutover, counter retirement or new epoch is operated.
"""

from datetime import datetime
import os
from threading import Event, Thread, local
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pymysql
import pytest

from zatca_erpgulf.zatca_erpgulf import icv
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_journal_repository_mariadb import isolated_server, connections


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned Unix SQL only')


class CounterDatabase:
    def __init__(self, connection, runtime):
        self.connection, self.runtime = connection, runtime
        self.writes, self.commits = [], 0
        self.before_write = None

    def sql(self, statement, values=(), *, as_dict=True):
        with self.connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(statement, values)
            return cursor.fetchall()

    def exists(self, doctype, name):
        assert doctype == 'ZATCA ICV Counter'
        return bool(self.sql('SELECT name FROM `tabZATCA ICV Counter` WHERE name=%s', (name,)))

    def get_value(self, doctype, name, field):
        assert doctype == 'ZATCA ICV Counter' and field == 'last_issued_icv'
        return self.sql('SELECT last_issued_icv FROM `tabZATCA ICV Counter` WHERE name=%s', (name,))[0][field]

    def set_value(self, doctype, name, field, value=None, *, update_modified=False):
        if self.before_write is not None:
            self.before_write(doctype, name, field, value)
        self.writes.append((doctype, name, field, value))
        if doctype != 'ZATCA ICV Counter':
            assert doctype in ('Company', 'ZATCA Multiple Setting') and field == 'custom_zatca_icv_counter'
            self.runtime.owner_writes.append((doctype, name, value))
            return
        values = field if isinstance(field, dict) else {field: value}
        assert set(values) <= {'last_issued_icv', 'last_invoice', 'last_invoice_doctype', 'last_issued_at'}
        self.sql('UPDATE `tabZATCA ICV Counter` SET ' + ','.join('`'+key+'`=%s' for key in values) +
            ' WHERE name=%s', (*values.values(), name))

    def commit(self):
        self.connection.commit()
        self.commits += 1


class CounterRuntime:
    def __init__(self, company, device):
        self.local = local()
        self.company, self.device = company, device
        self.owner_writes, self.source_writes, self.messages = [], [], []
        self.log_error = Mock()

    @property
    def db(self):
        return self.local.database

    def get_doc(self, doctype, name):
        doc = self.company if doctype == 'Company' else self.device
        assert (doc.doctype, doc.name) == (doctype, name)
        return doc

    def get_meta(self, doctype):
        return SimpleNamespace(has_field=lambda field: field in
            ('custom_zatca_icv', 'custom_zatca_issuing_unit', 'custom_zatca_icv_counter'))

    def throw(self, text, *, exc):
        self.messages.append(text)
        raise exc


@pytest.fixture
def counter(connections, monkeypatch, request):
    kind = getattr(request, 'param', 'company')
    suffix = str(uuid4())
    company = Document(doctype='Company', name='SYNTHETIC-'+suffix,
        custom_basic_auth_from_production='SYNTHETIC-P-'+suffix, custom_basic_auth_from_csid='SYNTHETIC-C-'+suffix)
    device = Document(doctype='ZATCA Multiple Setting', name='SYNTHETIC-DEVICE-'+suffix,
        custom_final_auth_csid='SYNTHETIC-DP-'+suffix, custom_basic_auth_from_csid='SYNTHETIC-DC-'+suffix)
    runtime = CounterRuntime(company, device)
    connection = connections()
    runtime.local.database = database = CounterDatabase(connection, runtime)
    monkeypatch.setattr(icv, 'frappe', runtime)
    monkeypatch.setattr(icv, '_', str)
    monkeypatch.setattr(icv, 'now_datetime', lambda: datetime(2026, 12, 2, 10))
    def source(doctype='Sales Invoice'):
        doc = Document(doctype=doctype, name='SYNTHETIC-INV-'+str(uuid4()), company=company.name,
            custom_zatca_pos_name=device.name if kind == 'device' else None, custom_zatca_icv=None)
        def db_set(field, value, *, commit, update_modified):
            runtime.source_writes.append((doc.name, field, value))
            setattr(doc, field, value)
            if commit:
                runtime.db.commit()  # Explicit simulation of existing legacy behavior.
        doc.db_set = db_set
        return doc
    names = {purpose: icv._counter_key(company.name, icv._issuing_unit(source(), purpose), purpose)
        for purpose in ('Production', 'Compliance')}
    with connection.cursor() as cursor:
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabZATCA ICV Counter` (name VARCHAR(140) PRIMARY KEY,'
            'active TINYINT,last_issued_icv BIGINT,last_invoice VARCHAR(140),last_invoice_doctype VARCHAR(140),'
            'last_issued_at DATETIME(6)) ENGINE=InnoDB')
        for name in names.values():
            cursor.execute('INSERT INTO `tabZATCA ICV Counter` (name,active,last_issued_icv) VALUES (%s,1,100)', (name,))
    connection.commit()
    def read(purpose='Production'):
        return database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s', (names[purpose],))[0]
    return SimpleNamespace(runtime=runtime, database=database, connection=connection, connections=connections,
        source=source, names=names, company=company, read=read)


@pytest.mark.parametrize('counter', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('doctype', ['Sales Invoice', 'POS Invoice'])
@pytest.mark.parametrize('purpose', ['Production', 'Compliance'])
def test_inactive_counter_never_changes_owner_source_or_generated_position(counter, doctype, purpose):
    c = counter
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET active=0 WHERE name=%s', (c.names[purpose],))
    c.connection.commit()
    before = c.read(purpose)
    with pytest.raises(icv.LegacyCounterError):
        icv.get_icv(c.source(doctype), purpose)
    assert c.read(purpose) == before and not c.database.writes and c.database.commits == 0
    assert not c.runtime.owner_writes and not c.runtime.source_writes


def test_inactive_seed_cannot_publish_an_owner_pointer_or_change_its_value(counter):
    c = counter
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET active=0 WHERE name=%s', (c.names['Production'],))
    c.connection.commit()
    with pytest.raises(icv.LegacyCounterError):
        icv.seed_company_counter(c.company.name, 200)
    assert c.read()['last_issued_icv'] == 100 and not c.database.writes and not c.runtime.owner_writes


@pytest.mark.parametrize('field', ['active', 'last_issued_icv'])
def test_missing_state_or_position_is_not_inferred_to_be_active_or_zero(counter, field):
    c = counter
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET `'+field+'`=NULL WHERE name=%s', (c.names['Production'],))
    c.connection.commit()
    with pytest.raises(icv.LegacyCounterError):
        icv.get_icv(c.source())
    assert not c.database.writes and not c.runtime.source_writes


def test_current_lock_observes_retirement_hidden_by_an_older_repeatable_read(counter):
    c = counter
    peer = c.connections()
    database = CounterDatabase(peer, c.runtime)
    assert database.sql('SELECT active FROM `tabZATCA ICV Counter` WHERE name=%s', (c.names['Production'],))[0]['active'] == 1
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET active=0 WHERE name=%s', (c.names['Production'],))
    c.connection.commit()
    c.runtime.local.database = database
    with pytest.raises(icv.LegacyCounterError):
        icv.get_icv(c.source())
    assert not database.writes and not c.runtime.source_writes


def test_locked_seed_does_not_overwrite_a_newer_committed_position_hidden_by_a_snapshot(counter):
    c = counter
    peer = c.connections()
    database = CounterDatabase(peer, c.runtime)
    assert database.get_value('ZATCA ICV Counter', c.names['Production'], 'last_issued_icv') == 100
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=150 WHERE name=%s', (c.names['Production'],))
    c.connection.commit()
    c.runtime.local.database = database
    result = icv.seed_company_counter(c.company.name, 149)
    assert result['last_issued_icv'] == 150
    assert all(write[0] != 'ZATCA ICV Counter' for write in database.writes)
    assert database.commits == 0
    peer.commit()
    assert c.read()['last_issued_icv'] == 150


def test_seed_serializes_with_two_allocations_without_rewinding_or_duplicate_positions(counter):
    c = counter
    locked, release, allocated = Event(), Event(), Event()
    results, errors = {}, []
    def seed():
        connection = c.connections()
        database = CounterDatabase(connection, c.runtime)
        c.runtime.local.database = database
        def before_write(doctype, name, field, value):
            if doctype == 'ZATCA ICV Counter':
                locked.set()
                assert release.wait(5)
        database.before_write = before_write
        try:
            results['seed'] = icv.seed_company_counter(c.company.name, 101)
            assert database.commits == 0
            connection.commit()
        except BaseException as error:
            errors.append(error)
        finally:
            connection.close()
    def allocate():
        connection = c.connections()
        c.runtime.local.database = CounterDatabase(connection, c.runtime)
        try:
            results['allocated'] = [icv.get_icv(c.source()), icv.get_icv(c.source('POS Invoice'))]
            allocated.set()
        except BaseException as error:
            errors.append(error)
        finally:
            connection.close()
    first, second = Thread(target=seed), Thread(target=allocate)
    first.start()
    try:
        assert locked.wait(5)
        second.start()
        assert not allocated.wait(0.1)
    finally:
        release.set()
        first.join(5)
        if second.ident is not None:
            second.join(5)
    assert not first.is_alive() and not second.is_alive() and not errors
    assert results['seed']['last_issued_icv'] == 101 and results['allocated'] == ['102', '103']
    c.connection.rollback()
    assert c.read()['last_issued_icv'] == 103


def test_counter_above_float_precision_preserves_the_next_integer(counter):
    c = counter
    c.database.sql('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=%s WHERE name=%s',
        (9007199254740993, c.names['Compliance']))
    c.connection.commit()
    assert icv.get_icv(c.source(), 'Compliance') == '9007199254740994'
    assert c.read('Compliance')['last_issued_icv'] == 9007199254740994
