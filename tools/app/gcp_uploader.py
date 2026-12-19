import hashlib
import sqlite3
import os
from pathlib import Path
from typing import Optional
from google.cloud import storage

# Config via env
GCS_BUCKET = os.getenv("GCS_BUCKET")
CREDENTIALS_PATH = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = UPLOAD_DIR / "uploads.db"

_client = None
_bucket = None

def get_gcs_client():
    global _client, _bucket
    if _client is None:
        if CREDENTIALS_PATH and Path(CREDENTIALS_PATH).exists():
            _client = storage.Client.from_service_account_json(CREDENTIALS_PATH)
        else:
            _client = storage.Client()  # ADC / metadata server
        _bucket = _client.bucket(GCS_BUCKET)
    return _bucket

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS uploads (
                hash TEXT PRIMARY KEY,
                local_path TEXT NOT NULL,
                gcs_path TEXT,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

def upload_file(local_path: Path) -> dict:
    """Upload ke GCS dengan dedupe by SHA256"""
    init_db()
    h = file_hash(local_path)
    
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("SELECT gcs_path FROM uploads WHERE hash=?", (h,))
        row = cur.fetchone()
        if row:
            return {"status": "duplicate", "hash": h, "gcs_path": row[0], "skipped": True}
        
        # Upload ke GCS
        bucket = get_gcs_client()
        gcs_path = f"wallpapers/{h}{local_path.suffix}"
        blob = bucket.blob(gcs_path)
        blob.upload_from_filename(str(local_path))
        
        # Public URL (optional, set ACL kalau perlu)
        # blob.make_public()
        # public_url = blob.public_url
        
        full_gcs_path = f"gs://{GCS_BUCKET}/{gcs_path}"
        conn.execute("INSERT INTO uploads (hash, local_path, gcs_path) VALUES (?, ?, ?)",
                     (h, str(local_path), full_gcs_path))
        
        return {"status": "uploaded", "hash": h, "gcs_path": full_gcs_path, "skipped": False}

def check_uploaded(hash_: str) -> Optional[str]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("SELECT gcs_path FROM uploads WHERE hash=?", (hash_,))
        row = cur.fetchone()
        return row[0] if row else None