-- name: reconciliation_summary
-- A logical invoice key is distinct from an extracted source row.
SELECT category, COUNT(*) invoice_keys,
 ROUND(100.0*COUNT(*)/SUM(COUNT(*)) OVER (),2) percentage
FROM reconciliation_results WHERE run_id=%(run_id)s
GROUP BY category ORDER BY category;

-- name: vendor_summary
-- Never aggregate monetary differences across currencies.
SELECT vendor_id,currency,COUNT(*) invoice_keys,
 SUM(category<>'MATCHED') discrepancy_keys,
 SUM(purchase_difference) purchase_difference,
 SUM(tax_difference) tax_difference,SUM(total_difference) total_difference,
 SUM(ABS(total_difference)) absolute_total_difference
FROM reconciliation_results WHERE run_id=%(run_id)s
GROUP BY vendor_id,currency ORDER BY vendor_id,currency;

-- name: monthly_summary
SELECT DATE_FORMAT(invoice_date,'%%Y-%%m') invoice_month,currency,
 COUNT(*) invoice_keys,SUM(category='MATCHED') matched,
 SUM(category<>'MATCHED') discrepancies,SUM(total_difference) total_difference
FROM reconciliation_results WHERE run_id=%(run_id)s
GROUP BY invoice_month,currency ORDER BY invoice_month,currency;

-- name: duplicate_groups
-- All copies are preserved; HAVING detects duplicates even across file partitions.
SELECT source,vendor_id,invoice_id,COUNT(*) source_rows,COUNT(*)-1 excess_rows
FROM staging_invoices WHERE run_id=%(run_id)s
 AND vendor_id IS NOT NULL AND invoice_id IS NOT NULL
GROUP BY source,vendor_id,invoice_id HAVING COUNT(*)>1;

-- name: run_metrics
SELECT COUNT(*) extracted_rows,SUM(is_valid=0) invalid_source_rows,
 SUM(duplicate_count>1) rows_in_duplicate_groups
FROM staging_invoices WHERE run_id=%(run_id)s;

-- name: discrepancy_ranking
-- INNER JOIN enriches the results; a window ranks discrepancies within currency.
SELECT r.vendor_id,v.vendor_name,r.currency,COUNT(*) discrepancy_keys,
 DENSE_RANK() OVER (PARTITION BY r.currency ORDER BY COUNT(*) DESC) discrepancy_rank
FROM reconciliation_results r INNER JOIN vendors v ON r.vendor_id=v.vendor_id
WHERE r.run_id=%(run_id)s AND r.category<>'MATCHED'
GROUP BY r.vendor_id,v.vendor_name,r.currency;
