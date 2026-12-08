"""Build a single HTML file with the local data embedded for offline use."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERIES = (
    "national", "payments", "departments", "regions",
    "department_noncovered", "region_noncovered",
    "department_clinic_history", "department_region_preview", "regions_nhis",
    "department_clinic_regions", "department_hospital_regions",
)
AMOUNTS = ("insurer", "copay", "noncovered", "total")


def read_series(name):
    path = ROOT / "data" / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in AMOUNTS:
            row[key] = int(row[key]) if row[key] else None
    return rows


def main():
    data = {name: read_series(name) for name in SERIES}
    embedded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    embedded = embedded.replace("<", "\\u003c")
    template = (ROOT / "site-template.html").read_text(encoding="utf-8")
    if template.count("__EXPENSE_DATA__") != 1:
        raise ValueError("Dashboard data placeholder missing or duplicated")
    (ROOT / "index.html").write_text(
        template.replace("__EXPENSE_DATA__", embedded), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
