import json
from unittest.mock import patch
import pytest
import requests
from fastapi.testclient import TestClient
from api.main import app
from pipeline.extract import read_csv, read_xml, parse_page, read_api
from scripts.generate_data import generate


def test_csv_xml_json_and_seed(tmp_path):
    manifest = generate(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    generate(tmp_path)
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert len(read_csv(tmp_path/'internal.csv')) + len(read_xml(tmp_path/'internal.xml')) == manifest['internal_rows']
    assert len(json.loads((tmp_path/'external.json').read_text())) == manifest['external_rows']


def test_json_page():
    rows, total = parse_page({'page':1, 'total':1, 'items':[{'invoice_id':'A'}]},1,500)
    assert total == 1 and rows[0]['invoice_id'] == 'A'


@pytest.mark.parametrize('payload', [{}, {'page':1,'total':2,'items':[]},
                                      {'page':2,'total':0,'items':[]},
                                      {'page':1,'total':1,'items':['bad']}])
def test_bad_json(payload):
    with pytest.raises(ValueError):
        parse_page(payload,1,500)


def test_api_timeout(caplog):
    with patch('requests.Session.get', side_effect=requests.Timeout('simulated timeout')):
        with pytest.raises(requests.Timeout):
            read_api('http://simulation')
    assert 'extraction failed' in caplog.text


def test_api_http_failure():
    with patch('requests.Session.get') as get:
        get.return_value.raise_for_status.side_effect = requests.HTTPError('503')
        with pytest.raises(requests.HTTPError):
            read_api('http://simulation')


def test_api_endpoints(tmp_path, monkeypatch):
    generate(tmp_path)
    monkeypatch.setattr('api.main.DATA_DIR', tmp_path)
    with TestClient(app) as client:
        assert client.get('/health').json()['simulated'] is True
        first = client.get('/api/invoices?page=1&page_size=3').json()
        second = client.get('/api/invoices?page=2&page_size=3').json()
        assert len(first['items']) == 3 and first['items'] != second['items']
        assert client.get('/api/invoices?page=0').status_code == 422
        row = first['items'][0]
        assert client.get('/api/invoices/'+row['invoice_id'],params={'vendor_id':row['vendor_id']}).status_code == 200
        assert client.get('/api/invoices/unknown',params={'vendor_id':'unknown'}).status_code == 404


def test_report_download_allowlist(tmp_path, monkeypatch):
    generate(tmp_path)
    monkeypatch.setattr('api.main.DATA_DIR', tmp_path)
    monkeypatch.setattr('api.main.REPORT_DIR', tmp_path)
    with TestClient(app) as client:
        assert client.get('/api/reports/reconciliation_report.csv').status_code == 404
        (tmp_path/'reconciliation_report.csv').write_text('category,count\nMATCHED,1\n')
        response = client.get('/api/reports/reconciliation_report.csv')
        assert response.status_code == 200 and 'MATCHED,1' in response.text
        (tmp_path/'secret.txt').write_text('not a report')
        assert client.get('/api/reports/secret.txt').status_code == 404
