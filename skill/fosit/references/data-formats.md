# FOSIT data formats

Read this when preparing or fixing input files. All files are CSV, UTF-8, with a header row; column names are case-insensitive; extra columns are ignored; dates are `YYYY-MM-DD`. Full spec: `docs/SCHEMA.md` in the FOSIT repository.

## Daily sales by market (`check`, `plan`, `read --sales`)

| Column | Required | Meaning |
|---|---|---|
| `date` | yes | day, in the advertiser's reporting time zone |
| `geo_id` | yes | market ID in the chosen unit: CBSA code like `35620`, state like `NY`, or their own ID |
| `orders` | one of these | orders or conversions |
| `revenue` | one of these | revenue in the plan currency |

```csv
date,geo_id,orders,revenue
2026-06-01,35620,412,38211.50
2026-06-01,31080,298,27002.10
```

Common problems the `check` command reports, and the fix:
- **Duplicate (date, geo_id) rows** → sum them before loading.
- **A whole day missing for every market** → a data gap; fill it from the source system (FOSIT won't guess).
- **Missing days for a small market** → filled with 0 and reported; normal for tiny markets.
- **Unknown geo IDs** → wrong unit (e.g. DMA codes with `--unit cbsa`) or typos; those rows are dropped and listed.
- **Under 8 weeks of history** → plans are unreliable; get more history.
- For reading, the file must run **through the end of the cooldown** and still include the plan's history period.

## Order export (`orders`)

For advertisers who only have order-level data. FOSIT maps ZIPs to markets and adds up by day, locally.

| Column | Required | Meaning |
|---|---|---|
| `order_date` | yes | date or ISO timestamp (only the date part is used, no time-zone conversion) |
| `shipping_zip` | yes | 5-digit ZIP or ZIP+4 (3–4 digit ZIPs from spreadsheets are re-padded) |
| `revenue` | no | order revenue |
| `order_id` | no | duplicates are dropped |

More than 10% of orders with unmappable ZIPs is an error. With `--unit custom`, pass `--mapping` with columns `zip,geo_id[,geo_name]` (one market per ZIP).

## Spend & delivery (`read --spend`)

One file with every vendor's rows (each vendor usually sends its own; stack them).

| Column | Meaning |
|---|---|
| `date` | delivery day |
| `cell` | the vendor/cell **label exactly as in the plan** (or `cell_1`, `cell_2`…) |
| `geo_id` | market where impressions were delivered, in the plan's unit; `*` = not attributable |
| `impressions` | integer ≥ 0 |
| `spend` | media cost in the plan currency |

```csv
date,cell,geo_id,impressions,spend
2026-09-01,Vendor A,35620,182000,4100.00
2026-09-01,Vendor B,*,0,3950.00
```

Rows outside the test-plus-cooldown window are left out and reported. Impressions in control or held-out markets count as **leakage** (pushes measured lift toward zero); `*` rows are "unverifiable". If a vendor reports by ZIP or DMA instead of the plan's unit, map them first.

## Getting the data from common places
- **Shopify / ecommerce:** export orders with shipping ZIP → `orders` command.
- **Data warehouse:** `SELECT order_date AS date, <market> AS geo_id, COUNT(*) AS orders, SUM(revenue) AS revenue … GROUP BY 1, 2`.
- **Vendors:** ask each for daily impressions and spend by market (state, metro or ZIP), for the test and cooldown.

## Household tests (`household-read`)

Take the simplest level the vendor can give. All three give the same numbers. Household IDs can be hashed; they must be the same in every file. Full spec: `docs/SCHEMA.md` §8.

**1. Counts for each group** (`--summary groups.csv`): one row for each group, or for each group and segment.

| Column | Required | Meaning |
|---|---|---|
| `group` | yes | `test` or `control` (also `ads`, `treatment`, `exposed`; `holdout`, `ghost`, `no_ads`) |
| `segment` | no | an audience or split named before the test |
| `households` | yes | all households in the group |
| `buyers` | yes | households that bought at least one time in the window |
| `revenue` | no | the group's revenue in the window |
| `reached_households`, `reached_buyers`, `reached_revenue` | ghost bidding | the same, for households with an ad opportunity (a real ad, or a ghost ad in the control group) |
| `saw_real_ads` | no | control households that got a real ad by mistake |

```csv
group,households,buyers,revenue,reached_households,reached_buyers
test,320000,6890,551200,96100,2310
control,80000,1650,132000,24050,500
```

**2. One row for each household** (`--households households.csv`): `household_id`, `group`, and one of `orders` / `buyer` / `revenue`; optional `segment`, `reached` (1 = had an ad opportunity), `saw_ad`.

**3. Logs** (`--exposures exposures.csv --purchases purchases.csv [--assignment assignment.csv]`):
- Exposure log: `household_id`, `date` (or `timestamp`), `type` = `ad` or `ghost`. Impressions, or one row for each household and day.
- Purchase log: `household_id`, `date`, optional `revenue`.
- Assignment (optional): `household_id`, `group`, optional `segment`, for every household in the test. With it FOSIT also compares the whole groups.

Common problems:
- **Buyers above households, or a missing group** → the export is wrong; ask the vendor for it again.
- **Only exposed households in the test group and all households in the control group** → not comparable. Ask for ghost ads in the control group, or for all households in both groups.
- **A household with real ads and ghost ads** → FOSIT leaves it out and says how many. More than a few means the control group was not kept dark.
- **Many purchases with no household in the test** → the match is weak. The result reads too low; ask how purchases are matched.
- **Order-level purchase files have customer data.** Ask for hashed household IDs and no other customer fields before you open them.

## Look back (`lookback`)

The same daily sales by market as for a plan, from at least 8 weeks before the start through the end. The markets that got the change go in `--test-markets` (IDs, or a file with one ID on each line). A spend file is optional; its `cell` column must have the group's label (`Test markets` when you gave no label).

