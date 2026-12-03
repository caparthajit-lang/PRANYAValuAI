# Market-data source register and provenance

| Source | URL | Data | Connector in this build | Basis |
|---|---|---|---|---|
| Damodaran Online | https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html | Country ERP and CRP (`ctryprem`), historical returns (`histretSP`), industry betas (`beta<Region>`) | **Working out of the box.** Discovers current and archived files, downloads them and parses them | Datasets are published for public download. Cite the source and dataset date |
| FBIL | https://www.fbil.org.in/ | G-Sec yields and benchmark rates | Authorised-feed adapter, plus official file import | No public API was found. Terms may restrict reuse, so use a licensed or authorised endpoint |
| RBI DBIE | https://data.rbi.org.in/ | Official yields, macro and FX | Authorised-feed adapter, plus official file import | No public API was found. Cite the source and retrieval date |
| Nifty Indices | https://www.niftyindices.com/reports/historical-data | Index price and TRI history | Authorised-feed adapter (licensed subscription), plus native parsing of the manual-download CSV | The site's [terms](https://niftyindices.com/terms-of-use) prohibit automated collection without written consent |
| NSE / BSE | https://www.nseindia.com/ · https://www.bseindia.com/ | Security prices | Authorised-feed adapter (licensed feed), plus native parsing of the price-history CSV | Exchange data needs a licence ([NSE data policy](https://nseindia.com/market-data/nse-data-policy)) |
| SEBI | https://www.sebi.gov.in/ | Regulatory reference | Reference only | Verify current applicability |

**No connector scrapes a site whose terms prohibit automated collection, and none bypasses access controls.**
These terms were reviewed on 2 Dec 2026. Re-check them before going into production.

## Connector behaviour
Every connector has a timeout, up to two retries with backoff, HTTP 429 back-off, clear 401, 403 and 404 messages,
per-source throttling (1.5 s between Damodaran requests), and a response cache (default 24 hours, in `data/cache`).
`health_check()` never raises an exception.

### Damodaran connector (`market_data/connectors.py → DamodaranConnector`, parsers in `market_data/damodaran.py`)
* **Discovery**: reads the published current and archive index pages and lists the matching files. It only downloads
  from the NYU Stern host.
* **Parsers** find rows and columns by their labels and raise an error if those labels are missing. They never guess a value.
  * `ctryprem` gives the country's total ERP (`includes_country_risk = True`), its CRP, and the mature-market ERP
    (total minus CRP, `includes_country_risk = False`). All are **USD-based**, and the model flags the currency
    difference for review.
  * `histretSP` gives three annual series (USD): the S&P 500 total return, the 10Y T-bond return and the 3M T-bill
    return. These feed the historical-ERP tool.
  * `beta<Region>` gives the industry unlevered beta, with levered beta, D/E, tax rate and number of firms recorded in
    the methodology field. On the Beta page, **Industry dataset** mode relevers it at the subject's D/E and tax rate.
* **Valuation-date integrity**: the publication date is read **from inside the workbook** (`Date of update`). Archive
  file names carry the *previous* year, so `ctryprem24.xlsx` is the 1-Jan-2025 update. A vintage published after the
  valuation date is stored but flagged, and the CAPM and Beta pages will not adopt it.
* A copy you downloaded manually can be uploaded and goes through the same parser.

### Authorised-feed adapter (`AuthorisedFeedConnector`)
This generic adapter works with any endpoint you are licensed to call: a vendor feed, an exchange data product,
an official API or an internal service. Configure it in `.env` (see `.env.example`) with the endpoint (supporting
`{start}`, `{end}` and `{symbol}` placeholders), CSV or JSON format, the JSON records path, the date and value field
names, the date format, the kind (observation or series), parameter, unit and instrument metadata, and an auth header.
**`PRANYA_<SOURCE>_LICENCE_CONFIRMED=yes` is required before any fetch.** Credentials are never displayed. Rows that
can't be parsed are reported and skipped, never filled in. Only values inside the requested date range are kept.

### Official manual-download files
The Time series importer reads provider exports directly. It normalises padded headers (`Date `, `Close `),
prefers `Total Returns Index` over `Close`, ignores `PREV. CLOSE`, strips thousand separators, and reads dates
day-first (`31 Mar 2025`, `28-Mar-2025`) while parsing ISO dates as ISO.

## Provenance fields stored
Observations record: source_id, provider, source_name, source_url, access_method, licence_note, parameter,
value, unit, currency, instrument, tenor, market, observation_date, publication_date, retrieval_timestamp,
period_start, period_end, methodology, includes_country_risk, raw_file_hash (SHA-256), validation_status,
is_synthetic and entered_by.
Adopted parameters add: method, source_ref, rationale, is_override, override_reason, status, entered_by and
entered_at, approved_by and approved_at, and details (JSON).
Time series record: dataset name, kind, return type, currency, source, access method, licence, file hash and importer.
The valuation date is held on the assignment, and every observation is evaluated against it.

## Import formats
* **Observations** (CSV/XLSX): the required columns are `parameter, value, unit, observation_date, source_name`.
  Units of `percent` and `bps` are converted to decimals when a value is adopted.
* **Series**: `date` plus one of `value`, `close`, `level`, `price`, `return` or `yield`, or `year` plus `return` for annual series.
* **Peers**: `name, levered_beta, market_cap, debt, cash, tax_rate, revenue, ebitda, pat, source,
  inclusion_rationale, included, …`.

## Synthetic data
Every file in `sample_data/` is fictitious and marked `is_synthetic` / NOT LIVE. The app adds an information
exception and a report banner whenever synthetic data is used.
