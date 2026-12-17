# Data dictionary

## Source
- **Dataset:** Taiwanese Bankruptcy Prediction, UCI Machine Learning Repository (dataset 572), https://doi.org/10.24432/C5004D
- **Origin:** Taiwan Economic Journal, listed companies, 1999–2009. Bankruptcy is defined by the business regulations of the Taiwan Stock Exchange.
- **Use:** approved by the team for this applied AI project.
- **Size:** 6,819 companies, 220 bankrupt (3.2%).
- **Time:** the data has no dates. Each row is one company's ratios and whether it went bankrupt, so the warning time before failure cannot be measured.

## Files

| File | In Git | Made by | Contents |
|---|---|---|---|
| `data/raw/data.csv` | No (ignored) | Downloaded from UCI | Original data: 6,819 rows, 96 columns (95 ratios plus the target) |
| `data/processed/data_clean.csv` | Yes | `notebooks/FinSight_data_cleaning.ipynb` | Cleaned data: 6,819 rows, 80 columns (79 ratios plus the target). Column names cleaned; duplicate rows removed; missing and infinite values filled with the median; values on the wrong scale (millions instead of 0–1) fixed; outliers clipped to the 1st–99th percentile; constant and repeated columns (correlation above 0.999) removed |

To re-run the cleaning notebook, download the dataset from UCI and save it as `data/raw/data.csv`. The model only needs `data_clean.csv`.

## Target

| Column | Type | Values |
|---|---|---|
| `Bankrupt?` | integer | 1 = went bankrupt, 0 = did not |

## Model inputs (the 4 ratios the deployed model uses)
All ratios are published by the data provider on a **0–1 scale**. They are not the raw ratios a business would compute: for example, the median debt ratio here is 0.11. The ranges are from the training data.

| Model key | Dataset column | Meaning | Range | Typical healthy | Typical bankrupt |
|---|---|---|---|---|---|
| `net_income_to_assets` | Net Income to Total Assets | Profit after all costs and interest, per unit of assets | 0.680 – 0.888 | 0.811 | 0.766 |
| `debt_ratio` | Debt ratio % | Share of assets financed by debt | 0.014 – 0.239 | 0.109 | 0.187 |
| `cash_flow_to_assets` | Cash Flow to Total Assets | Cash generated per unit of assets | 0.524 – 0.806 | 0.646 | 0.639 |
| `asset_turnover` | Total Asset Turnover | Sales per unit of assets | 0.009 – 0.523 | 0.121 | 0.084 |

The other 75 columns of `data_clean.csv` were used only to compare models (see `notebooks/FinSight_baseline_model.ipynb`).
