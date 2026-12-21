"""CSV, safe XML and paginated JSON extraction."""
import logging
import os
import pandas as pd
import requests
from defusedxml import ElementTree
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)


def read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False).to_dict('records')


def read_xml(path):
    return [{field.tag: field.text or '' for field in node}
            for node in ElementTree.parse(path).getroot().findall('invoice')]


def parse_page(payload, page, page_size, expected_total=None):
    if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
        raise ValueError('API response must contain an items list')
    total = payload.get('total')
    if type(total) is not int or total < 0 or payload.get('page') != page:
        raise ValueError('Invalid API pagination metadata')
    if expected_total is not None and total != expected_total:
        raise ValueError('API snapshot changed during extraction')
    if len(payload['items']) != min(page_size, max(total - (page - 1) * page_size, 0)):
        raise ValueError('Incomplete API page')
    if not all(isinstance(row, dict) for row in payload['items']):
        raise ValueError('Invoice items must be JSON objects')
    return payload['items'], total


def read_api(base_url, page_size=500):
    retry = Retry(total=3, backoff_factor=0.3, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=['GET'])
    records, page, total = [], 1, None
    with requests.Session() as session:
        session.mount('http://', HTTPAdapter(max_retries=retry))
        session.mount('https://', HTTPAdapter(max_retries=retry))
        try:
            while True:
                response = session.get(base_url.rstrip('/') + '/api/invoices',
                                       params={'page': page, 'page_size': page_size},
                                       timeout=float(os.getenv('API_TIMEOUT', '10')))
                response.raise_for_status()
                items, total = parse_page(response.json(), page, page_size, total)
                records.extend(items)
                if len(records) >= total:
                    return records
                page += 1
        except (requests.RequestException, ValueError):
            log.exception('External API extraction failed at page %s', page)
            raise
