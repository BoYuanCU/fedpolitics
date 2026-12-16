"""Tools for collecting and integrating congressional hearing and Treasury data."""

import os
import re
import time
import json
import hashlib
import xml.etree.ElementTree as ET

from pathlib import Path
from html import unescape
from urllib.parse import urlparse, parse_qs

import requests
import pandas as pd
from dotenv import load_dotenv


# Default parameters

target_committees = [
    "Banking, Housing, and Urban Affairs",
    "Financial Services"
]

keywords = [
    "Federal Reserve",
    "monetary policy",
    "interest rate",
    "interest rates",
    "rate hike",
    "rate cut",
    "federal funds rate",
    "inflation",
    "price stability",
    "quantitative easing",
    "quantitative tightening",
    "FOMC",
    "maximum employment",
    "monetary tightening",
    "monetary easing"
]

fred_series = {
    "DGS2": "yield_2y",
    "DGS5": "yield_5y",
    "DGS10": "yield_10y",
    "DGS30": "yield_30y",
    "DFF": "fed_funds_rate"
}

topic_patterns = {
    "monetary_policy": r"monetary policy|quantitative easing|quantitative tightening|FOMC",
    "inflation": r"inflation|price stability",
    "interest_rate": r"interest rates?|rate hikes?|rate cuts?|federal funds rate",
    "fed": r"Federal Reserve",
    "employment": r"maximum employment|unemployment|labor market"
}


# API authentication

def get_api_key(name: str) -> str:
    """Retrieve an API key from environment variables."""

    load_dotenv()
    key = os.getenv(name)

    if not key:
        raise ValueError(f"Missing environment variable: {name}")

    return key


# GovInfo data acquisition

def get_hearing_packages(
    start_date: str,
    end_date: str
) -> pd.DataFrame:
    """Retrieve congressional hearing records using API pagination."""

    api_key = get_api_key("GOVINFO_API_KEY")
    url = f"https://api.govinfo.gov/published/{start_date}/{end_date}"

    records = []
    offset = "*"

    while True:

        params = {
            "collection": "CHRG",
            "pageSize": 100,
            "offsetMark": offset,
            "api_key": api_key
        }

        response = requests.get(url, params=params, timeout=60)

        if response.status_code != 200:
            raise RuntimeError(
                f"GovInfo API error: {response.status_code}"
            )

        data = response.json()
        records.extend(data.get("packages", []))

        next_offset = parse_qs(
            urlparse(data.get("nextPage") or "").query
        ).get("offsetMark", [None])[0]

        if not next_offset or next_offset == offset:
            break

        offset = next_offset
        time.sleep(0.2)

    return (
        pd.DataFrame(records, columns=[
            "packageId", "title", "dateIssued",
            "congress", "docClass", "packageLink",
            "lastModified"
        ])
        .drop_duplicates(subset="packageId")
        .reset_index(drop=True)
    )


def govinfo_request(
    url: str,
    cache_dir: Path = Path("cache")
) -> bytes:
    """Retrieve GovInfo content with caching and retries."""

    cache_dir.mkdir(parents=True, exist_ok=True)

    filename = hashlib.sha256(url.encode()).hexdigest()
    cache_file = cache_dir / filename

    if cache_file.exists():
        return cache_file.read_bytes()

    params = (
        {"api_key": get_api_key("GOVINFO_API_KEY")}
        if urlparse(url).hostname == "api.govinfo.gov"
        else {}
    )

    for attempt in range(3):

        try:
            response = requests.get(
                url, params=params, timeout=60
            )

        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue

        if response.status_code == 200:
            cache_file.write_bytes(response.content)
            return response.content

        if response.status_code in [429, 500, 502, 503, 504]:
            time.sleep(
                30 if response.status_code == 429
                else 2 ** attempt
            )

        else:
            raise RuntimeError(
                f"GovInfo API error: {response.status_code}"
            )

    raise RuntimeError("GovInfo request failed after three attempts.")


def extract_committees(xml_content: str | bytes) -> list[str]:
    """Extract congressional committee names from MODS XML."""

    root = ET.fromstring(xml_content)
    committees = []

    for element in root.iter():

        if element.tag.split("}")[-1] == "congCommittee":

            for child in element.iter():

                if child.tag.split("}")[-1] == "name":

                    if child.text:
                        committees.append(child.text.strip())

    return list(dict.fromkeys(committees))


def is_target_committee(
    committees: list[str],
    targets: list[str] | None = None
) -> bool:
    """Determine whether a hearing belongs to a target committee."""

    if targets is None:
        targets = target_committees

    return any(
        target.lower() in committee.lower()
        for committee in committees
        for target in targets
    )


def split_paragraphs(text: str) -> list[str]:
    """Split a congressional transcript into text paragraphs."""

    paragraphs = re.split(
        r"\n\s*\n|\n(?= {4,}\S)",
        text
    )

    return [
        p.strip()
        for p in paragraphs
        if p.strip()
    ]


def extract_passages(
    text: str,
    keywords: list[str],
    context_before: int = 1,
    context_after: int = 1
) -> list[str]:
    """Extract relevant paragraphs with surrounding context."""

    paragraphs = split_paragraphs(text)

    if not keywords:
        return []

    if context_before < 0 or context_after < 0:
        raise ValueError("Context parameters must be nonnegative.")

    pattern = re.compile(
        r"\b(?:" + "|".join(map(re.escape, keywords)) + r")\b",
        flags=re.IGNORECASE
    )

    intervals = []

    for i, paragraph in enumerate(paragraphs):

        if pattern.search(paragraph):

            start = max(0, i - context_before)
            end = min(len(paragraphs), i + context_after + 1)

            if intervals and start < intervals[-1][1]:
                intervals[-1][1] = max(intervals[-1][1], end)

            else:
                intervals.append([start, end])

    return [
        "\n\n".join(paragraphs[start:end])
        for start, end in intervals
    ]


def collect_hearing(
    package_id: str,
    search_keywords: list[str] | None = None,
    targets: list[str] | None = None
) -> list[dict]:
    """Collect relevant passages and metadata from a hearing."""

    if search_keywords is None:
        search_keywords = keywords

    base_url = f"https://api.govinfo.gov/packages/{package_id}"

    xml = govinfo_request(f"{base_url}/mods")
    committees = extract_committees(xml)

    if not is_target_committee(committees, targets):
        return []

    metadata = json.loads(
        govinfo_request(f"{base_url}/summary")
    )

    html_url = (
        f"https://www.govinfo.gov/content/pkg/"
        f"{package_id}/html/{package_id}.htm"
    )

    html = govinfo_request(html_url).decode(
        "utf-8", errors="replace"
    )

    text = unescape(re.sub(r"<[^>]+>", "", html))

    passages = extract_passages(text, search_keywords)

    return [
        {
            "package_id": package_id,
            "title": metadata.get("title"),
            "hearing_dates": metadata.get("heldDates", []),
            "date_issued": metadata.get("dateIssued"),
            "congress": metadata.get("congress"),
            "chamber": metadata.get("chamber"),
            "committee": "; ".join(committees),
            "passage_id": f"{package_id}_{i}",
            "passage": passage,
            "document_url": metadata.get("detailsLink")
        }
        for i, passage in enumerate(passages, start=1)
    ]


def collect_congressional_data(
    packages: pd.DataFrame,
    search_keywords: list[str] | None = None,
    targets: list[str] | None = None
) -> tuple[pd.DataFrame, list[str]]:
    """Collect congressional passages and report failed documents."""

    records = []
    failed = []

    for i, package_id in enumerate(
        packages["packageId"], start=1
    ):

        try:
            records.extend(
                collect_hearing(
                    package_id, search_keywords, targets
                )
            )

        except (
            RuntimeError,
            requests.RequestException,
            ET.ParseError,
            ValueError
        ):
            failed.append(package_id)

        if i % 25 == 0:
            print(f"Processed {i}/{len(packages)} hearings")

        time.sleep(0.2)

    print("Total passages collected:", len(records))
    print("Failed documents:", len(failed))

    columns = [
        "package_id", "title", "hearing_dates", "date_issued",
        "congress", "chamber", "committee", "passage_id",
        "passage", "document_url"
    ]

    return pd.DataFrame(records, columns=columns), failed


# FRED data acquisition

def get_fred_series(
    series_id: str,
    start_date: str,
    end_date: str
) -> pd.DataFrame:
    """Retrieve and clean a financial time series from FRED."""

    url = "https://api.stlouisfed.org/fred/series/observations"

    params = {
        "series_id": series_id,
        "api_key": get_api_key("FRED_API_KEY"),
        "file_type": "json",
        "observation_start": start_date,
        "observation_end": end_date
    }

    response = requests.get(url, params=params, timeout=30)

    if response.status_code != 200:
        raise RuntimeError(
            f"FRED API error: {response.status_code}"
        )

    data = response.json()

    df = pd.DataFrame(data["observations"])

    return (
        df[["date", "value"]]
        .assign(
            date=lambda x: pd.to_datetime(x["date"]),
            value=lambda x: pd.to_numeric(
                x["value"], errors="coerce"
            )
        )
        .rename(columns={"value": series_id})
    )


def get_financial_data(
    series: dict,
    start_date: str,
    end_date: str
) -> pd.DataFrame:
    """Collect and combine multiple FRED time series."""

    frames = [
        get_fred_series(series_id, start_date, end_date)
        .set_index("date")
        for series_id in series
    ]

    return (
        pd.concat(frames, axis=1, sort=True)
        .rename(columns=series)
        .sort_index()
        .reset_index()
    )


# Data cleaning and transformation

def clean_congressional_data(
    df: pd.DataFrame
) -> pd.DataFrame:
    """Clean congressional data and use the first recorded hearing date."""

    return (
        df.copy()
        .drop_duplicates(subset="passage_id")
        .dropna(subset=["passage"])
        .assign(
            hearing_date=lambda x: pd.to_datetime(
                x["hearing_dates"].str[0],
                errors="coerce"
            ),
            date_issued=lambda x: pd.to_datetime(
                x["date_issued"], errors="coerce"
            ),
            title=lambda x: x["title"].str.strip(),
            chamber=lambda x: x["chamber"].str.title(),
            passage=lambda x: x["passage"].str.strip()
        )
        .dropna(subset=["hearing_date"])
        .drop(columns="hearing_dates")
        .sort_values("hearing_date")
        .reset_index(drop=True)
    )


def add_text_features(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate keyword frequencies and assign rule-based topics."""

    df = df.copy()

    df["word_count"] = df["passage"].str.split().str.len()

    for topic, pattern in topic_patterns.items():

        df[f"{topic}_count"] = df["passage"].str.count(
            pattern, flags=re.IGNORECASE
        )

    df["topic"] = df["passage"].apply(
        lambda text: "; ".join(
            topic
            for topic, pattern in topic_patterns.items()
            if re.search(pattern, text, re.IGNORECASE)
        ) or "Other"
    )

    return df


def clean_financial_data(df: pd.DataFrame) -> pd.DataFrame:
    """Clean Treasury yields and calculate changes and spreads in basis points."""

    yield_columns = [
        "yield_2y", "yield_5y", "yield_10y", "yield_30y"
    ]

    df = (
        df.copy()
        .drop_duplicates(subset="date")
        .dropna(subset=yield_columns, how="all")
        .sort_values("date")
        .reset_index(drop=True)
    )

    for column in yield_columns:
        df[f"{column}_change"] = df[column].diff() * 100

    df["spread_10y_2y"] = (
        df["yield_10y"] - df["yield_2y"]
    ) * 100

    df["spread_30y_5y"] = (
        df["yield_30y"] - df["yield_5y"]
    ) * 100

    return df


# Data integration

def merge_datasets(
    congressional: pd.DataFrame,
    financial: pd.DataFrame
) -> pd.DataFrame:
    """Match congressional passages to market observations within seven days."""

    merged = pd.merge_asof(
        congressional.sort_values("hearing_date"),
        financial.rename(columns={"date": "market_date"})
        .sort_values("market_date"),
        left_on="hearing_date",
        right_on="market_date",
        direction="forward",
        tolerance=pd.Timedelta(days=7)
    )

    merged["date_gap"] = (
        merged["market_date"] - merged["hearing_date"]
    ).dt.days

    return merged


# Dataset loading and filtering

def load_dataset(
    name: str = "merged_data"
) -> pd.DataFrame:
    """Load a packaged Parquet dataset without an API key."""

    available = [
        "merged_data",
        "congressional_clean",
        "financial_clean"
    ]

    if name not in available:
        raise ValueError(f"Available datasets: {available}")

    directory = Path(__file__).resolve().parent / "data"

    return pd.read_parquet(directory / f"{name}.parquet")


def filter_dataset(
    df: pd.DataFrame,
    start_date: str | None = None,
    end_date: str | None = None,
    committee: str | None = None,
    topic: str | None = None
) -> pd.DataFrame:
    """Filter congressional data by dates, committee and topic."""

    df = df.copy()

    if start_date:
        df = df[
            df["hearing_date"] >= pd.Timestamp(start_date)
        ]

    if end_date:
        df = df[
            df["hearing_date"] <= pd.Timestamp(end_date)
        ]

    if committee:
        df = df[
            df["committee"].str.contains(
                committee, case=False, regex=False, na=False
            )
        ]

    if topic:
        df = df[
            df["topic"].str.contains(
                topic, case=False, regex=False, na=False
            )
        ]

    return df.reset_index(drop=True)


# Automated data pipeline

def build_dataset(
    start_date: str = "2015-01-01",
    end_date: str = "2025-12-31",
    search_keywords: list[str] | None = None,
    targets: list[str] | None = None
) -> pd.DataFrame:
    """Reproduce the integrated dataset through automated data collection."""

    get_api_key("GOVINFO_API_KEY")
    get_api_key("FRED_API_KEY")

    packages = get_hearing_packages(start_date, end_date)

    title_pattern = (
        r"federal reserve|monetary policy|inflation|"
        r"interest rates?|financial stability|"
        r"economic outlook|monetary report"
    )

    candidates = packages[
        packages["title"].str.contains(
            title_pattern, case=False, na=False
        )
    ]

    congressional, failed = collect_congressional_data(
        candidates, search_keywords, targets
    )

    if failed:
        raise RuntimeError(
            f"Collection incomplete: {len(failed)} failed documents."
        )

    if congressional.empty:
        raise ValueError("No relevant congressional passages found.")

    financial = get_financial_data(
        fred_series, start_date, end_date
    )

    congressional = add_text_features(
        clean_congressional_data(congressional)
    )

    financial = clean_financial_data(financial)

    return merge_datasets(congressional, financial)