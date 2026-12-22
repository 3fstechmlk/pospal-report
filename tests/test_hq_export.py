"""HQ exports: stacked AutoCount rows, and store-keyed ticket ids.

Run from the project root: python3 -m pytest tests
"""
import io
import os
import sys

import openpyxl
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run


def ticket(sn, dt, items, pay=None):
    return {
        'invalid': 0, 'ticketType': 'NORMAL', 'sn': sn, 'datetime': dt,
        'uid': 1001, 'totalAmount': sum(i['totalAmount'] for i in items),
        'taxFee': 0, 'serviceFee': 0, 'rounding': 0,
        'items': [dict(i, quantity=i.get('quantity', 1)) for i in items],
        'payments': [{'code': c, 'amount': a} for c, a in (pay or {}).items()],
    }


@pytest.fixture
def two_stores(monkeypatch):
    """Both stores sold on the same day, and share receipt no. R1 and uid 1001."""
    a = {'id': 'a', 'name': 'Shop A', 'account': 'a', 'appId': 'x', 'appKey': 'y',
         'dayStartHour': 6, 'debtorCode': '300-A'}
    b = {'id': 'b', 'name': 'Shop B', 'account': 'b', 'appId': 'x', 'appKey': 'y',
         'dayStartHour': 6, 'debtorCode': '300-B'}
    data = {
        ('a', '2026-03-01'): [ticket('R1', '2026-03-01 10:00:00',
                                     [{'name': 'Coffee', 'totalAmount': 10.0}],
                                     {'payCode_1': 10})],
        ('b', '2026-03-01'): [ticket('R1', '2026-03-01 11:00:00',
                                     [{'name': 'Tea',  'totalAmount': 20.0},
                                      {'name': 'Cake', 'totalAmount': 5.0}],
                                     {'payCode_1': 25})],
    }
    monkeypatch.setattr(run, 'collect_day_tickets',
                        lambda m, d, cache_only=False: list(data.get((m['id'], d), [])))
    monkeypatch.setattr(run, 'fetch_pay_methods', lambda m, force=False: {'payCode_1': 'Cash'})
    return a, b


def rows_of(xlsx, sheet=0):
    ws = openpyxl.load_workbook(io.BytesIO(xlsx)).worksheets[sheet]
    return [r for r in ws.iter_rows(values_only=True)]


# ── AutoCount / SQL exports ────────────────────────────────────────────────────

def test_ar_invoice_stacks_every_store_under_one_header(two_stores):
    a, b = two_stores
    merged = run.build_export_hq(run.build_ar_invoice_autocount, [a, b],
                                 '2026-03-01', '2026-03-01')
    rows = rows_of(merged)
    assert rows[0][0] == 'DocNo'                      # header kept once
    assert sum(1 for r in rows if r[0] == 'DocNo') == 1
    # 1 line item from A + 2 from B
    body = rows[1:]
    assert len(body) == 3
    assert [r[14] for r in body] == ['Coffee', 'Tea', 'Cake']   # DetailDescription
    # each store kept its own debtor code — no override was passed
    assert sorted({r[2] for r in body}) == ['300-A', '300-B']


def test_an_override_applies_to_every_store(two_stores):
    a, b = two_stores
    merged = run.build_export_hq(run.build_ar_invoice_autocount, [a, b],
                                 '2026-03-01', '2026-03-01', debtor_code='300-HQ')
    assert {r[2] for r in rows_of(merged)[1:]} == {'300-HQ'}


def test_amounts_survive_the_merge(two_stores):
    a, b = two_stores
    merged = run.build_export_hq(run.build_ar_invoice_autocount, [a, b],
                                 '2026-03-01', '2026-03-01')
    assert sum(r[20] for r in rows_of(merged)[1:]) == pytest.approx(35.0)


def test_one_store_is_passed_through_byte_for_byte(two_stores):
    a, _b = two_stores
    merged = run.build_export_hq(run.build_ar_invoice_autocount, [a],
                                 '2026-03-01', '2026-03-01')
    assert merged == run.build_ar_invoice_autocount(a, '2026-03-01', '2026-03-01')


def test_a_failing_store_is_skipped_not_fatal(two_stores, monkeypatch, capsys):
    a, b = two_stores
    real = run.build_ar_invoice_autocount

    def flaky(m, s, e, **kw):
        if m['id'] == 'b':
            raise RuntimeError('cache miss')
        return real(m, s, e, **kw)

    merged = run.build_export_hq(flaky, [a, b], '2026-03-01', '2026-03-01')
    assert len(rows_of(merged)) == 2                  # header + A's single item
    assert 'Shop B' in capsys.readouterr().out


def test_no_store_with_rows_raises_rather_than_sending_an_empty_book(two_stores):
    a, b = two_stores

    def broken(m, s, e, **kw):
        raise RuntimeError('nope')

    with pytest.raises(RuntimeError, match='No store produced'):
        run.build_export_hq(broken, [a, b], '2026-03-01', '2026-03-01')


def test_journal_entry_merges_too(two_stores):
    a, b = two_stores
    merged = run.build_export_hq(run.build_journal_entry_autocount, [a, b],
                                 '2026-03-01', '2026-03-01')
    rows = rows_of(merged)[1:]
    assert rows, 'journal produced no rows'
    # Debits and credits still balance once both stores are in the same book.
    assert sum(r[9] or 0 for r in rows) == pytest.approx(sum(r[10] or 0 for r in rows))
    assert sum(r[9] or 0 for r in rows) == pytest.approx(35.0)


# ── Transactions export ────────────────────────────────────────────────────────

def test_ticket_ids_carry_the_store_so_same_numbered_receipts_stay_apart(two_stores):
    a, b = two_stores
    tickets, pay_methods = run.collect_orders_hq([a, b], '2026-03-01', '2026-03-01')

    assert sorted(t['uidStr'] for t in tickets) == ['a:1001', 'b:1001']
    assert pay_methods == {'Cash': 'Cash'}            # identity map, keyed by name
    assert sorted(t['storeName'] for t in tickets) == ['Shop A', 'Shop B']
    # newest first, as the page expects
    assert [t['storeName'] for t in tickets] == ['Shop B', 'Shop A']


def test_exporting_one_store_id_does_not_drag_in_the_other(two_stores):
    a, b = two_stores
    tickets, pay_methods = run.collect_orders_hq([a, b], '2026-03-01', '2026-03-01')
    picked = [t for t in tickets if t['uidStr'] in {'a:1001'}]

    assert len(picked) == 1 and picked[0]['storeName'] == 'Shop A'
    xlsx = run.build_orders_xlsx(None, picked, pay_methods, store_col=True)
    header = rows_of(xlsx)[0]
    assert header[-1] == 'Store'
    assert rows_of(xlsx)[1][-1] == 'Shop A'


def test_store_column_is_appended_and_leaves_the_money_columns_in_place(two_stores):
    a, b = two_stores
    tickets, pay_methods = run.collect_orders_hq([a, b], '2026-03-01', '2026-03-01')
    plain  = rows_of(run.build_orders_xlsx(None, tickets, pay_methods))[0]
    withst = rows_of(run.build_orders_xlsx(None, tickets, pay_methods, store_col=True))[0]
    assert list(withst) == list(plain) + ['Store']


def test_payments_are_relabelled_per_store_before_merging(monkeypatch, two_stores):
    a, b = two_stores
    # Same code, different method in each store — the classic HQ trap.
    monkeypatch.setattr(run, 'fetch_pay_methods',
                        lambda m, force=False: {'payCode_1': 'GrabFood' if m['id'] == 'a' else 'Boost'})
    tickets, pay_methods = run.collect_orders_hq([a, b], '2026-03-01', '2026-03-01')
    by_store = {t['storeName']: [p['code'] for p in t['payments']] for t in tickets}

    assert by_store == {'Shop A': ['GrabFood'], 'Shop B': ['Boost']}
    assert set(pay_methods) == {'GrabFood', 'Boost'}
