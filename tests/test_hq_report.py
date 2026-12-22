"""HQ aggregation: the Total must equal the sum of the stores' own reports.

Run from the project root: python3 -m pytest tests
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run


def ticket(total, *, tax=0.0, charge=0.0, rounding=0.0, discount=0.0, ret=False, pay=None):
    """One Pospal ticket, shaped the way aggregate() reads it."""
    return {
        'invalid'    : 0,
        'ticketType' : 'SELL_RETURN' if ret else 'NORMAL',
        'totalAmount': total,
        'rounding'   : rounding,
        'taxFee'     : tax,
        'serviceFee' : charge,
        'items'      : [{'discountDetails': [{'discountTotalAmount': discount}]}] if discount else [],
        'payments'   : [{'code': c, 'amount': a} for c, a in (pay or {}).items()],
    }


@pytest.fixture
def two_stores(monkeypatch):
    """Two merchants with fixed, hand-checkable ticket data on 2026-03-01/02."""
    a = {'id': 'a', 'name': 'Shop A', 'account': 'a', 'appId': 'x', 'appKey': 'y', 'dayStartHour': 6}
    b = {'id': 'b', 'name': 'Shop B', 'account': 'b', 'appId': 'x', 'appKey': 'y', 'dayStartHour': 0}
    data = {
        ('a', '2026-03-01'): [ticket(100, tax=6, charge=4, rounding=0.02, discount=10,
                                     pay={'payCode_1': 60, 'payCode_5': 40}),
                              ticket(50, pay={'payCode_1': 50})],
        ('a', '2026-03-02'): [ticket(20, ret=True, pay={'payCode_1': 20})],
        ('b', '2026-03-01'): [ticket(200, tax=12, charge=8, pay={'payCode_5': 200})],
        ('b', '2026-03-02'): [],
    }
    monkeypatch.setattr(run, 'collect_day_tickets',
                        lambda m, d, cache_only=False: list(data.get((m['id'], d), [])))
    # Store A's payCode_5 is GrabFood, store B's is Boost — same code, different method.
    monkeypatch.setattr(run, 'fetch_pay_methods',
                        lambda m, force=False: {'payCode_1': 'Cash',
                                                'payCode_5': 'GrabFood' if m['id'] == 'a' else 'Boost'})
    return a, b


def test_sales_total_equals_the_sum_of_each_store(two_stores):
    a, b = two_stores
    rows_a, tot_a = run.run_report(a, '2026-03-01', '2026-03-02')
    rows_b, tot_b = run.run_report(b, '2026-03-01', '2026-03-02')
    rows, total   = run.run_report_hq([a, b], '2026-03-01', '2026-03-02')

    assert [r['date'] for r in rows] == ['2026-03-01', '2026-03-02']
    for key in ('txCount',) + run._REPORT_FIELDS:
        assert total[key] == pytest.approx(tot_a[key] + tot_b[key]), key
    # and day by day, not just at the bottom
    for i, row in enumerate(rows):
        for key in ('txCount',) + run._REPORT_FIELDS:
            assert row[key] == pytest.approx(rows_a[i][key] + rows_b[i][key]), (row['date'], key)


def test_sales_rows_cover_every_date_even_with_no_sales(two_stores):
    a, b = two_stores
    rows, total = run.run_report_hq([a, b], '2026-03-01', '2026-03-03')
    assert [r['date'] for r in rows] == ['2026-03-01', '2026-03-02', '2026-03-03']
    assert rows[2]['txCount'] == 0 and rows[2]['totalSales'] == 0
    assert total['txCount'] == 4          # A: 2 sales + 1 refund, B: 1 sale (refunds count as a tx)


def test_a_store_that_fails_does_not_sink_the_whole_report(two_stores, monkeypatch, capsys):
    a, b = two_stores
    real = run.run_report

    def flaky(m, s, e):
        if m['id'] == 'b':
            raise RuntimeError('pospal down')
        return real(m, s, e)

    monkeypatch.setattr(run, 'run_report', flaky)
    rows, total = run.run_report_hq([a, b], '2026-03-01', '2026-03-02')
    _rows_a, tot_a = real(a, '2026-03-01', '2026-03-02')
    assert total['totalSales'] == pytest.approx(tot_a['totalSales'])
    assert 'Shop B' in capsys.readouterr().out


def test_an_hq_with_no_stores_still_returns_the_date_skeleton():
    rows, total = run.run_report_hq([], '2026-03-01', '2026-03-02')
    assert [r['date'] for r in rows] == ['2026-03-01', '2026-03-02']
    assert total['txCount'] == 0 and total['netTotal'] == 0


# ── Payments ───────────────────────────────────────────────────────────────────

def test_payment_columns_merge_by_name_not_by_code(two_stores):
    a, b = two_stores
    rep = run.run_payment_report_hq([a, b], '2026-03-01', '2026-03-02')
    names = [c['name'] for c in rep['columns']]

    # payCode_5 is GrabFood at A and Boost at B — adding by code would have merged them.
    assert names == ['Cash', 'Boost', 'GrabFood']
    assert rep['total']['byCode'] == {'Cash': 90.0, 'GrabFood': 40.0, 'Boost': 200.0}
    #                                  60+50-20       A only          B only


def test_payment_total_equals_the_sum_of_each_store(two_stores):
    a, b = two_stores
    rep_a = run.run_payment_report(a, '2026-03-01', '2026-03-02')
    rep_b = run.run_payment_report(b, '2026-03-01', '2026-03-02')
    rep   = run.run_payment_report_hq([a, b], '2026-03-01', '2026-03-02')

    assert rep['total']['total'] == pytest.approx(rep_a['total']['total'] + rep_b['total']['total'])
    assert rep['total']['txCount'] == rep_a['total']['txCount'] + rep_b['total']['txCount']


def test_payment_columns_keep_cash_first_whatever_it_is_called(monkeypatch, two_stores):
    a, b = two_stores
    monkeypatch.setattr(run, 'fetch_pay_methods',
                        lambda m, force=False: {'payCode_1': 'Tunai', 'payCode_5': 'Aeon'})
    rep = run.run_payment_report_hq([a, b], '2026-03-01', '2026-03-02')
    assert [c['name'] for c in rep['columns']] == ['Tunai', 'Aeon']


def test_payment_row_total_matches_its_own_columns(two_stores):
    rep = run.run_payment_report_hq(list(two_stores), '2026-03-01', '2026-03-02')
    for row in rep['rows']:
        assert row['total'] == pytest.approx(sum(row['byCode'].values())), row['date']
