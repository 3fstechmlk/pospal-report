"""Run from the project root: python3 -m pytest tests"""
import io
import os
import sys

import openpyxl
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import item_groups as ig


def test_long_categories_get_readable_codes():
    codes = ig.assign_codes(['Hong Yuan', 'Bulk - Nuts & Grains', 'Fresh - Meat & Seafood', 'Fresh - Vegetables'])
    assert list(codes.values()) == ['HONGYUAN', 'BULKNUTS', 'FRESHMEA', 'FRESHVEG']


def test_short_categories_are_kept_even_when_a_long_one_comes_first():
    assert ig.assign_codes(['Fresh - Meat', 'FRESHMEA', '饮料']) == {
        'Fresh - Meat': 'FRESHME2', 'FRESHMEA': 'FRESHMEA', '饮料': '饮料'}


def test_many_similar_categories_never_share_a_code():
    codes = ig.assign_codes([f'Fresh - Meat {i}' for i in range(150)] + ['!!!!!!!!!', '?????????'])
    assert len({c.upper() for c in codes.values()}) == 152
    assert all(0 < ig.text_len(c) <= 8 for c in codes.values())


def test_saved_codes_win_and_are_not_given_to_new_categories():
    assert ig.assign_codes(['Fresh - Meat', 'Fresh - Meatballs'], {'Fresh - Meat': 'MEAT', 'Old': 'FRESHMEA'}) == {
        'Fresh - Meat': 'MEAT', 'Fresh - Meatballs': 'FRESHME2'}


@pytest.mark.parametrize('codes', [
    None, {}, {'A': ''}, {'A': '123456789'}, {'A': 'x', 'B': 'X'}, {'A': '=1+1'}, {'A': 'a\tb'}, {'A': 5}])
def test_bad_codes_are_refused(codes):
    with pytest.raises(ig.GroupCodeError):
        ig.validate_codes(codes)


def test_saving_keeps_categories_missing_from_this_export(tmp_path):
    ig.save_codes(str(tmp_path), 'm1', {'Fresh - Meat': 'MEAT', 'Old': 'OLD'})
    ig.save_codes(str(tmp_path), 'm1', {'Fresh - Meat': 'FMEAT', 'New': 'old'})
    assert ig.load_codes(str(tmp_path), 'm1') == {'Fresh - Meat': 'FMEAT', 'New': 'old'}
    ig.save_codes(str(tmp_path), 'm1', {'New': 'NEW'})
    assert ig.load_codes(str(tmp_path), 'm1') == {'Fresh - Meat': 'FMEAT', 'New': 'NEW'}
    assert ig.load_codes(str(tmp_path), 'm2') == {}


def test_unreadable_saved_codes_are_not_ignored(tmp_path):
    (tmp_path / 'item_groups_m1.json').write_text('{"a"')
    with pytest.raises(ValueError):
        ig.load_codes(str(tmp_path), 'm1')


def test_export_writes_the_codes():
    import run
    wb = openpyxl.Workbook()
    wb.active.append(['名称（必填）', '条码（必填）', '分类', '主单位', '进货价', '销售价', '商品状态'])
    for row in (['Beef', '001', 'Fresh - Meat & Seafood'], ['Kale', '002', 'Fresh - Vegetables'],
                ['Tea', '003', 'DRINKS'], ['Misc', '004', None]):
        wb.active.append(row + ['PCS', '1', '2', '启用'])
    buf = io.BytesIO()
    wb.save(buf)
    res = run.build_item_master_autocount(buf.getvalue(), {'Fresh - Vegetables': 'VEG'})
    out = openpyxl.load_workbook(io.BytesIO(res['data'])).active
    assert [out.cell(r, 4).value for r in range(3, 7)] == ['FRESHMEA', 'VEG', 'DRINKS', None]
    assert res['groups'][0] == {'name': 'Fresh - Meat & Seafood', 'code': 'FRESHMEA', 'count': 1}
