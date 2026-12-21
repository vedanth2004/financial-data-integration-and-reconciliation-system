-- One result per composite key. Unkeyed rejected rows get individual results.
-- Issue precedence: duplicate > invalid > missing > field comparisons.
-- No FULL OUTER JOIN in MySQL: use LEFT JOIN plus reverse anti-join UNION ALL.
INSERT INTO reconciliation_results
 (run_id,result_key,vendor_id,invoice_id,invoice_date,currency,category,
  purchase_difference,tax_difference,total_difference,detail)
WITH keyed AS (
 SELECT run_id,vendor_id,invoice_id, MIN(invoice_date) invoice_date,
        MIN(currency) currency, MAX(duplicate_count) copies,
        MIN(is_valid) all_valid
 FROM staging_invoices
 WHERE run_id = %(run_id)s AND vendor_id IS NOT NULL AND invoice_id IS NOT NULL
 GROUP BY run_id,vendor_id,invoice_id
), issues AS (
 SELECT * FROM keyed WHERE copies > 1 OR all_valid = 0
), pairs AS (
 SELECT i.vendor_id,i.invoice_id,i.invoice_date,i.currency,
        e.currency external_currency,
        i.purchase_amount-e.purchase_amount pd,
        i.tax_amount-e.tax_amount td, i.total_amount-e.total_amount totald,
        e.invoice_id external_id, i.invoice_id internal_id,
        i.invoice_date <> e.invoice_date date_diff
 FROM internal_invoices i LEFT JOIN external_invoices e
 ON i.run_id=e.run_id AND i.vendor_id=e.vendor_id AND i.invoice_id=e.invoice_id
 WHERE i.run_id=%(run_id)s
 UNION ALL
 SELECT e.vendor_id,e.invoice_id,e.invoice_date,e.currency,e.currency,
        NULL,NULL,NULL,e.invoice_id,NULL,0
 FROM external_invoices e LEFT JOIN internal_invoices i
 ON i.run_id=e.run_id AND i.vendor_id=e.vendor_id AND i.invoice_id=e.invoice_id
 WHERE e.run_id=%(run_id)s AND i.invoice_id IS NULL
), clean AS (
 SELECT p.*,
   (pd<>0)+(td<>0)+(totald<>0)+(currency<>external_currency)+(date_diff<>0) changes
 FROM pairs p
 WHERE NOT EXISTS (SELECT 1 FROM issues q
   WHERE p.vendor_id=q.vendor_id AND p.invoice_id=q.invoice_id)
)
SELECT %(run_id)s,CONCAT(vendor_id,':',invoice_id),vendor_id,invoice_id,
 invoice_date,currency,
 CASE WHEN internal_id IS NULL THEN 'MISSING_IN_INTERNAL'
      WHEN external_id IS NULL THEN 'MISSING_IN_EXTERNAL'
      WHEN currency<>external_currency OR date_diff<>0 OR changes>1 THEN 'MULTIPLE_FIELD_MISMATCH'
      WHEN pd<>0 THEN 'PURCHASE_AMOUNT_MISMATCH'
      WHEN td<>0 THEN 'TAX_AMOUNT_MISMATCH'
      WHEN totald<>0 THEN 'TOTAL_AMOUNT_MISMATCH'
      ELSE 'MATCHED' END,
 CASE WHEN currency=external_currency THEN pd END,
 CASE WHEN currency=external_currency THEN td END,
 CASE WHEN currency=external_currency THEN totald END,
 CASE WHEN currency<>external_currency THEN 'Currency conflict: monetary differences suppressed'
      WHEN date_diff<>0 THEN 'Invoice date conflict'
      ELSE 'Internal minus external; exact decimal comparison' END
FROM clean
UNION ALL
SELECT run_id,CONCAT(vendor_id,':',invoice_id),vendor_id,invoice_id,invoice_date,currency,
 CASE WHEN copies>1 THEN 'DUPLICATE_INVOICE' ELSE 'INVALID_RECORD' END,
 NULL,NULL,NULL,'Quarantined key; inspect staging and validation errors'
FROM issues
UNION ALL
SELECT run_id,CONCAT('ROW:',staging_id),vendor_id,invoice_id,invoice_date,currency,
 'INVALID_RECORD',NULL,NULL,NULL,'Missing or invalid composite identifier'
FROM staging_invoices
WHERE run_id=%(run_id)s AND (vendor_id IS NULL OR invoice_id IS NULL);
