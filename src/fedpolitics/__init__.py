"""Congressional monetary policy hearings and Treasury market data."""

from .fedpolitics import (
    get_api_key,
    get_hearing_packages,
    govinfo_request,
    extract_committees,
    is_target_committee,
    split_paragraphs,
    extract_passages,
    collect_hearing,
    collect_congressional_data,
    get_fred_series,
    get_financial_data,
    clean_congressional_data,
    add_text_features,
    clean_financial_data,
    merge_datasets,
    load_dataset,
    filter_dataset,
    build_dataset
)

__version__ = "0.1.0"