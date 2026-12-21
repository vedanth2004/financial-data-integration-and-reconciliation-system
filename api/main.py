"""Simulated external financial API. No government or banking connection."""
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from config import DATA_DIR, REPORT_DIR


@asynccontextmanager
async def lifespan(app):
    app.state.invoices = json.loads((DATA_DIR / 'external.json').read_text(encoding='utf-8'))
    yield


app = FastAPI(title='Simulated External Financial System', lifespan=lifespan,
              description='Synthetic invoices only; not a banking or government API.')


@app.get('/health')
def health():
    return {'status': 'ok', 'simulated': True, 'records': len(app.state.invoices)}


@app.get('/api/invoices')
def invoices(page: int = Query(1, ge=1), page_size: int = Query(500, ge=1, le=1000)):
    records = app.state.invoices
    start = (page - 1) * page_size
    return {'page': page, 'page_size': page_size, 'total': len(records),
            'items': records[start:start + page_size]}


@app.get('/api/invoices/{invoice_id}')
def invoice(invoice_id: str, vendor_id: str = Query(...)):
    records = [r for r in app.state.invoices if r['invoice_id'] == invoice_id.upper().strip()
               and r['vendor_id'] == vendor_id.upper().strip()]
    if not records:
        raise HTTPException(404, 'Invoice not found')
    # A list preserves conflicting duplicates rather than picking a winner.
    return {'items': records, 'count': len(records)}


@app.get('/api/reports/{report_name}')
def download_report(report_name: str):
    allowed = {'reconciliation_report.csv','mismatch_report.csv','validation_errors.csv',
               'vendor_summary.csv','reconciliation_summary.csv','monthly_summary.csv'}
    if report_name not in allowed or not (REPORT_DIR / report_name).is_file():
        raise HTTPException(404, 'Report unavailable; run the pipeline first')
    return FileResponse(REPORT_DIR / report_name, media_type='text/csv', filename=report_name)
