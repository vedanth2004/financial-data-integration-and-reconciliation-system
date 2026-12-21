from copy import deepcopy
from decimal import Decimal
import pytest
from pipeline.transform import transform


@pytest.fixture
def invoice():
    return dict(invoice_id=' inv-1 ', vendor_id=' ven-1 ', vendor_name=' Vendor ',
                invoice_date='21/12/2025', purchase_amount='100.10',
                tax_amount='18.02', total_amount='118.12', currency='inr')


def test_normalization(invoice):
    row = transform([invoice], 'internal', 'csv')[0]
    assert row['invoice_id'] == 'INV-1'
    assert row['invoice_date'].isoformat() == '2025-12-21'
    assert row['purchase_amount'] == Decimal('100.10')
    assert row['errors'] == []


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-1', 'abc', '0.001', '1000000000000', '1e100000'])
def test_invalid_money(invoice, value):
    invoice['purchase_amount'] = value
    assert any('invalid monetary' in e for e in transform([invoice], 'external', 'api')[0]['errors'])


@pytest.mark.parametrize('field', ['vendor_id', 'invoice_id', 'vendor_name', 'currency', 'invoice_date'])
def test_missing_mandatory(invoice, field):
    invoice.pop(field)
    assert f'{field}: required' in transform([invoice], 'internal', 'csv')[0]['errors']


def test_invalid_total(invoice):
    invoice['total_amount'] = '118.13'
    assert any('does not equal' in e for e in transform([invoice], 'internal', 'csv')[0]['errors'])


def test_conflicting_duplicates_preserved(invoice):
    other = deepcopy(invoice)
    other.update(purchase_amount='101.10', total_amount='119.12')
    rows = transform([invoice, other], 'internal', 'combined')
    assert len(rows) == 2
    assert all(row['duplicate_count'] == 2 for row in rows)
    assert rows[0]['raw'] != rows[1]['raw']


def test_composite_key(invoice):
    other = dict(invoice, vendor_id='VEN-2')
    assert all(r['duplicate_count'] == 1 for r in transform([invoice,other], 'internal', 'csv'))


def test_bad_date(invoice):
    invoice['invoice_date'] = '2025-02-30'
    assert any('invalid date' in e for e in transform([invoice], 'internal', 'csv')[0]['errors'])


def test_mixed_file_headers(invoice):
    from scripts.generate_data import FIELDS, ALIASES
    aliased = dict(zip(ALIASES, (invoice[k] for k in FIELDS)))
    rows = transform([invoice, aliased], 'internal', 'combined')
    assert len(rows) == 2 and rows[0]['duplicate_count'] == 2
    assert all(not r['errors'] for r in rows)
