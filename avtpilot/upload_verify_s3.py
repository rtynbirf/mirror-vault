#!/usr/bin/env python3
"""Upload an account snapshot to one S3-compatible bucket and verify by read-back."""
import hashlib, json, os, sys, tempfile
from pathlib import Path
import boto3
from botocore.config import Config
from s3_config import load_s3_config

ROOT = Path(os.environ.get("ACCOUNT_INVENTORY_OUT", "account-snapshot"))
S3_CONFIG = load_s3_config(os.environ)
ENDPOINT = S3_CONFIG["endpoint"]
BUCKET = S3_CONFIG["bucket"]
ACCESS = S3_CONFIG["access_key_id"]
SECRET = S3_CONFIG["secret_access_key"]
PREFIX = os.environ.get("OBJECT_PREFIX", "account/rtynbirf/snapshots").strip("/")

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    manifest = json.loads((ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    snapshot_id = manifest["snapshot_id"]
    prefix = f"{PREFIX}/{snapshot_id}"
    files = sorted(p for p in ROOT.rglob("*") if p.is_file())
    if not files:
        raise RuntimeError(f"No snapshot files found under {ROOT}")
    s3 = boto3.client("s3", endpoint_url=ENDPOINT,
        aws_access_key_id=ACCESS, aws_secret_access_key=SECRET,
        region_name=os.environ.get("OBJECT_REGION", "auto"),
        config=Config(signature_version="s3v4", retries={"max_attempts": 5}))
    receipt = []
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            key = f"{prefix}/{rel}"
            local_hash = digest(path)
            s3.upload_file(str(path), BUCKET, key)
            downloaded = tmpdir / rel
            downloaded.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(BUCKET, key, str(downloaded))
            remote_hash = digest(downloaded)
            if local_hash != remote_hash:
                raise RuntimeError(f"SHA256 mismatch after read-back: {key}")
            receipt.append({"key": key, "size_bytes": path.stat().st_size,
                            "sha256": local_hash, "readback_sha256": remote_hash})
    result = {"provider": os.environ.get("OBJECT_PROVIDER", "unknown"),
              "bucket": BUCKET, "prefix": prefix, "snapshot_id": snapshot_id, "verified_objects": len(receipt),
              "objects": receipt, "status": "READBACK_VERIFIED"}
    out = ROOT / f"storage-receipt-{os.environ.get('OBJECT_PROVIDER','unknown')}.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"provider": result["provider"], "bucket": BUCKET,
                      "verified_objects": len(receipt), "status": result["status"]}, indent=2))

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"UPLOAD_OR_VERIFY_FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
