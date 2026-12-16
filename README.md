\## Final Project Bo Yuan

\## fedpolitics



\## Overview



fedpolitics is a Python package for collecting, cleaning, transforming, and integrating U.S. congressional hearing records and Treasury market data. It was developed as an Option B1 data project for the Modern Data Structures course at Columbia University.



The package uses the GovInfo and FRED APIs to construct a dataset of congressional monetary policy discussions and =financial

market data between 2015 and 2025.



\## Installation



Install the package from TestPyPI:



```bash

pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ fedpolitics

```



Alternatively, install the package from the local project directory:



```bash

uv sync

```



\# API Authentication



API keys are required only when collecting new data. Users can access

the existing datasets without API credentials.



API keys can be obtained from:



\- GovInfo: https://api.data.gov/signup/

\- FRED: https://fred.stlouisfed.org/docs/api/api\_key.html



Create a `.env` file containing:



```text

GOVINFO\_API\_KEY=your\_govinfo\_key

FRED\_API\_KEY=your\_fred\_key

```



\## Data Sources



\# 1. GovInfo



https://www.govinfo.gov/api



Congressional hearing records are collected from the Senate Committee on Banking, Housing, and Urban Affairs and the House Committee on Financial Services.



\# 2. FRED



https://fred.stlouisfed.org/docs/api/fred/



The following financial time series data collected include DGS2, DGS5, DGS10, DGS30, and DFF.



\## Usage Example



\# Load the integrated dataset



```python

import fedpolitics as fp



df = fp.load\_dataset()

df.head()

```



\# Load individual datasets



```python

congressional = fp.load\_dataset("congressional\_clean")

financial = fp.load\_dataset("financial\_clean")

```

\# Filter congressional records



```python

filtered = fp.filter\_dataset(

&#x20;   df,

&#x20;   start\_date="2020-01-01",

&#x20;   end\_date="2025-12-31",

&#x20;   committee="Banking",

&#x20;   topic="inflation"

)

```



\# Extract relevant passages



```python

text = (

&#x20;   "Opening remarks.\\n\\n"

&#x20;   "The Federal Reserve raised interest rates.\\n\\n"

&#x20;   "Closing remarks."

)



passages = fp.extract\_passages(

&#x20;   text,

&#x20;   keywords=\["Federal Reserve", "interest rates"],

&#x20;   context\_before=1,

&#x20;   context\_after=1

)

```



\# Retrieve financial data



```python

treasury = fp.get\_fred\_series(

&#x20;   "DGS10",

&#x20;   "2024-01-01",

&#x20;   "2024-12-31"

)

```



\# Reproduce the dataset



```python

data = fp.build\_dataset(

&#x20;   start\_date="2015-01-01",

&#x20;   end\_date="2025-12-31"

)

```



This function requires both API keys and performs automated data

collection, cleaning, transformation, and integration.



\## Data Collection Methodology



The initial GovInfo collection retrieved 12,607 congressional hearing records. Keyword filtering of hearing titles identified 135 candidate documents for further processing.



XML metadata was parsed to identify the relevant congressional

committees. HTML transcripts were processed using string manipulation and regular expressions to extract passages related to monetary policies. The collection process produced 5,050 passages from 100 unique hearing documents.



Financial data was retrieved from FRED, they were converted into numerical format, and cleaned to remove dates without Treasury yield observations. Daily yield changes were calculated in basis  points.



\## Data Limitations



\- Title-based filtering may exclude relevant hearings with unrelated titles.

\- Keyword matching does not necessarily establish the substantive

&#x20; relevance or policy stance of a passage.

\- Speaker identities are not independently verified.

\- For documents containing multiple hearing dates, the first recorded hearing date is used.

\- Multiple passages from the same hearing share financial observations and should not be treated as independent market events.

\- API records may be revised after the original data collection.



\## Testing



Run the test suite using:



```bash

uv run pytest

```



The package includes 13 passing test cases covering unit testing,

fixtures, parameterized testing, mocked API responses, exception

handling, and dataset validation.



The tests do not require real API keys or network access.



\## License



MIT License.



