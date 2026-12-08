"""Collect the published NHIS payment table, retaining prior years."""
import csv
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = "https://www.nhis.or.kr/announce/wbhaec11406m01.do"
DATA = Path(__file__).resolve().parent.parent / "data" / "payments.csv"
FIELDS = ("period", "label", "insurer", "copay", "noncovered", "total", "source", "note")


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("th", "td") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def parse_table(html):
    parser = TableRows()
    parser.feed(html)
    headers = next((
        [cell for cell in row if re.search(r"20\d{2}년", cell)]
        for row in parser.rows
        if row and row[0] == "구분" and sum(bool(re.search(r"20\d{2}년", cell)) for cell in row) >= 3
    ), [])
    amounts_by_type = {
        row[0]: row[2:]
        for row in parser.rows
        if len(row) > 2 and row[0] in ("진료비", "급여비") and row[1] == "계"
    }
    if not headers or set(amounts_by_type) != {"진료비", "급여비"}:
        raise ValueError("NHIS payment table columns could not be identified")
    if any(len(row) != len(headers) for row in amounts_by_type.values()):
        raise ValueError("The NHIS payment table has an unexpected number of cells")

    amounts = []
    for header, total_value, insurer_value in zip(headers, amounts_by_type["진료비"], amounts_by_type["급여비"]):
        year = re.search(r"20\d{2}", header).group()
        quarter = re.search(r"([1-4])\s*(?:/\s*4\s*)?분기", header)
        period = year
        note = "공단 지급일 기준. 원자료 단위 천 원."
        if quarter and quarter[1] != "4":
            period += f" 1~{int(quarter[1]) * 3}월"
            note += " 연중 누계."
        total, insurer = [
            int(re.match(r"[\d,]+", value)[0].replace(",", "")) * 1_000
            for value in (total_value, insurer_value)
        ]
        if not 0 < insurer <= total:
            raise ValueError(f"Unexpected NHIS payment figures for {period}")
        amounts.append(dict(
            period=period, label=period.replace(year, f"{year}년", 1), insurer=insurer, copay=total - insurer,
            noncovered="", total=total, source=SOURCE, note=note,
        ))
    return amounts


def main():
    req = Request(SOURCE, headers={"User-Agent": "Mozilla/5.0 (medical-expense-statistics)"})
    with urlopen(req, timeout=40) as response:
        page = response.read().decode("utf-8-sig")
    latest = parse_table(page)
    existing = {}
    if DATA.exists():
        with DATA.open(encoding="utf-8-sig", newline="") as stream:
            existing = {row["period"]: row for row in csv.DictReader(stream)}
    refreshed_years = {row["period"].split()[0] for row in latest}
    existing = {period: row for period, row in existing.items()
                if " " not in period or period.split()[0] not in refreshed_years}
    existing.update({row["period"]: row for row in latest})
    temp = DATA.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(existing[period] for period in sorted(existing))
    temp.replace(DATA)


if __name__ == "__main__":
    main()
