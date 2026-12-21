"""Generate reproducible synthetic snapshots; never uses real financial data."""
import argparse
import csv
import json
import random
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree
from config import DATA_DIR

FIELDS = ['invoice_id', 'vendor_id', 'vendor_name', 'invoice_date',
          'purchase_amount', 'tax_amount', 'total_amount', 'currency']
ALIASES = ['Invoice Number', 'Vendor Code', 'Supplier Name', 'Invoice Date',
           'Purchase Amount', 'Tax Amount', 'Invoice Total', 'Currency']


def generate(output: Path = DATA_DIR, count: int = 5000, seed: int = 42):
    if count < 5000:
        raise ValueError('Generate at least 5,000 invoices')
    rng = random.Random(seed)
    internal, external = [], []
    for n in range(count):
        purchase = Decimal(rng.randint(10000, 5000000)) / 100
        tax = (purchase * Decimal('0.18')).quantize(Decimal('0.01'))
        day = date(2025, 1, 1) + timedelta(days=n % 365)
        row = dict(zip(FIELDS, [f'INV-{n // 50:05}', f'VEN-{n % 50:03}',
                   f'Synthetic Vendor {n % 50:03}', day.isoformat(),
                   str(purchase), str(tax), str(purchase + tax), 'INR']))
        ext = deepcopy(row)
        # Disjoint issue groups, repeated every 100 keys. Some discrepancies
        # intentionally violate arithmetic and must be quarantined, not matched.
        group = n % 100
        if group == 1:
            ext['purchase_amount'] = str(purchase + 10)
            ext['tax_amount'] = str(tax - 10)
        elif group == 2:
            ext['tax_amount'] = str(tax + 5)
            ext['total_amount'] = str(purchase + tax + 5)
        elif group == 3:
            ext['total_amount'] = str(purchase + tax + 7)
        elif group == 4:
            ext['purchase_amount'] = 'not-a-number'
        elif group == 5:
            ext['vendor_name'] = ''
        if n % 3 == 0:
            row['invoice_date'] = day.strftime('%d/%m/%Y')
        elif n % 3 == 1:
            row['invoice_date'] = day.strftime('%Y/%m/%d')
        row['invoice_id'] = ' ' + row['invoice_id'].lower() + ' '
        if group != 6:
            internal.append(row)
        if group != 7:
            external.append(ext)
        if group == 8:
            internal.append(deepcopy(row))
        if group == 9:
            conflict = deepcopy(ext)
            conflict['purchase_amount'] = str(purchase + 1)
            conflict['total_amount'] = str(purchase + tax + 1)
            external.append(conflict)
    output.mkdir(parents=True, exist_ok=True)
    # CSV + XML are nonoverlapping partitions of the internal snapshot.
    split = len(internal) // 2
    with (output / 'internal.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=ALIASES)
        writer.writeheader()
        writer.writerows(dict(zip(ALIASES, r.values())) for r in internal[:split])
    root = Element('invoices')
    for row in internal[split:]:
        item = SubElement(root, 'invoice')
        for key, value in row.items():
            SubElement(item, key).text = value
    ElementTree(root).write(output / 'internal.xml', encoding='utf-8', xml_declaration=True)
    (output / 'external.json').write_text(json.dumps(external, indent=2), encoding='utf-8')
    manifest = dict(seed=seed, base_invoice_keys=count, internal_rows=len(internal),
                    external_rows=len(external), currency='INR')
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--count', type=int, default=5000)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    print(generate(count=args.count, seed=args.seed))
