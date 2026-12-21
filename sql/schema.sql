-- MySQL 8.0.16+ (CHECK constraints enforced), snapshots scoped by run_id.
CREATE TABLE IF NOT EXISTS pipeline_runs (
 run_id CHAR(36) PRIMARY KEY,
 fingerprint CHAR(64) NOT NULL,
 status ENUM('RUNNING','COMPLETED','FAILED') NOT NULL,
 started_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 finished_at TIMESTAMP(6) NULL,
 error_message TEXT,
 INDEX idx_fingerprint (fingerprint, status)
);
CREATE TABLE IF NOT EXISTS vendors (
 vendor_id VARCHAR(64) PRIMARY KEY,
 vendor_name VARCHAR(200) NOT NULL
);
CREATE TABLE IF NOT EXISTS staging_invoices (
 staging_id BIGINT PRIMARY KEY AUTO_INCREMENT,
 run_id CHAR(36) NOT NULL,
 source ENUM('internal','external') NOT NULL,
 channel VARCHAR(20) NOT NULL,
 source_row INT NOT NULL,
 vendor_id VARCHAR(64),
 invoice_id VARCHAR(64),
 invoice_date DATE,
 currency VARCHAR(3),
 raw_payload JSON NOT NULL,
 is_valid BOOLEAN NOT NULL,
 duplicate_count INT NOT NULL,
 FOREIGN KEY (run_id) REFERENCES pipeline_runs(run_id),
 UNIQUE (run_id, source, channel, source_row),
 INDEX idx_stage_key (run_id, vendor_id, invoice_id, source)
);
CREATE TABLE IF NOT EXISTS validation_errors (
 error_id BIGINT PRIMARY KEY AUTO_INCREMENT,
 staging_id BIGINT NOT NULL,
 error_message VARCHAR(300) NOT NULL,
 FOREIGN KEY (staging_id) REFERENCES staging_invoices(staging_id)
);
CREATE TABLE IF NOT EXISTS internal_invoices (
 run_id CHAR(36) NOT NULL,
 vendor_id VARCHAR(64) NOT NULL,
 invoice_id VARCHAR(64) NOT NULL,
 invoice_date DATE NOT NULL,
 purchase_amount DECIMAL(14,2) NOT NULL,
 tax_amount DECIMAL(14,2) NOT NULL,
 total_amount DECIMAL(14,2) NOT NULL,
 currency CHAR(3) NOT NULL,
 PRIMARY KEY (run_id, vendor_id, invoice_id),
 FOREIGN KEY (run_id) REFERENCES pipeline_runs(run_id),
 FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
 CHECK (purchase_amount >= 0 AND tax_amount >= 0),
 CHECK (total_amount = purchase_amount + tax_amount),
 INDEX idx_internal_date (run_id, invoice_date)
);
CREATE TABLE IF NOT EXISTS external_invoices (
 run_id CHAR(36) NOT NULL,
 vendor_id VARCHAR(64) NOT NULL,
 invoice_id VARCHAR(64) NOT NULL,
 invoice_date DATE NOT NULL,
 purchase_amount DECIMAL(14,2) NOT NULL,
 tax_amount DECIMAL(14,2) NOT NULL,
 total_amount DECIMAL(14,2) NOT NULL,
 currency CHAR(3) NOT NULL,
 PRIMARY KEY (run_id, vendor_id, invoice_id),
 FOREIGN KEY (run_id) REFERENCES pipeline_runs(run_id),
 FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
 CHECK (purchase_amount >= 0 AND tax_amount >= 0),
 CHECK (total_amount = purchase_amount + tax_amount),
 INDEX idx_external_date (run_id, invoice_date)
);
CREATE TABLE IF NOT EXISTS reconciliation_results (
 result_id BIGINT PRIMARY KEY AUTO_INCREMENT,
 run_id CHAR(36) NOT NULL,
 result_key VARCHAR(150) NOT NULL,
 vendor_id VARCHAR(64),
 invoice_id VARCHAR(64),
 invoice_date DATE,
 currency VARCHAR(3),
 category ENUM('MATCHED','PURCHASE_AMOUNT_MISMATCH','TAX_AMOUNT_MISMATCH',
  'TOTAL_AMOUNT_MISMATCH','MULTIPLE_FIELD_MISMATCH','MISSING_IN_INTERNAL',
  'MISSING_IN_EXTERNAL','DUPLICATE_INVOICE','INVALID_RECORD') NOT NULL,
 purchase_difference DECIMAL(14,2),
 tax_difference DECIMAL(14,2),
 total_difference DECIMAL(14,2),
 detail VARCHAR(300) NOT NULL,
 FOREIGN KEY (run_id) REFERENCES pipeline_runs(run_id),
 UNIQUE (run_id, result_key),
 INDEX idx_result_category (run_id, category),
 INDEX idx_result_vendor (run_id, vendor_id)
);
