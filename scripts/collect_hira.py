"""Download HIRA public claims and group additive amounts by specialty or province."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
import sys

from data_gokr import ARCHIVE_FILES, detail_url, download

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FIELDS = ("period", "label", "insurer", "copay", "noncovered", "total", "source", "note", "region")
REGIONS = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
           "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")
REGION_PREFIXES = dict(zip(
    ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원",
     "충청북", "충청남", "전라북", "전라남", "경상북", "경상남", "제주"), REGIONS
))
REGION_PREFIXES["전북"] = "전북"
AGGREGATES = {"계", "합계", "총계", "소계", "전체", "전국", "전국계"}
SOURCES = {
    "15139382": ("departments", "전국. 병원급 진료과목과 의원급 표시과목을 같은 표기 기준으로 집계. 약국 제외."),
    "15139381": ("regions", "의료기관 소재지 시도별 진료. 약국 제외."),
    "15055562": ("department_clinic_regions", "의원급의 표시과목 및 의료기관 소재지 기준. 약국 제외."),
    "15055565": ("department_hospital_regions", "병원급 이상의 진료과목 및 의료기관 소재지 기준. 약국 제외."),
    "15055561": ("regions", "시군구 자료를 의료기관 소재지 시도별로 합계. 약국 제외."),
}


def text_from_file(raw):
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV encoding is neither UTF-8 nor CP949")


def header_key(value):
    return re.sub(r"\s", "", value or "")


def find_column(headers, *aliases):
    for alias in aliases:
        for name in headers:
            if header_key(name) == alias or header_key(name).startswith(f"{alias}("):
                return name
    raise ValueError(f"Missing HIRA CSV column: {' / '.join(aliases)}")


def region_name(value):
    if value in REGIONS:
        return value
    return next((short for prefix, short in REGION_PREFIXES.items() if value.startswith(prefix)), None)


def collect_rows(dataset, raw, year=None):
    series, note = SOURCES[dataset]
    table = csv.DictReader(text_from_file(raw).splitlines())
    fields = table.fieldnames or []
    period_field = find_column(fields, "진료년도", "진료연도", "진료년", "연도")
    insurer_field = find_column(fields, "보험자부담금", "공단부담금")
    total_field = find_column(fields, "요양급여비용총액", "요양급여비용총금액")
    if any("천원" in header_key(field) or "백만원" in header_key(field)
           for field in (insurer_field, total_field)):
        raise ValueError("Unexpected HIRA amount unit. Review the original source.")
    cross_region = series in ("department_clinic_regions", "department_hospital_regions")
    if series == "departments" or cross_region:
        group_field = find_column(fields, "진료과목", "표시과목", "진료과목명", "표시과목명")
        detail_field = (find_column(fields, "시도", "시도명", "시도구분") if cross_region
                        else find_column(fields, "의료기관종별", "요양기관종별", "종별"))
    else:
        group_field = find_column(fields, "시도", "시도명", "시도구분")
        detail_field = find_column(fields, "시군구", "시군구명") if dataset == "15055561" else find_column(
            fields, "의료기관종별", "요양기관종별", "종별"
        )

    grouped = defaultdict(lambda: [0, 0])
    seen = set()
    source_keys = Counter()
    for row in table:
        group, detail = row[group_field].strip(), row[detail_field].strip()
        if header_key(group) in AGGREGATES or header_key(detail) in AGGREGATES:
            continue
        period = row[period_field].strip()
        if not re.fullmatch(r"(?:19|20)\d{2}", period):
            raise ValueError(f"Unexpected HIRA reference year {period!r}")
        if year is not None and period != str(year):
            continue
        if not group or not detail:
            raise ValueError("Unlabeled category in the HIRA CSV")
        source_key = (period, group, detail)
        signature = tuple(row[field] for field in fields)
        if signature in seen:
            continue
        seen.add(signature)
        source_keys[source_key] += 1
        location = ""
        if cross_region:
            location = region_name(detail)
            if location is None:
                raise ValueError(f"Unexpected province {detail!r}")
        if series == "regions":
            normalized = region_name(group)
            if normalized is None:
                raise ValueError(f"Unexpected province {group!r}")
            group = normalized
        insurer, total = [int(row[name].strip().replace(",", "")) for name in (insurer_field, total_field)]
        if not 0 <= insurer <= total:
            raise ValueError(f"Invalid HIRA amounts in {source_key}")
        grouped[period, group, location][0] += insurer
        grouped[period, group, location][1] += total

    repeated = [key for key, count in source_keys.items() if count > 1]
    if repeated:
        print(f"{dataset}: combined distinct rows with the same published category: {repeated[:10]}")

    periods = {period for period, group, location in grouped}
    if not periods:
        raise ValueError(f"No usable entries from {dataset}")
    for period in periods:
        categories = {group for row_year, group, location in grouped if period == row_year}
        if series == "regions" and len(categories) < (17 if int(period) >= 2013 else 16):
            raise ValueError(f"Incomplete provincial coverage for {period}")
        if cross_region and {location for row_year, group, location in grouped if row_year == period} != set(REGIONS):
            raise ValueError(f"Incomplete province list for {period}")
        if (series == "departments" or cross_region) and not {"내과", "정형외과", "이비인후과"} <= categories:
            raise ValueError(f"Core specialty rows missing for {period}")
    return [
        dict(period=period, label=group, insurer=insurer, copay=total - insurer,
             noncovered="", total=total, source=detail_url(dataset),
             note=note + " 진료연도·심사결정 기준. 선별급여 포함.", region=location)
        for (period, group, location), (insurer, total) in sorted(grouped.items())
    ]


def store_rows(series, updated):
    path = DATA / f"{series}.csv"
    years = {row["period"] for row in updated}
    remaining = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            remaining = [row for row in csv.DictReader(stream) if row["period"] not in years]
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(remaining + updated, key=lambda row: (row["period"], row.get("region", ""), row["label"])))
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=SOURCES, help="공공데이터포털 자료 번호")
    parser.add_argument("--file", type=Path, help="공공데이터포털에서 내려받은 원본 CSV")
    args = parser.parse_args()
    if args.file:
        if not args.dataset:
            parser.error("--file requires --dataset")
        rows = collect_rows(args.dataset, args.file.read_bytes())
        store_rows(SOURCES[args.dataset][0], rows)
        return

    failures = []
    datasets = (args.dataset,) if args.dataset else ("15139382", "15139381", "15055562", "15055565")
    for dataset in datasets:
        series = SOURCES[dataset][0]
        try:
            rows = collect_rows(dataset, download(dataset))
        except (ValueError, OSError) as error:
            print(f"{dataset}: {error}", file=sys.stderr)
            if dataset != "15139381":
                failures.append(dataset)
                rows = []
            else:
                try:
                    rows = collect_rows("15055561", download("15055561"))
                except (ValueError, OSError) as fallback_error:
                    print(f"15055561: {fallback_error}", file=sys.stderr)
                    failures.append(dataset)
                    rows = []
        years = {row["period"] for row in rows}
        for year in ARCHIVE_FILES.get(dataset, {}):
            if str(year) in years:
                continue
            try:
                rows.extend(collect_rows(dataset, download(dataset, year), year=year))
            except (ValueError, OSError) as error:
                print(f"{dataset} ({year}): {error}", file=sys.stderr)
        if rows:
            store_rows(series, rows)
            print(f"{series}: {len(rows)} rows")
    if failures:
        raise SystemExit(f"Failed to retrieve the current editions: {', '.join(failures)}")


if __name__ == "__main__":
    main()
