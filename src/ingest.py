"""Day 1: load raw monthly A&E CSV files into SQLite without changing their contents.

Rules:
- Files in data/raw are never edited.
- Every file is recorded in raw_files with a SHA-256 hash, so a revised file is detected.
- Each file gets its own table (raw_<file stem>), because column names change over the years.
- All values are stored as text. Cleaning and typing happen on Day 2.
"""
import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
DB_PATH = Path("data/ae.db")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def table_name(path: Path) -> str:
    return "raw_" + re.sub(r"[^0-9a-zA-Z]+", "_", path.stem).strip("_").lower()


def read_csv(path: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(path, dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Could not decode {path.name}")


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS raw_files ("
        "file_name TEXT PRIMARY KEY, table_name TEXT, sha256 TEXT, "
        "n_rows INTEGER, n_cols INTEGER, loaded_at TEXT)"
    )
    files = sorted(RAW_DIR.glob("*.csv"))
    if not files:
        print(f"No CSV files found in {RAW_DIR}. Download some first.")
        return

    for path in files:
        digest = sha256(path)
        row = con.execute(
            "SELECT sha256 FROM raw_files WHERE file_name = ?", (path.name,)
        ).fetchone()
        if row and row[0] == digest:
            print(f"skip      {path.name} (unchanged)")
            continue
        status = "revised" if row else "loaded"
        df = read_csv(path)
        tbl = table_name(path)
        df.to_sql(tbl, con, if_exists="replace", index=False)
        con.execute(
            "INSERT OR REPLACE INTO raw_files VALUES (?,?,?,?,?,?)",
            (path.name, tbl, digest, len(df), df.shape[1],
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        con.commit()
        print(f"{status:9} {path.name}: {len(df)} rows, {df.shape[1]} columns")
    con.close()


if __name__ == "__main__":
    main()
