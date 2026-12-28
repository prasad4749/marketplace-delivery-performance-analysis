# Marketplace Delivery Performance Analysis

JForce Solutions, Machine Learning Engineer assessment, Task 1

## Project overview

A Python script that cleans a raw marketplace order file, measures courier on-time delivery for May 2026, and produces a summary table, an order-level audit file and two charts.

## Business problem

> For orders delivered in May 2026, what is the on-time delivery rate by courier?

## Key findings

| courier | eligible_orders | on_time_orders | on_time_rate |
|---|---|---|---|
| Blue Dart | 1 | 1 | 1.0000 |
| FastBee | 2 | 1 | 0.5000 |
| ShipQuick | 2 | 1 | 0.5000 |

- Overall, 3 of 5 eligible orders were on time (60.0%) and 2 were late.
- Blue Dart has the highest rate at 100%, from a single order.
- FastBee and ShipQuick tie for the lowest rate at 50%, with two orders each.
- ShipQuick's late order, O1002, took 4 days against a promise of 3. FastBee's late order, O1008, took 2 days against a recorded promise of -2.
- **Five orders are too few to rank couriers.** One more order could change any of these rates substantially.
- O1008 is late only because its promised days value is negative, which looks like a data error. Without that order, FastBee would be at 100% and the overall rate at 75%.

## Dataset description

`task1_marketplace_delivery_sla_raw.csv` has 10 rows, 13 columns and 8 unique orders. Dates are in `DD-MM-YY` format. The analysis uses `order_id`, `shipped_at`, `delivered_at`, `updated_at`, `courier`, `order_status`, `promised_days` and `is_test_order`.

## Technologies used

Python 3.11, Pandas, NumPy, Matplotlib, Seaborn. Tested versions are in `requirements.txt`.

## Data-cleaning process

| Issue | Records | Decision |
|---|---|---|
| Duplicate with different values | O1002 (2 rows) | Keep the row updated 08-05-26, not the one updated 07-05-26 |
| Exact duplicate | O1006 (2 rows) | Keep one row |
| Inconsistent courier names | `shipquick`, `Fastbee`, `Bluedart` | Standardise to ShipQuick, FastBee, Blue Dart |
| Inconsistent status capitalisation | `delivered` / `Delivered` | Compare in lower case |
| Delivered outside May | O1004 (01-06-26) | Exclude |
| Cancelled, no delivery date | O1005 | Exclude; the missing date is not filled in |
| Test order | O1007 | Exclude |
| Negative promised days | O1008 (-2) | Keep, apply the formula literally (Late), and flag for review |

This takes 10 raw rows to 5 eligible orders. The script prints every excluded row with its CSV line number and reason.

Duplicates are resolved before any other filter. If an order were first recorded as delivered and later corrected to cancelled, filtering first would bring back the outdated row.

## Calculation methodology

```text
actual_transit_days = delivered_at - shipped_at
On Time             = actual_transit_days <= promised_days, otherwise Late
on_time_rate        = on_time_orders / eligible_orders
```

| order_id | courier | shipped | delivered | transit days | promised | status |
|---|---|---|---|---|---|---|
| O1001 | ShipQuick | 01 May | 03 May | 2 | 2 | On Time |
| O1002 | ShipQuick | 03 May | 07 May | 4 | 3 | Late |
| O1003 | FastBee | 05 May | 06 May | 1 | 2 | On Time |
| O1006 | Blue Dart | 11 May | 14 May | 3 | 3 | On Time |
| O1008 | FastBee | 16 May | 18 May | 2 | -2 | Late |

Couriers are sorted by on-time rate, then by number of orders, then by name.

## Visualization descriptions

**Chart 1** shows each courier's on-time rate, with the number of orders under each name.

![On-time delivery rate by courier](chart1_on_time_rate_by_courier.png)

**Chart 2** shows the on-time and late order counts behind those rates.

![On-time vs late orders by courier](chart2_on_time_vs_late_counts.png)

## How to run the project

Requires Python 3.11 or later. In PowerShell, from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python task1_analysis.py
```

The script overwrites the four output files, then re-reads them and checks them against the metric definition. It exits with code 1 if the input is unusable or a check fails.

| File | Contents |
|---|---|
| `task1_analysis.py` | The full analysis |
| `courier_delivery_summary.csv` | One row per courier |
| `may_2026_delivery_order_audit.csv` | One row per eligible order |
| `chart1_on_time_rate_by_courier.png` | Chart 1 |
| `chart2_on_time_vs_late_counts.png` | Chart 2 |

## Limitations and assumptions

- The sample is five orders, so the results describe this file and do not predict courier performance.
- Transit time is counted in calendar days because the file has no times of day. Weekends and holidays count.
- The period is based on `delivered_at`, not on the order or shipping date.
- Payment status does not affect eligibility. O1003 has a pending payment but was delivered, so it counts.
- The assignment's formula is applied literally, so a negative promise is always scored Late. The intended value for O1008 should be confirmed with the data owner.
- The city names `Bangalore` and `Bengaluru` both appear. City is not used in this metric, so they were left as they are.
- A courier name that is not in the script's mapping is kept as written and flagged for review.

## Interview explanation

- **Problem solved:** I turned a raw order file with duplicates, test orders and invalid values into a courier on-time rate that can be traced back to individual orders.
- **Why Pandas:** It handles date parsing, filtering, de-duplication and grouping in one readable workflow, and the same code works on a much larger file.
- **Duplicate records:** I compared the rows for each repeated order. O1006 was an exact copy, but O1002 had different values, so I kept the row with the latest `updated_at`.
- **Delivery performance:** I subtracted the shipping date from the delivery date, compared the result with the promised days, and divided on-time orders by eligible orders.
- **Visualizations:** Seaborn draws the rate bars and Matplotlib draws the stacked counts. Both show the number of orders so the percentages are not over-read.
- **Insights:** The overall rate was 60%, with one late order each from ShipQuick and FastBee. The main lesson is about data quality: 5 of 10 rows were not eligible, and one negative promise value accounts for the difference between 60% and 75%.
