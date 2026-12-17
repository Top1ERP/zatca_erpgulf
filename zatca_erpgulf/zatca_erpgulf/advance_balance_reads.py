"""Current advance-credit balances inside the caller's existing transaction."""


def locked_submitted_advance_credit_notes(runtime, reference, exclude_name=None):
    """Read after locking the original advance, without ending the transaction.

    Final allocations and advance credit notes share this read so an earlier
    REPEATABLE READ snapshot cannot hide a recently committed credit note.
    Ordering is by stable record identity, independent of display chronology.
    The native caller still owns permissions, the advance lock and rollback.
    """
    return runtime.db.sql(
        """
        select name, grand_total, rounded_total, posting_date, posting_time, modified
          from `tabSales Invoice`
         where docstatus = 1 and is_return = 1 and return_against = %s
           and name != %s
         order by name
         for update
        """,
        [reference, exclude_name or ""],
        as_dict=True,
    )
