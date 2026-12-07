# Mineral caps

cap = US annual supply (2020-2024 mean, USGS Mineral Commodity Summaries 2025) × New England share 3.95% × energy-sector share (30% = cap30, 10% = cap10) × 25 years (one 2026-2050 planning period, cumulative supply).

- New England share = mean of its share of US GDP (5.085%, BEA SAGDP1, 2024) and of US retail electricity sales (2.815%, EIA Electric Power Annual Table 2.8, 2024).
- Energy-sector share: Yao et al. (2025, npj Clean Energy) use 30%. Yao et al. (2026) give "10% or 30%" without saying which applies where, so both uniform tiers are run.
- No supply growth and no end-of-life recovery are assumed, so the caps are somewhat tighter than in Yao et al.
- Terbium is declared but no asset uses it, so it is not capped.
- `caps.json`: the tonnes used by the model. `caps_table.csv`: supply, both caps and the basis for each mineral. `ree_split.csv`: the Nd / Pr / Dy split of rare-earth supply and its sources.
- Provisional: the Nd / Pr / Dy split (the source used by Yao, Fernández 2017, is paywalled). Lithium uses US imports only, because US production is withheld, and lithium content is treated as lithium carbonate equivalent.
- The raw supply numbers, with URLs and page numbers, are kept outside this repository.
