"""Pull every tab of the Google Sheet into data/*.csv, then rebuild docs/data.json.

Usage (from the project root):
    python update_data.py              # download, validate, replace CSVs, run export_data.py
    python update_data.py --no-export  # only refresh the CSVs
    python update_data.py --force      # accept a tab whose header row changed

Setup, once:
  1. Share the sheet as "Anyone with the link can view".
  2. Paste the sheet ID and each tab's gid below.
       - Sheet ID: the long string in the URL between /d/ and /edit
       - gid: open a tab, then copy the number after "#gid=" in the URL
"""
import argparse
import csv
import io
import os
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

SHEET_ID = "121c50BspW79J_vi2wQA3XaPFq7vsatx7WT2tkfn7st4"

# tab / file name  ->  gid of that tab
TABS = {
    "damage_multis": 294626676,         # <- replace each number with the tab's real gid
    "damage_ranges": 179520817,
    "fire_modes": 714896329,
    "gun_names": 0,
    "gun_ratings": 141296463,
    "gun_stats": 1221784926,
    "projectile_profiles": 2092601249,
}

try:  # certifi ships an up-to-date CA bundle; fixes CERTIFICATE_VERIFY_FAILED on many Mac Pythons
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
URL = "https://docs.google.com/spreadsheets/d/{sid}/export?format=csv&gid={gid}"


def fetch(name: str, gid: int) -> bytes:
    url = URL.format(sid=SHEET_ID, gid=gid)
    try:
        with urllib.request.urlopen(url, timeout=30, context=SSL_CONTEXT) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{name}: HTTP {e.code}. Is the sheet shared as 'anyone with the link can view', "
                           f"and are the sheet ID and gid right?") from e
    except urllib.error.URLError as e:
        hint = ""
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            hint = " Fix: run `pip install certifi` and try again."
        raise RuntimeError(f"{name}: network error ({e.reason}).{hint}") from e

    head = body[:200].lstrip().lower()
    if head.startswith(b"<!doctype") or head.startswith(b"<html"):
        raise RuntimeError(f"{name}: got a web page instead of a CSV. The sheet is probably not shared "
                           f"publicly, or the gid is wrong.")
    if not body.strip():
        raise RuntimeError(f"{name}: downloaded file is empty.")
    return body


def header_of(text: str) -> list:
    return next(csv.reader(io.StringIO(text)), [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-export", action="store_true", help="skip rebuilding docs/data.json")
    ap.add_argument("--force", action="store_true", help="accept changed header rows")
    args = ap.parse_args()

    if SHEET_ID.startswith("PASTE"):
        sys.exit("Fill in SHEET_ID and each tab's gid at the top of update_data.py first.")
    if list(TABS.values()).count(0) > 1:
        sys.exit("More than one tab still has gid 0 (only the sheet's first tab can be 0). "
                 "Fill in each tab's real gid at the top of update_data.py.")

    DATA_DIR.mkdir(exist_ok=True)
    problems = []

    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        tmp = Path(tmp)

        # 1. download everything into a temp folder; touch nothing real yet
        for name, gid in TABS.items():
            try:
                body = fetch(name, gid)
            except RuntimeError as e:
                problems.append(str(e))
                continue

            text = body.decode("utf-8-sig")
            new_head = header_of(text)
            old = DATA_DIR / f"{name}.csv"
            if old.exists():
                old_head = header_of(old.read_text(encoding="utf-8-sig"))
                if old_head != new_head and not args.force:
                    problems.append(f"{name}: header row changed.\n    old: {old_head}\n    new: {new_head}\n"
                                    f"    (re-run with --force if that's intentional)")
                    continue
            (tmp / f"{name}.csv").write_bytes(body)
            rows = max(0, text.count("\n") - 1)
            print(f"downloaded {name:<20} ~{rows} rows")

        # 2. if anything failed, stop with the old data untouched
        if problems:
            print("\nNo files were replaced. Problems:")
            for p in problems:
                print(" -", p)
            sys.exit(1)

        # 3. every tab succeeded: swap them in
        for f in tmp.glob("*.csv"):
            os.replace(f, DATA_DIR / f.name)
    print(f"\nUpdated {len(TABS)} CSVs in {DATA_DIR}/")

    if not args.no_export:
        print("\nRebuilding docs/data.json ...\n")
        subprocess.run([sys.executable, str(ROOT / "export_data.py")], check=True)
        print('\nNext: git add . && git commit -m "Update data" && git push')


if __name__ == "__main__":
    main()