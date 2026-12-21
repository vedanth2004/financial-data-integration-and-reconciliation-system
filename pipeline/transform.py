"""Normalize with Pandas; validate money using Decimal and preserve every row."""
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
import pandas as pd
from scripts.generate_data import FIELDS, ALIASES

log = logging.getLogger(__name__)
MAPPING = dict(zip(ALIASES, FIELDS))
MONEY = ['purchase_amount', 'tax_amount', 'total_amount']


def transform(records, source, channel):
    mapped = []
    for record in records:
        normalized = {}
        for column, value in record.items():
            key = MAPPING.get(column.strip(), column.strip().lower().replace(' ', '_'))
            if key in normalized:
                raise ValueError('Ambiguous columns after schema mapping')
            normalized[key] = value
        mapped.append(normalized)
    frame = pd.DataFrame(mapped)
    if frame.empty:
        return []
    frame = frame.reindex(columns=FIELDS).fillna('')
    output = []
    for number, values in enumerate(frame.to_dict('records'), 1):
        row = {key: str(value).strip() for key, value in values.items()}
        errors = []
        for field in FIELDS:
            if not row[field]:
                errors.append(f'{field}: required')
        for key in ('invoice_id', 'vendor_id', 'currency'):
            row[key] = row[key].upper()
        for key in ('invoice_id', 'vendor_id'):
            if row[key] and not re.fullmatch(r'[A-Z0-9][A-Z0-9._/-]{0,63}', row[key]):
                errors.append(f'{key}: invalid identifier')
                row[key] = ''  # unkeyed rejection; raw payload remains intact
        if len(row['vendor_name']) > 200:
            errors.append('vendor_name: maximum length 200')
        if not re.fullmatch('[A-Z]{3}', row['currency']):
            errors.append('currency: expected three letters')
        parsed_date = None
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d'):
            try:
                parsed_date = datetime.strptime(row['invoice_date'], fmt).date()
                break
            except ValueError:
                pass
        if parsed_date is None or parsed_date.year < 1000:
            errors.append('invoice_date: unsupported or invalid date')
            parsed_date = None
        row['invoice_date'] = parsed_date
        for field in MONEY:
            try:
                value = Decimal(row[field])
                if (not value.is_finite() or value < 0 or value > Decimal('999999999999.99')
                        or value != value.quantize(Decimal('0.01'))):
                    raise InvalidOperation
                row[field] = value.quantize(Decimal('0.01'))
            except (InvalidOperation, ValueError):
                errors.append(f'{field}: invalid monetary value')
                row[field] = None
        if all(row[k] is not None for k in MONEY):
            if row['purchase_amount'] + row['tax_amount'] != row['total_amount']:
                errors.append('total_amount: purchase plus tax does not equal total')
        output.append(dict(row, source=source, channel=channel, row_number=number,
                           raw=records[number - 1], errors=errors, duplicate_count=1))
    # Count all keyed rows, including invalid duplicates. Quarantine the whole key.
    keys = pd.DataFrame(output)
    counts = keys.groupby(['vendor_id', 'invoice_id'])['source'].transform('size')
    for row, count in zip(output, counts):
        row['duplicate_count'] = int(count) if row['vendor_id'] and row['invoice_id'] else 1
    log.info('%s/%s: %d rows, %d invalid', source, channel, len(output),
             sum(bool(r['errors']) for r in output))
    return output
