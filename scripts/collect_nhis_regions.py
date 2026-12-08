"""Collect annual NHIS provincial expenses for National Health Insurance members."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen

from collect_hira import REGIONS, region_name, text_from_file
from data_gokr import detail_url, download

DATASET = "3034274"
SOURCE = detail_url(DATASET)
CATALOG = f"https://www.data.go.kr/catalog/{DATASET}/fileData.json"
DATA = Path(__file__).resolve().parent.parent / "data" / "regions_nhis.csv"
FIELDS = ("period", "label", "insurer", "copay", "noncovered", "total", "source", "note")
NOTE = "국민건강보험공단 시도별 진료실적 · 건강보험만 · 급여비와 급여 진료비의 차이로 본인부담 산출 · 원자료 단위 천 원"
ARCHIVES = {
    2014: "uddi:1eb8bd30-7ae7-494e-8b1e-daf139e6096a",
    2015: "uddi:dba9cfa0-bdfa-479a-a976-8a183b77c276",
    2016: "uddi:4bd2d881-19e6-408d-8db5-9f69a56129c4",
    2017: "uddi:77a42aa5-acdf-4b41-bf85-cf4d1892d904",
    2018: "uddi:94511223-4c2b-4d4f-987c-bb9f1e146f65",
    2019: "uddi:61ea3a0b-ca4f-4963-ba49-b2c54b4dcdd9",
    2020: "uddi:52eabec2-79d6-48b8-9bf1-c371c826d8d9",
    2021: "uddi:524493fa-f557-4060-855e-89c4301b2613",
    2022: "uddi:15879eff-b939-46cc-aa77-ef0703c4c58b",
    2023: "uddi:9d8f13cb-68fd-4a4e-b171-9ac05ee65fe0",
    2024: "uddi:c1b7c846-c441-48f4-a6a9-837451dfc89f",
}


def current_year():
    request = Request(CATALOG, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=30) as response:
        metadata = json.load(response)
    match = re.search(r"_(20\d{2})1231$", metadata.get("alternateName", ""))
    if not match:
        raise ValueError("The NHIS catalog does not identify a dated annual file")
    return int(match[1])


def csv_key(value):
    return re.sub(r"[^가-힣0-9]", "", value or "")


def won_from_thousands(value):
    try:
        won = Decimal(value.strip().replace(",", "")) * 1000
        if won.is_finite() and won == won.to_integral_value():
            return int(won)
    except InvalidOperation:
        pass
    raise ValueError(f"Invalid NHIS expense in thousand won: {value!r}")


def collect_rows(raw, year):
    table = csv.DictReader(io.StringIO(text_from_file(raw)))
    columns = {csv_key(name): name for name in table.fieldnames or ()}
    region_column = columns.get("시도") or columns.get("시도명") or columns.get("시도별")
    type_column = columns.get("구분") or columns.get("자격구분") or columns.get("구분별")
    total_column = columns.get("진료비천원") or columns.get("총진료비천원")
    insurer_column = columns.get("급여비천원") or columns.get("총급여비천원") or columns.get("보험급여비천원")
    # The catalog specifies thousand won for this series. Older editions use
    # the same fields without the unit suffix printed in the CSV header.
    if year <= 2023 and columns.get("진료실인원") and columns.get("투약일수"):
        total_column = total_column or columns.get("총진료비")
        insurer_column = insurer_column or columns.get("급여비")
    if not all((region_column, type_column, total_column, insurer_column)):
        raise ValueError(f"Unexpected NHIS CSV headers: {table.fieldnames}")

    rows = {}
    types = set()
    for row in table:
        payer = csv_key(row[type_column])
        types.add(payer)
        # Historic editions encode health insurance as 건강, alongside 의료1종 and 의료2종.
        is_health_insurance = payer == "건강보험" or (year <= 2023 and payer == "건강")
        if not is_health_insurance:
            continue
        raw_region = (row[region_column] or "").strip()
        if csv_key(raw_region) in {"전국", "전국계", "총계", "계", "합계", "전체"}:
            continue
        region = region_name(raw_region)
        if region is None or region in rows:
            raise ValueError(f"Unexpected or repeated province {raw_region!r}")
        insurer, total = (won_from_thousands(row[column])
                          for column in (insurer_column, total_column))
        if not 0 < insurer <= total:
            raise ValueError(f"Invalid NHIS expenses for {year} {region}")
        rows[region] = dict(period=str(year), label=region, insurer=insurer, copay=total - insurer,
                            noncovered="", total=total, source=SOURCE, note=NOTE)
    if set(rows) != set(REGIONS):
        missing = ", ".join(region for region in REGIONS if region not in rows)
        raise ValueError(f"The NHIS file has incomplete province coverage. Missing: {missing}; payer values: {sorted(types)}")
    return [rows[region] for region in REGIONS]


def store_rows(updated):
    rows = {}
    if DATA.is_file():
        with DATA.open(encoding="utf-8-sig", newline="") as stream:
            rows.update({(row["period"], row["label"]): row for row in csv.DictReader(stream)})
    rows.update({(row["period"], row["label"]): row for row in updated})
    temp = DATA.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows[period, region] for period in sorted({key[0] for key in rows})
                         for region in REGIONS if (period, region) in rows)
    temp.replace(DATA)


def collect_archive(entry):
    year, edition = entry
    for attempt in range(2):
        try:
            return collect_rows(download(DATASET, edition), year)
        except URLError as error:
            if attempt == 1:
                print(f"NHIS regional {year}: {error}", file=sys.stderr)
        except (OSError, ValueError) as error:
            print(f"NHIS regional {year}: {error}", file=sys.stderr)
            break
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, help="기준 연도")
    parser.add_argument("--file", type=Path, help="공공데이터포털 원본 CSV 파일")
    parser.add_argument("--history", action="store_true", help="확인된 과거 판본도 수집")
    args = parser.parse_args()
    if args.file:
        if args.year is None:
            parser.error("--file requires --year")
        rows = collect_rows(args.file.read_bytes(), args.year)
    elif args.year in ARCHIVES:
        rows = collect_rows(download(DATASET, ARCHIVES[args.year]), args.year)
    else:
        latest = current_year()
        if args.year is not None and args.year != latest:
            parser.error(f"{args.year} has no registered edition ID. Use --file with the archived CSV.")
        rows = collect_rows(download(DATASET, ARCHIVES.get(latest)), latest)
        if args.history:
            editions = [(year, edition) for year, edition in ARCHIVES.items() if year < latest]
            with ThreadPoolExecutor(max_workers=3) as workers:
                for archived in workers.map(collect_archive, editions):
                    rows.extend(archived)
    store_rows(rows)
    print(f"NHIS regional data: {len(rows)} records updated")


if __name__ == "__main__":
    main()
