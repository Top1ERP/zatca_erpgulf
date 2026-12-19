"""Acquire a clean current-site worker transaction without taking parent writes.

Only internal owned coordinators may enter this boundary. It creates neither
site/key/namespace nor another connection. Framework15 callbacks and connection
shape are checked explicitly; installed15/16 acceptance remains a release gate.
Unknown commit acknowledgments are surfaced, never retried or interpreted as a
rollback. No connection is closed or foreign transaction repaired here.
"""

from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from .dispatch_storage_context import (
    CONTROL, CONTROL_FIELDS, StorageContextError, derive_storage_cipher, verify_storage_probe,
)
from .preparation_database import preparation_database, ReadOnlyPreparationDatabase


OWNED_WORKER = ContextVar('zatca_owned_worker_transaction',default=None)
CALLBACKS = ('before_commit','after_commit','before_rollback','after_rollback')


def current_database(runtime):
    """Resolve Frappe's LocalProxy before comparing physical DB ownership.

    The exported frappe.db may be a LocalProxy; frappe.local.db is the actual
    current object. Never treat the proxy's stable identity as a connection pin.
    """
    from werkzeug.local import LocalProxy
    database=runtime.db
    if isinstance(database,LocalProxy):
        database=database._get_current_object()
    if database is not runtime.local.db:
        raise WorkerTransactionError('worker_transaction_database_binding')
    return database


class WorkerTransactionError(RuntimeError):
    def __init__(self,code,*,commit_uncertain=False):
        self.code=code;self.commit_uncertain=commit_uncertain
        super().__init__(code)


def _configuration(runtime,name):
    conf=runtime.conf
    getter=getattr(conf,'get',None)
    return getter(name) if callable(getter) else getattr(conf,name,None)


def _callbacks_empty(database):
    for name in CALLBACKS:
        callbacks=getattr(getattr(database,name,None),'_functions',None)
        if not isinstance(callbacks,(deque,list,tuple)) or callbacks:
            return False
    return True


class WorkerTransaction:
    """One owned transaction; scope transitions, not a reusable connection pool."""
    def __init__(self,runtime):
        self.runtime=runtime;self.database=runtime.local.db;self.site=runtime.local.site
        self.actor=runtime.session.user;self.db_name=_configuration(runtime,'db_name')
        self._encryption_text=_configuration(runtime,'encryption_key')
        self._connection=None;self._socket=None;self._expected_db=self.database
        self.state='NEW';self.storage_namespace=None;self.cipher=None
        if (type(self.site) is not str or not self.site or type(self.actor) is not str or not self.actor
                or type(self.db_name) is not str or not self.db_name
                or getattr(self.database,'db_type',None)!='mariadb'):
            raise WorkerTransactionError('worker_transaction_context')

    def __repr__(self):return '<WorkerTransaction protected>'
    def __reduce_ex__(self,protocol):raise TypeError('worker_transaction_not_serializable')

    def owner_current(self):
        """No SQL/repair while checking an existing site/actor/physical handle."""
        return self.state=='ACTIVE' and self._binding_current()

    def _binding_current(self):
        """Also usable after COMMIT acknowledgment, without issuing another SQL."""
        try:
            return (self.runtime.local.site==self.site
                and self.runtime.local.db is self._expected_db and self.runtime.session.user==self.actor
                and _configuration(self.runtime,'db_name')==self.db_name
                and _configuration(self.runtime,'encryption_key')==self._encryption_text
                and self.database.cur_db_name==self.db_name and self.database._conn is self._connection
                and self._connection._sock is self._socket and bool(self._connection.open)
                and self._connection.get_autocommit() is False)
        except Exception:
            return False

    def require_owner(self):
        if not self.owner_current():raise WorkerTransactionError('worker_transaction_owner_changed')

    def start(self):
        self._start_transaction()
        self._load_storage_context()

    def _start_transaction(self):
        """Same clean pinned transaction for workers and the explicit setup service."""
        if self.state!='NEW' or OWNED_WORKER.get() is not self:
            raise WorkerTransactionError('worker_transaction_lifetime')
        from .deferred_submission import HOOK
        from .native_draft_transaction import CURRENT as DRAFT_TRANSACTION
        if HOOK.get() is not None:
            raise WorkerTransactionError('worker_transaction_submit_context')
        if DRAFT_TRANSACTION.get() is not None:
            raise WorkerTransactionError('worker_transaction_draft_context')
        db=self.database
        if (type(getattr(db,'transaction_writes',None)) is not int or db.transaction_writes!=0
                or getattr(db,'auto_commit_on_many_writes',0) not in (0,False)
                or not _callbacks_empty(db)):
            raise WorkerTransactionError('worker_transaction_parent_state')
        # Read only from the current framework DB. A lazy connection is to this
        # already-selected site's configuration; no host/socket override exists.
        failed=False
        try:rows=db.sql('SELECT DATABASE() AS db_name',as_dict=True)
        except Exception:failed=True
        if failed or len(rows)!=1 or rows[0].get('db_name')!=self.db_name or db.cur_db_name!=self.db_name:
            raise WorkerTransactionError('worker_transaction_database')
        connection=db._conn;socket=getattr(connection,'_sock',None)
        if socket is None or connection.get_autocommit() is not False or not connection.open:
            raise WorkerTransactionError('worker_transaction_connection')
        self._connection=connection;self._socket=socket
        # Lazy connection hooks may have changed the parent transaction during
        # SELECT DATABASE(). Never discard writes/callbacks created by them.
        if (type(getattr(db,'transaction_writes',None)) is not int or db.transaction_writes!=0
                or getattr(db,'auto_commit_on_many_writes',0) not in (0,False)
                or not _callbacks_empty(db) or self.runtime.local.db is not db
                or self.runtime.local.site!=self.site or self.runtime.session.user!=self.actor
                or _configuration(self.runtime,'db_name')!=self.db_name
                or _configuration(self.runtime,'encryption_key')!=self._encryption_text):
            raise WorkerTransactionError('worker_transaction_parent_changed')
        # Frappe rollback also explicitly starts the next transaction. Parent
        # writes/callbacks were rejected above; only its read snapshot is discarded.
        try:db.rollback()
        except Exception:failed=True
        if failed:raise WorkerTransactionError('worker_transaction_begin_failed')
        self.state='ACTIVE';self.require_owner()

    def _load_storage_context(self):
        self.require_owner();failed=False
        try:
            rows=self.database.sql('SELECT field,SUBSTRING(value,1,513) AS value FROM `tabSingles` '
                'WHERE doctype=%s AND field IN (%s,%s,%s) LOCK IN SHARE MODE NOWAIT',
                (CONTROL,*CONTROL_FIELDS),as_dict=True)
        except Exception:failed=True
        if failed:raise WorkerTransactionError('worker_storage_not_ready')
        values={row['field']:row['value'] for row in rows}
        if len(rows)!=3 or set(values)!=set(CONTROL_FIELDS) or values['storage_version']!='1':
            raise WorkerTransactionError('worker_storage_not_ready')
        namespace=values['storage_namespace']
        code=None
        try:
            cipher=derive_storage_cipher(self._encryption_text,site=self.site,namespace=namespace)
            verify_storage_probe(cipher,namespace,values['storage_key_check'])
        except StorageContextError as error:
            code=error.code
        if code is not None:
            raise WorkerTransactionError(code)
        self.storage_namespace=namespace
        self.cipher=cipher
        self.require_owner()

    @contextmanager
    def preparing(self,business_tables):
        self.require_owner()
        if self._expected_db is not self.database:
            raise WorkerTransactionError('worker_preparation_nested')
        with preparation_database(self.runtime,owner_check=self.owner_current,business_tables=business_tables) as view:
            self._expected_db=view
            try:yield view
            finally:self._expected_db=self.database
        self.require_owner()

    @contextmanager
    def reading_business(self, business_tables):
        """Reuse a subset of an owned read view; never nest a transaction.

        Custody reads during generation need the same current source/child
        locks. They cannot add tables, acquire another owner or end preparation.
        The ordinary preparing boundary remains non-reentrant.
        """
        self.require_owner()
        if self._expected_db is self.database:
            with self.preparing(business_tables) as view:
                yield view
        else:
            view = self._expected_db
            if type(view) is not ReadOnlyPreparationDatabase:
                raise WorkerTransactionError('worker_read_context')
            view.require_business_tables(business_tables)
            yield view
            self.require_owner()

    def utc_now(self):
        """Use this transaction's server clock for lease/audit observations."""
        from datetime import datetime
        self.require_owner()
        rows=self.database.sql('SELECT UTC_TIMESTAMP(6) AS utc_now',as_dict=True)
        self.require_owner()
        if (len(rows)!=1 or type(rows[0].get('utc_now')) is not datetime
                or rows[0]['utc_now'].tzinfo is not None):
            raise WorkerTransactionError('worker_transaction_clock')
        return rows[0]['utc_now']

    def commit(self):
        self.require_owner()
        if self._expected_db is not self.database or not _callbacks_empty(self.database):
            raise WorkerTransactionError('worker_transaction_callbacks_changed')
        self.state='COMMITTING';failed=False
        try:self.database.commit()
        except Exception:failed=True
        if failed or not self._binding_current() or not _callbacks_empty(self.database):
            self.state='COMMIT_UNKNOWN'
            raise WorkerTransactionError('worker_transaction_commit_unknown',commit_uncertain=True)
        self.state='COMMITTED'

    def close(self):
        if self.state=='ACTIVE':
            self.require_owner()
            if not _callbacks_empty(self.database):
                self.state='UNUSABLE'
                raise WorkerTransactionError('worker_transaction_callbacks_changed')
            failed=False
            try:self.database.rollback()
            except Exception:failed=True
            self.state='CLOSED'
            if failed:raise WorkerTransactionError('worker_transaction_rollback_unknown')
        elif self.state=='NEW':self.state='CLOSED'
        # COMMITTED/COMMIT_UNKNOWN are terminal. Never infer rollback or erase
        # an original that may already have been committed to InnoDB.


@contextmanager
def owned_worker_transaction(runtime):
    with _owned_transaction(runtime,load_storage=True) as owner:
        yield owner


@contextmanager
def _owned_transaction(runtime, *, load_storage):
    """Internal setup entry is not an invoice worker/storage-read bypass API."""
    if OWNED_WORKER.get() is not None:
        raise WorkerTransactionError('worker_transaction_nested')
    owner=WorkerTransaction(runtime);token=OWNED_WORKER.set(owner)
    try:
        if load_storage:
            owner.start()
        else:
            owner._start_transaction()
        yield owner
    finally:
        try:owner.close()
        finally:OWNED_WORKER.reset(token)
