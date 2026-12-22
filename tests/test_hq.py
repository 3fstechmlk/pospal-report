"""HQ accounts: membership is single-valued by construction.

Run from the project root: python3 -m pytest tests
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Point merchants.json / hq.json at a temp dir — never touch the real data/."""
    monkeypatch.setattr(run, 'MERCHANTS_FILE', str(tmp_path / 'merchants.json'))
    monkeypatch.setattr(run, 'HQ_FILE', str(tmp_path / 'hq.json'))
    # add_merchant kicks off a sync; no network wanted here.
    monkeypatch.setattr(run, 'init_sync_state', lambda mid: None)
    monkeypatch.setattr(run, 'trigger_sync_for', lambda m: None)

    def _merchant(name, account):
        return run.add_merchant(name, account, 'app', 'key')
    return _merchant


def test_merchant_bound_to_one_hq_cannot_be_bound_to_another(store):
    a, b = run.add_hq('HQ A', 'hqa'), run.add_hq('HQ B', 'hqb')
    m    = store('Shop 1', 'shop1')

    assert run.bind_merchant_to_hq(m['id'], a['id']) == (True, None, a['id'])
    ok, err, cur = run.bind_merchant_to_hq(m['id'], b['id'])
    assert (ok, err, cur) == (False, 'already_bound', a['id'])
    assert [s['id'] for s in run.hq_stores(b['id'])] == []
    assert [s['id'] for s in run.hq_stores(a['id'])] == [m['id']]


def test_binding_the_same_hq_twice_is_idempotent(store):
    a = run.add_hq('HQ A', 'hqa')
    m = store('Shop 1', 'shop1')
    assert run.bind_merchant_to_hq(m['id'], a['id'])[0] is True
    assert run.bind_merchant_to_hq(m['id'], a['id'])[0] is True
    assert len(run.hq_stores(a['id'])) == 1


def test_unbinding_frees_the_merchant_for_another_hq(store):
    a, b = run.add_hq('HQ A', 'hqa'), run.add_hq('HQ B', 'hqb')
    m    = store('Shop 1', 'shop1')
    run.bind_merchant_to_hq(m['id'], a['id'])

    assert run.unbind_merchant(m['id'], a['id']) is True
    assert run.bind_merchant_to_hq(m['id'], b['id'])[0] is True
    assert [s['id'] for s in run.hq_stores(b['id'])] == [m['id']]


def test_unbind_refuses_when_the_merchant_sits_under_a_different_hq(store):
    a, b = run.add_hq('HQ A', 'hqa'), run.add_hq('HQ B', 'hqb')
    m    = store('Shop 1', 'shop1')
    run.bind_merchant_to_hq(m['id'], a['id'])

    assert run.unbind_merchant(m['id'], b['id']) is False
    assert [s['id'] for s in run.hq_stores(a['id'])] == [m['id']]


def test_deleting_an_hq_releases_its_stores_but_keeps_them(store):
    a = run.add_hq('HQ A', 'hqa')
    m1, m2 = store('Shop 1', 'shop1'), store('Shop 2', 'shop2')
    run.bind_merchant_to_hq(m1['id'], a['id'])
    run.bind_merchant_to_hq(m2['id'], a['id'])

    assert run.delete_hq(a['id']) is True
    assert run.get_hq(a['id']) is None
    assert len(run.get_all_merchants()) == 2
    assert all(not m.get('hq_id') for m in run.get_all_merchants())


def test_deleting_a_merchant_leaves_the_hq_with_the_rest(store):
    a = run.add_hq('HQ A', 'hqa')
    m1, m2 = store('Shop 1', 'shop1'), store('Shop 2', 'shop2')
    run.bind_merchant_to_hq(m1['id'], a['id'])
    run.bind_merchant_to_hq(m2['id'], a['id'])

    run.delete_merchant(m1['id'])
    assert [s['id'] for s in run.hq_stores(a['id'])] == [m2['id']]


def test_accounts_are_unique_across_merchants_and_hqs(store):
    store('Shop 1', 'Shop1')
    run.add_hq('HQ A', 'HQA')

    assert run.account_taken('shop1') == 'merchant'
    assert run.account_taken('hqa') == 'hq'
    assert run.account_taken('nobody') is None


def test_account_check_skips_the_record_being_edited(store):
    m = store('Shop 1', 'shop1')
    h = run.add_hq('HQ A', 'hqa')

    assert run.account_taken('shop1', exclude_mid=m['id']) is None
    assert run.account_taken('hqa', exclude_hq=h['id']) is None
    assert run.account_taken('hqa', exclude_mid=m['id']) == 'hq'


def test_hq_file_is_written_atomically(store, tmp_path):
    run.add_hq('HQ A', 'hqa')
    assert json.loads((tmp_path / 'hq.json').read_text(encoding='utf-8'))[0]['account'] == 'hqa'
    assert not (tmp_path / 'hq.json.tmp').exists()
