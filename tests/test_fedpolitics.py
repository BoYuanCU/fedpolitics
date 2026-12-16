import fedpolitics as fp
import pandas as pd
import pytest

from unittest.mock import patch, Mock


def test_version_is_defined():
    assert isinstance(fp.__version__, str)


# Fixtures

@pytest.fixture
def dataset():
    return fp.load_dataset()


@pytest.fixture
def sample_transcript():
    return (
        "Opening remarks.\n\n"
        "The Federal Reserve raised interest rates.\n\n"
        "Closing remarks."
    )


# Unit testing

def test_split_paragraphs(sample_transcript):
    assert len(fp.split_paragraphs(sample_transcript)) == 3


def test_extract_passages(sample_transcript):
    result = fp.extract_passages(
        sample_transcript, ["Federal Reserve"]
    )

    assert len(result) == 1
    assert "Federal Reserve" in result[0]
    assert "Opening remarks" in result[0]


def test_no_matching_keywords():
    assert fp.extract_passages(
        "Discussion of immigration policy.",
        ["Federal Reserve"]
    ) == []


# Parameterized testing

@pytest.mark.parametrize(
    "committee, expected",
    [
        ("Committee on Financial Services", True),
        ("Committee on Banking, Housing, and Urban Affairs", True),
        ("Committee on the Judiciary", False),
        ("Committee on Agriculture", False)
    ]
)
def test_multiple_committees(committee, expected):
    assert fp.is_target_committee([committee]) == expected


# Mocking API responses

def test_fred_api(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "test_key")

    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "observations": [
            {"date": "2024-01-02", "value": "4.25"},
            {"date": "2024-01-03", "value": "."}
        ]
    }

    with patch("requests.get", return_value=mock_response):
        result = fp.get_fred_series(
            "DGS10", "2024-01-01", "2024-01-03"
        )

    assert len(result) == 2
    assert result["DGS10"].iloc[0] == 4.25
    assert pd.isna(result["DGS10"].iloc[1])


# Dataset validation

def test_integrated_dataset(dataset):
    assert not dataset.empty
    assert dataset["passage_id"].is_unique
    assert dataset["market_date"].notna().all()
    assert dataset["date_gap"].between(0, 7).all()


def test_filter_dataset(dataset):
    result = fp.filter_dataset(
        dataset,
        start_date="2020-01-01",
        committee="Banking"
    )

    assert not result.empty
    assert (
        result["hearing_date"] >= pd.Timestamp("2020-01-01")
    ).all()
    assert result["committee"].str.contains(
        "Banking", case=False
    ).all()


# Exception testing

def test_invalid_dataset():
    with pytest.raises(ValueError):
        fp.load_dataset("invalid_name")


def test_invalid_context():
    with pytest.raises(ValueError):
        fp.extract_passages(
            "Federal Reserve",
            ["Federal Reserve"],
            context_before=-1
        )