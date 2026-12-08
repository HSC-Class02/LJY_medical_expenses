"""Download current and archived public CSV attachments from data.go.kr."""

import csv
import html
import io
import json
import re
from http.cookiejar import CookieJar
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = "https://www.data.go.kr"
METADATA_PATH = "/tcs/dss/selectFileDataDownload.do"
ATTACHMENT_PATH = "/cmm/cmm/fileDownload.do"
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
DETAIL_ID = re.compile(r"uddi\s*:\s*(" + UUID + r")", re.I)
FILE_ID = re.compile(r"FILE_\d+")
ARCHIVE_FILES = {
    "15139382": {2024: "FILE_000000003547909"},
    "15055562": {2025: "FILE_000000003678410"},
    "15055565": {2022: "FILE_000000002757337"},
}


def detail_url(dataset_id):
    """Return the catalog detail page for a file dataset."""
    dataset_id = str(dataset_id)
    if not dataset_id.isdigit():
        raise ValueError("A data.go.kr file dataset ID must contain only digits")
    return f"{BASE}/data/{dataset_id}/fileData.do"


def _request(opener, url, referer=None, form=None):
    headers = {"User-Agent": "Mozilla/5.0 (compatible; HSC medical expense data collector)",
               "Accept": "*/*", "Accept-Language": "ko,en;q=0.5"}
    if referer:
        headers["Referer"] = referer
    if form is not None:
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Origin"] = BASE
    req = Request(url, data=urlencode(form).encode("ascii") if form is not None else None,
                  headers=headers)
    with opener.open(req, timeout=30) as response:
        return response.read()


def _decode(data):
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Expected UTF-8 or CP949 data")


def version_ids(dataset_id):
    """Read the public edition IDs present on the current detail page."""
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    return _edition_ids(_decode(_request(opener, detail_url(dataset_id))), str(dataset_id))


def _edition_ids(document, dataset_id):
    document = html.unescape(document).replace("%3A", ":").replace("%3a", ":")
    # Put IDs from this item's download actions ahead of other IDs in the page.
    controls = re.findall(r"(?:fn_)?fileDataDown\s*\(([^)]*)\)", document, re.I)
    own_controls = [control for control in controls if dataset_id in control]
    ordered = DETAIL_ID.findall("\n".join(own_controls)) + DETAIL_ID.findall(document)
    return tuple(dict.fromkeys(f"uddi:{uuid.lower()}" for uuid in ordered))


def _attachment(opener, page, file_id, serial=1, name=None):
    params = {"atchFileId": file_id, "fileDetailSn": serial, "insertDataPrcus": "N"}
    if name:
        params["dataNm"] = name
    data = _request(opener, f"{BASE}{ATTACHMENT_PATH}?{urlencode(params)}", referer=page)
    sample = _decode(data)
    header = next(csv.reader(io.StringIO(sample)), [])
    if len(header) < 2 or sample.lstrip().startswith(("<", "{", "[")):
        raise ValueError(f"The portal returned a response other than a CSV for {file_id}")
    return data


def download(dataset_id, edition=None):
    """Return CSV bytes for the current file, an edition ID, or a known archived year.

    Use version_ids(dataset_id) to discover the edition IDs published in the detail
    page. A known archived year uses its cataloged direct attachment identifier.
    """
    dataset_id = str(dataset_id)
    page = detail_url(dataset_id)
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    if isinstance(edition, int) or (isinstance(edition, str) and edition.isdecimal()):
        file_id = ARCHIVE_FILES.get(dataset_id, {}).get(int(edition))
        if file_id is None:
            raise ValueError(f"No registered attachment for {dataset_id} edition {edition}")
        return _attachment(opener, page, file_id)
    if edition is not None and FILE_ID.fullmatch(edition):
        return _attachment(opener, page, edition)
    document = _decode(_request(opener, page))
    if edition is None:
        entries = _edition_ids(document, dataset_id)
        if not entries:
            raise ValueError(f"Could not find a download control for dataset {dataset_id}")
        edition = entries[0]
    if not DETAIL_ID.fullmatch(edition):
        raise ValueError(f"Invalid data.go.kr edition ID: {edition}")
    form = {"publicDataPk": dataset_id, "publicDataDetailPk": edition,
            "atchFileId": "", "fileDetailSn": "1", "publicDataTyCode": "PR0051",
            "url": METADATA_PATH}
    url = BASE + METADATA_PATH
    try:
        metadata = json.loads(_request(opener, url, page, form))
        file_id = _file_id(metadata)
    except (URLError, ValueError):
        metadata = json.loads(_request(opener, f"{url}?{urlencode(form)}", page))
        file_id = _file_id(metadata)
    serial = metadata.get("fileDetailSn") or 1
    name = (metadata.get("dataSetFileDetailInfo") or {}).get("dataNm")
    return _attachment(opener, page, file_id, serial, name)


def _file_id(metadata):
    file_id = metadata.get("atchFileId") if isinstance(metadata, dict) else None
    if not file_id or not FILE_ID.fullmatch(file_id):
        raise ValueError("The download metadata did not identify a data.go.kr attachment")
    return file_id
