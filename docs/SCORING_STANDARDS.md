# AutoMarketIntel Scoring Standards

This document records scoring requirements that have been confirmed but are not yet fully implemented.

## v0.6-stable Pending Scoring Requirements

Date recorded: 2026-06-29

Status: recorded only. Do not change current scoring logic yet.

### Market Demand - Sales, BSR, Stability, and Keyword Demand

Dimension:

- Market demand
- Sales volume and BSR performance
- Sales stability

Total planned points for this dimension: 30.

#### Monthly Sales Performance - 10 points

Monthly sales performance should use fixed buckets on a 0-10 scale.

| Monthly sales | Score |
| --- | ---: |
| >= 1,000 units/month | 10 |
| 700 - 999 units/month | 9 |
| 500 - 699 units/month | 8 |
| 300 - 499 units/month | 7 |
| 200 - 299 units/month | 6 |
| 100 - 199 units/month | 5 |
| 50 - 99 units/month | 4 |
| 20 - 49 units/month | 2 |
| 10 - 19 units/month | 1 |
| < 10 units/month | 0 |

#### BSR Stability - 7 points

Question to answer:

- Is demand long-term and sustained, instead of a short-term rank spike?

| BSR performance in the last 90 days | Score |
| --- | ---: |
| Stable or improving BSR in the last 90 days | 7 |
| Stable growth in the last 90 days, with only minor fluctuations | 6 |
| Continuous BSR records in the last 90 days, but with large fluctuations | 5 |
| BSR has records, but there are gaps or volatility | 3 |
| Short-term BSR spike followed by decline | 1 |
| No valid BSR data | 0 |

#### Sales Trend - 7 points

Question to answer:

- Are sales growing, stable, or declining?

| Sales trend | Score |
| --- | ---: |
| Quarterly sales are clearly growing | 7 |
| Quarterly sales are stable with slight growth | 6 |
| Quarterly sales are basically stable | 5 |
| Monthly sales are visible, but quarterly sales data is insufficient | 4 |
| Sales fluctuate significantly | 2 |
| Quarterly sales are declining | 1 |
| No sales trend data | 0 |

#### Keyword Demand - 6 points

##### Core Keyword Search Volume - 2 points

| Core keyword search volume | Score |
| --- | ---: |
| High or medium-high search volume, with clear market demand | 2 |
| Average search volume, but stable search demand exists | 1 |
| Low search volume or no clear search demand | 0 |

##### Keyword Richness - 2 points

| Keyword richness | Score |
| --- | ---: |
| More than 3 effective related keywords | 1 |
| Few related keywords, or dependent on a single keyword | 0 |

Note: the user-provided standard labels this subdimension as 2 points, but the listed rules currently allocate only 0-1 point. Needs confirmation before implementation.

##### Keyword Precision - 2 points

Keyword precision = effective sample count / original sample count.

| Effective sample ratio | Score |
| --- | ---: |
| >= 70% | 2 |
| Below standard | 0 |

### Current System Observation

The current system calculates `demand_score` by relative normalization within the current sample set:

- lowest monthly sales in the current sample becomes 0
- highest monthly sales in the current sample becomes 100
- scores change when the sample pool changes

This does not match the fixed market-standard monthly-sales buckets above.

Example from the current local database on 2026-06-29:

| ASIN | Current monthly sales used by scoring | Fixed-bucket score required | Current normalized score, approximate 0-10 equivalent |
| --- | ---: | ---: | ---: |
| B0B58DWT1Z | 2010 | 10 | 10.0 |
| B093X3XWNP | 1901 | 10 | 9.4 |
| B076G82DX3 | 1794 | 10 | 8.8 |
| B0BB7YZL93 | 1000 | 10 | 4.5 |
| B06XC2ZX63 | 730 | 9 | 3.0 |
| B088LJ4QF6 | 387 | 7 | 1.2 |
| B06XBGL41L | 168 | 5 | 0.0 |

Implementation note for later:

- Keep raw monthly sales as the source field.
- Convert fixed 0-10 bucket scores to the system's 0-100 component scale if the rest of the score engine remains 0-100.
- Avoid using yearly `sales_history` rows as monthly sales.
- Add or map fields for 90-day BSR stability, quarterly sales trend, keyword search volume, keyword richness, and effective sample ratio before implementing the full market-demand dimension.
- When updating scoring, review other dimensions at the same time so market standards are consistent across the whole scorecard.

## Amazon Opportunity Score V1.0

Date recorded: 2026-06-29

Status: written into the system as the active Amazon scoring-standard baseline.

Scope:

- Amazon Opportunity Score is used to judge data opportunity for Amazon modification subcategories.
- Modification Strategy Score is a separate future system for strategic modification judgement.
- Vehicle library, platform library, and engine/platform assets remain core support assets for strategy and are not included in the Amazon automatic score.
- Old percentage-weight scoring is retained only as `V0.1 Legacy` for history reference.

Total score: 100.

| Dimension key | Dimension | Points |
| --- | --- | ---: |
| demand_strength_score | Market demand | 30 |
| revenue_potential_score | Revenue potential | 25 |
| category_entry_opportunity_score | Modification subcategory entry opportunity | 30 |
| competition_entry_score | Competition entry difficulty | 15 |

V1.0 implementation notes:

- The system now stores score-standard versions and sample score records.
- Database score-standard records use English names and stable rule keys; the frontend maps them to Chinese display text.
- The scoring page can show each version's standard in a modal.
- V1.0 includes the detailed market-demand rules above.
- Revenue potential, category entry opportunity, and competition entry difficulty are recorded as V1.0 top-level dimensions; detailed thresholds will be calibrated after more samples are accumulated.
