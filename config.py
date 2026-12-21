"""Environment configuration shared by the CLI and mock API."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
DATA_DIR = Path(os.getenv('DATA_DIR', str(ROOT / 'data')))
REPORT_DIR = Path(os.getenv('REPORT_DIR', str(ROOT / 'reports')))


def database_config():
    return dict(host=os.getenv('MYSQL_HOST', '127.0.0.1'),
                port=int(os.getenv('MYSQL_PORT', '3307')),
                database=os.getenv('MYSQL_DATABASE', 'financial_demo'),
                user=os.getenv('MYSQL_USER', 'demo'),
                password=os.environ['MYSQL_PASSWORD'], connection_timeout=10)
