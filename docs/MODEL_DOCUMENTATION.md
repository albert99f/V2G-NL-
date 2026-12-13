# Dutch LV Grid Congestion & V2G/V2H Flexibility Model — Technical & User Documentation

**Live Web App:** https://albert99f.github.io/V2G-NL-/app/lv_grid_model_v4.html  
**Repository:** https://github.com/albert99f/V2G-NL- (`workflow/`, `config/config.yaml`, `app/lv_grid_model_v4.html`)

---

## 1. Overview & Quick Start

The **NL LV Grid & V2G/V2H Flexibility Model (`v4`)** is a national, bottom-up engineering model of Dutch medium-to-low-voltage (MV/LV) distribution transformer loading across **3,393 CBS districts (*wijken*)**. It runs a full-year quarter-hourly simulation (**35,040 time steps per district**, or 35,136 in leap years) combining open Dutch grid assets, metered energy statistics, EV mobility outlooks, winter heat pump stress, and stylized radial LV feeder voltage checks to quantify:

1. **Baseline & future MV/LV transformer thermal overloads and LV feeder voltage violations** (`>253 V` solar feed-in rise and `<207 V` winter import drop per EN 50160).
2. **Grid relief from bidirectional EV charging**, comparing **V2H** (behind-the-meter home peak-shaving), **Home V2G** (transformer-shared neighbor support), and **Public AC V2G** (11 kW street charge points), including **overnight recharge rebound (`00–06h`, `01–04h`, or `00–02h cliff`)** and round-trip losses.

### Running the App

- **Zero-install browser mode:** Open the GitHub Pages link above in any modern browser. On startup, the app automatically fetches its three bundled datasets from `app/data/`:
  - `district_master_2024.xlsx`
  - `nedu_2027_e1_e2.csv`
  - `pdok_wijken_2024_simple.geojson`
- **Local mode:** Serve the `app/` directory over HTTP (e.g. `python -m http.server 8000` inside `app/`) and open `http://localhost:8000/lv_grid_model_v4.html`. *(Opening via `file://` blocks `fetch()`, in which case you can drag-and-drop the three files manually in Sidebar Section 1.)*
- **Workspace Tour:**
  - **Left Sidebar (Sections 1–7):** Data inputs, scenario scope, V2H/V2G controls, transformer fleet & voltage limits, demand/PV/EV multipliers, heat pump & cold-snap layer, and diversity/dispersion parameters.
  - **Top KPI Cards:** National/filtered totals for districts, households, stations, thermal overloads (`>limit` and critical `>100%`), excess MW above threshold, EN 50160 voltage risk (`>253 V / <207 V`), and deltas vs. the no-flexibility baseline.
  - **Spatial Map Tab:** Interactive choropleth across NL districts (including thermal overload, V2G/V2H relief, voltage risk, peak voltage, and official DSO Capaciteitskaart import/feed-in overlays).
  - **District Table Tab:** Sortable/searchable table of all modelled districts (plus filter toggles for overloaded and `SUSPECT` districts).
  - **Breakdowns Tab:** Aggregated comparison tables by **Urbanity Archetype**, **DSO Territory**, and **Transformer Class (`160 / 250 / 400 / 630 kVA`)**, including `>253 V` and `<207 V` station counts.
  - **Methodology Tab:** Live summary reflecting your currently active parameters.
  - **District Inspector Panel (bottom):** Clicking any district on the map or table reveals its metadata, QA notes, peak feeder voltage bounds, DSO Capaciteitskaart feeder & queue context, and **24-hour quarter-hourly load curves** for its peak import and feed-in days.
  - **Export Results CSV:** Downloads all active district results as semicolon-delimited UTF-8 CSV (`lv_grid_flex_results_v4.csv`).

---

## 2. How the Model Was Built — Data Pipeline & Sources

All input data is compiled reproducibly via **Snakemake** (`workflow/Snakefile` + `config/config.yaml`), which builds `data/processed/district_master_2024.parquet/.xlsx` (**3,393 districts × 171 columns**) and publishes trimmed web assets via `snakemake all publish_app_data --cores 4`.

### 2.1 Integrated Open Datasets

| Dataset | Source & Version | Coverage & Verified Figures | Role in Model |
|---|---|---|---|
| **CBS KWB 2024** | CBS Open Data OData (`85984NED`) | **3,393 districts**; 8.37M households; urbanity (`1–5`); gross residential delivery (`20.915 TWh` mapped); PV penetration % & avg feed-in (kWh); `avg_natural_gas_m3` (**98.2%** coverage), `dwellings_natural_gas_pct` (**90.5%**), `dwellings_district_heating_pct` (**10.8%**) | Household counts, residential baseline demand & PV feed-in, and gas/heating shares for heat pumps |
| **PDOK Wijken 2024** | PDOK Atom (`wijkenbuurten/2024`) | 3,393 polygons (simplified at `25 m` tolerance to `7.40 MB` GeoJSON for web rendering) | Spatial join keys & interactive choropleth map |
| **5-DSO MV/LV Substations** | Liander ArcGIS (`FeatureServer/642`), Enexis WFS (`asm_e_lv_station`), Stedin ZIPs (main + Zeeland), Coteq (`2026_01`), Westland Infra (`2026_08`) | **100,240 raw** stations → **92,107 estimated public** (`Liander`: 36,097→32,447; `Enexis`: 38,266 native public [`Netstation` 37,005 + `Klantstation met medegebruik` 1,261]; `Stedin`: 24,110→20,381; `Coteq`: 438→350; `Westland Infra`: 1,329→663). Joined within polygon + 100 m fallback | Denominator `S` (public MV/LV transformer stations per district); `Rendo` (~1% NL) lacks open GIS |
| **BIJ12 IBIS 2024 & CBS BBG 2017** | `IBIS-2024.zip` & PDOK OGC API `bbg2017` (`categorie = 'Glastuinbouw'`) | **3,912 industrial estates** (`1,078.1 km2`) + **2,380 greenhouse polygons** (`157.7 km2`) | Tags & excludes **8,133** likely private MV stations for non-Enexis DSOs (`7,374` IBIS + `759` additional greenhouse, stabilizing Westland Infra `hh/st` from 54.8 to 93.1) |
| **5-DSO Kleinverbruik (KV) 2026 & CBS PC6** | Liander, Enexis, Stedin, Coteq, Westland Infra 2026 KV CSVs + CBS PC6-to-buurt (`2024`) & PC6 geo (`2025`) | **33.161 TWh** gross KV across **9,035,357 connections**; **15,493 non-Enexis PC6s** (`14,659` IBIS + `838` BBG GH) excluded (`1.381 TWh`, 4.2%) → **31.780 TWh** public-scope KV | Computes small-business non-residential KV load per district aligned with IBIS + greenhouse station filtering |
| **Capaciteitskaart v2** | Netbeheer NL ArcGIS (`Capaciteitskaart_elektriciteitsnet_v2_afname`) | **1,086 valid feeder polygons** joined to **3,393 / 3,393** districts (median dominant share `92.5%`) | Published DSO HV/MV import (`cap_afname_code`) & feed-in (`cap_opwek_code`) congestion codes and MW queues |
| **ElaadNL Mobility Outlook** | `outlook_mobiliteit_volledige_dataset_2026-10-16.csv` (`car_bev`) | **5 years** (`2025, 2026, 2030, 2035, 2040`) × **3 scenarios** (`laag, midden, hoog`) for `elec_MWh_thuis`, `elec_MWh_publiek`, `laadpunten_thuis`, `laadpunten_publiek`, `n_ev` | Spatially resolved EV charging demand and bidirectional charger counts (home & public AC) |
| **NEDU / Energiedatawijzer 2027** | `Standaardprofielen elektriciteit 2027 versie 1.00.csv` | Trimmed to **35,040 quarter-hour steps** for profiles `E1A, E1B, E1C` (`AZI_A`, `AMI_A`, `AMI_I`) and `E2A, E2B` | Normalized 15-min load & solar feed-in shapes (`sum = 1.0` per annual column) |

### 2.2 Non-Residential Small-Business KV Residual (`kv_nonres_kwh`)

All 5 DSO KV datasets and CBS KWB 2024 report **gross delivery (*bruto afname*)**, not net of solar export (`SJI` is tracked separately and never subtracted from `SJA`/`SJV`). To prevent double-counting households or public chargers and align numerator and denominator:

1. Non-Enexis PC6 postcodes inside IBIS 2024 industrial estates or CBS BBG 2017 *Glastuinbouw* greenhouses (`15,493` PC6s) are excluded from DSO KV totals (`1.381 TWh` removed).
2. The remaining public-scope KV delivery (`31.780 TWh`) is decomposed per district as:
   $$\text{kv\_nonres\_kwh} = \max\Big(0,\; \text{dso\_kv\_public\_scope\_kwh} - \text{cbs\_residential\_kwh} - \text{baseline\_public\_ev\_kwh}\Big)$$
   where `cbs_residential_kwh = households_total * avg_electricity_delivery_kwh` (`20.915 TWh`, 65.8%) and `baseline_public_ev_kwh` is ElaadNL `2026 midden` public charging (`1.171 TWh`, 3.7%).
3. Nationally, `kv_nonres_kwh` totals **9.768 TWh** (30.7% of public-scope KV; 50 of 3,386 districts with KV data clamp cleanly to `0`).

### 2.3 District QA & Reliability Classification

Each district receives an explicit reliability tier in `build_district_master.py` (tunable via `config/config.yaml` and `config/district_overrides.csv`):

- **`OK` — 3,091 districts (91.1% of districts, 96.5% of households = 8,083,665 hh, 88,370 public stations):** Complete CBS/DSO data with `10 <= hh/station <= 400`.
- **`SUSPECT` — 220 districts (6.5% of districts, 3.3% of households = 273,960 hh, 3,552 stations):** Extreme `hh/station` ratios (`<10` in 165 sparse/semi-industrial districts; `>400` in 47 ultra-dense inner-city districts where multi-transformer rooms occur) or partial **Rendo** territory gaps (`Steenwijk`, `Hoogeveen De Weide`). **Excluded by default** via Section 2 (`Exclude SUSPECT districts`).
- **`EXCLUDE` — 82 districts (2.4% of districts, 0.2% of households = 16,525 hh):** Water districts, `<10` households, industrial/greenhouse-only districts with `0` public substations post-filtering, missing CBS electricity figures, or full **Rendo** open-data gaps. Always omitted from simulation.

---

## 3. Mathematical & Physical Engine

For every eligible district with $N$ households and $S$ public substations, mean households per station is $n_0 = N / S$. Quarter-hourly energy fractions are multiplied by $4$ to convert $\text{kWh per 15 min}$ into instantaneous 15-min mean power ($\text{kW}$).

### 3.1 Baseline Per-Household Mean Load $\mu_0(t)$

1. **De-embedding baseline home EV from CBS 2024 consumption:** CBS 2024 average electricity delivery already contains early behind-the-meter home EV charging. To avoid double-counting when adding future ElaadNL EV growth, the app subtracts the `2025_midden` home EV energy per household (capped at 50% of CBS `C`) before applying the residential consumption multiplier:
   $$C = \max\!\left(0,\; C_{\text{CBS}} - \min\!\left(0.5\,C_{\text{CBS}},\; \frac{1000\,E_{\text{thuis},2025,\text{midden}}}{N}\right)\right) \cdot m_{\text{cons}}$$
2. **PV vs. non-PV split:** Using district PV share $p$ (or fallback $\min(1, F_{\text{CBS}} / F_{\text{fallback}})$ if CBS PV% is missing), annual non-EV household delivery $C$ splits into non-PV homes $C_{\text{np}}$ and PV homes $C_{\text{pv}} = r_{\text{pv}}\,C_{\text{np}}$ preserving $C = (1-p)C_{\text{np}} + p\,C_{\text{pv}}$, while PV feed-in per PV home is $F_{\text{pv}} = (F_{\text{CBS}} \cdot m_{\text{pv}}) / p$.
3. **Total pre-flexibility per-household mean power (kW) at step $t$:**
   $$\mu_{\text{home}}(t) = m_c(t) + m_{\text{hp}}(t) + m_{\text{ev}}(t) - m_{\text{pv}}(t)$$
   $$\mu_0(t) = \mu_{\text{home}}(t) + m_{\text{ev,pub}}(t) + m_{\text{kv}}(t)$$
   where:
   - $m_c(t) = 4\big[(1-p)C_{\text{np}}\,c_0(t) + p\,C_{\text{pv}}\,c_1(t)\big]$ (NEDU `AZI_A` & `AMI_A`, normalized to sum $1.0$),
   - $m_{\text{pv}}(t) = 4\,p\,F_{\text{pv}}\,i_1(t)$ (NEDU `AMI_I`, normalized to sum $1.0$),
   - $m_{\text{ev}}(t) = 4\left(\frac{1000\,E_{\text{thuis}}}{N} \cdot m_{\text{ev}}\right) s_{\text{ev}}(t)$ (home charging shape),
   - $m_{\text{ev,pub}}(t) = 4\left(\frac{1000\,E_{\text{pub}}}{N} \cdot m_{\text{ev,pub}}\right) s_{\text{pub}}(t)$ (bimodal Dutch public AC daytime + evening shape),
   - $m_{\text{kv}}(t) = 4\left(\frac{\text{kv\_nonres\_kwh}}{N} \cdot m_{\text{kv}}\right) e_2(t)$ (NEDU `E2A` or `E2B`, normalized to sum $1.0$),
   - $m_{\text{hp}}(t)$ is the winter heat pump layer (Section 3.2).

### 3.2 Heat Pump & Cold-Snap Winter Stress Layer

Heat pump adoption applies only to the fraction of dwellings still on natural gas:
- `gasShare` = `dwellings_natural_gas_pct / 100` (or `max(0, 1 - elHeat/100 - dhPct/100)` when missing).
- `gasScale` = $\text{clamp}(\text{avg\_natural\_gas\_m3} / 1050,\; 0.3,\; 2.5)$, scaling thermal demand to local dwelling size and insulation relative to a $1{,}050\;\text{m}^3/\text{yr}$ reference home.
- Effective district HP adoption per household: $e_{\text{hp}} = (\text{gasShare} \cdot f_{\text{hp}}) \cdot \text{gasScale}$.
- Reference all-electric annual thermal electricity baseline: $\text{baseAvgKw} = \frac{1050 \times 8.8 / 3.5}{8760} \approx 0.301\;\text{kW}$, modulated by a seasonal heating cosine (`d=15` winter peak), a 24-hour diurnal curve (`HP_DIURNAL`, peaking around 18:00), and a **5-day January cold snap** (`days 13–17`) with severity multiplier `coldMult`:
  - `avg` (Average winter, `0 C`): `coldMult = 1.60` → **1.36 kW** all-electric peak
  - `mod` (Cold week, `-5 C`, default): `coldMult = 2.82` → **2.39 kW** all-electric peak
  - `extreme` (1-in-20 yr design cold snap, `-10 C`): `coldMult = 4.00` → **3.39 kW** all-electric peak
- **Hybrid technology** caps electric power at **1.70 kW/dwelling** (representing gas boiler takeover below $\sim 0^\circ\text{C}$); **50/50 Mix** averages the all-electric and hybrid curves (`2.55 kW` extreme cold peak).

### 3.3 Coincidence, Diversity & Standard Deviation $\sigma(t)$

Assuming independent household deviations around $\mu(t)$, the per-household variance at quarter-hour $t$ combines six components:
$$\sigma(t) = \sqrt{k_c^2\,m_c(t)^2 + k_c^2\,m_{\text{kv}}(t)^2 + (0.35)^2\,m_{\text{hp}}(t)^2 + \max(0, P_{\text{ev}} m_{\text{ev}}(t) - m_{\text{ev}}(t)^2) + \max(0, 11\,m_{\text{ev,pub}}(t) - m_{\text{ev,pub}}(t)^2) + k_{\text{pv}}^2\,m_{\text{pv}}(t)^2}$$
- EV charging uses a Bernoulli two-state variance ($P_{\text{charger}} \cdot m - m^2$) with user-set `P_ev` (`7.4 kW`) for home chargers and `11 kW` for public AC poles.
- Heat pumps use `CV = 0.35` (`0.35^2 = 0.1225`) to reflect high weather-driven coincidence during cold snaps.
- At a station serving $n$ households, the statistical peak load (import) and reverse feed-in (export) at confidence level $z$ are:
  $$L_{\text{imp}}(n,t) = n\,\mu(t) + z\,\sqrt{n}\,\sigma(t), \qquad L_{\text{exp}}(n,t) = -n\,\mu(t) + z\,\sqrt{n}\,\sigma(t)$$

### 3.4 V2H & V2G Water-Filling Flexibility Dispatch & Rebound

1. **Eligible Chargers per Household:**
   - Home EVs: $f_{\text{ev}} = (\text{laadpunten\_thuis} / N) \cdot m_{\text{ev}}$, split into $f_{\text{V2H}}$ and $f_{\text{V2G}}$ (if `% V2H + % V2G > 100%`, both are proportionally normalized to sum to 100%). Power limit = `pbi` (default `7.4 kW`).
   - Public AC CPs: $f_{\text{V2G,pub}} = (\text{laadpunten\_publiek}_{\text{eff}} / N) \cdot (\%\,\text{Pub V2G})$, with power limit **11 kW**.
2. **Power & Daily Energy Bounds:**
   - **Evening window (`17:00–22:00`, steps `68–87`):** V2H can only offset the owner's own home import `max(0, muHome)`, bounded by $f_{\text{V2H}} \cdot a_{\text{eve}} \cdot P_{\text{bi}}$. Home V2G and Public AC V2G can additionally export across neighbors on the same transformer up to $f_{\text{V2G}} \cdot a_{\text{eve}} \cdot P_{\text{bi}} + f_{\text{V2G,pub}} \cdot a_{\text{eve}} \cdot 11$, never exceeding total district net import $\mu_0(t)$.
   - **Midday PV soak window (`10:00–16:00`, steps `40–63`):** Mirrors the same V2H (own PV) and V2G (neighbor PV) power caps using midday availability $a_{\text{day}}$ whenever $\mu_0(t) < 0$.
   - **Daily Reserve Cap:** Total evening discharge energy cannot exceed $(f_{\text{V2H}} + f_{\text{V2G}} + f_{\text{V2G,pub}}) \cdot a_{\text{eve}} \cdot E_{\text{res}}$ (analogously with $a_{\text{day}}$ for midday soak).
3. **Water-Filling Peak Shaving (`dispatchWindow`):** Rather than draining the daily battery reserve greedily at 17:00, a binary-search water-filling solver finds the lowest flat target load level across the `17:00–22:00` (and `10:00–16:00`) window within the daily energy cap, **shaving the highest quarter-hour peaks first**.
4. **Overnight Rebound (`reb_mode`):** Evening discharged energy $E_{\text{dis,prev day}}$ recharges divided by round-trip efficiency $\eta$ across the selected overnight window:
   - `Spread 00–06h (6 h)` (default, steps `0–23`): $\Delta\mu_{\text{reb}} = (E_{\text{dis,prev day}} / \eta) / 6.0$
   - `Off-peak block 01–04h (3 h)` (steps `4–15`): $\Delta\mu_{\text{reb}} = (E_{\text{dis,prev day}} / \eta) / 3.0$
   - `Tariff cliff 00–02h (2 h)` (steps `0–7`): $\Delta\mu_{\text{reb}} = (E_{\text{dis,prev day}} / \eta) / 2.0$
   *(Standard deviation $\sigma(t)$ is conservatively held at baseline values under V2H/V2G.)*

### 3.5 Transformer Fleet Sizing, Urban Dual-Rooms & EN 50160 Voltage Proxy

Transformers are modeled in four standard Dutch kVA classes: **160, 250, 400, and 630 kVA**, with rated active power $\text{rate} = \text{kVA} \cdot \cos\phi$ and allowable threshold $\text{cap} = \text{rate} \cdot \text{limit}$.

- **Archetype-Calibrated NL Fleet (default):** Rural (`urbanity 4–5`) **25 / 45 / 25 / 5%**, Suburban (`urbanity 3`) **5 / 30 / 45 / 20%**, Urban (`urbanity 1–2`) **0 / 10 / 40 / 50%**.
- **Optional Urban `2x630 kVA` Multi-Transformer Rooms (`dual630`):** When checked, dense urban districts (`urb <= 2` and `>350 hh/st`) upgrade their `630 kVA` class to `1,260 kVA` (`2 × 630`), reflecting multi-transformer vaults in historic inner cities.
- **Assignment Mode (`rank` default) & Heterogeneity (`overN`):** Within each archetype (or nationally in custom mode), districts sorted by $n_0 = \text{hh/station}$ receive larger classes first, integrated across **41 lognormal quantiles** (`CV = 0.30` default).
- **LV Feeder Voltage-Rise / Drop Proxy (EN 50160: 207–253 V):** Evaluates stylized three-phase radial voltage deviation from tap voltage $V_{\text{tap}}$ (`235 V` default) scaled by feeder length multiplier `flen`:
  $$v_{\text{per kW}} = \frac{230 \cdot r \cdot L \cdot f_{\text{asym}}}{320 \cdot K_{\text{feeders}}} \cdot m_{\text{flen}}$$
  with archetypes Urban (`L=0.18 km, r=0.21, K=8.0, asym=1.5` → `0.0051 V/kW`), Suburban (`L=0.45, r=0.30, K=4.5, asym=2.2` → `0.0474 V/kW`), and Rural (`L=0.65, r=0.38, K=3.5, asym=2.5` → `0.1268 V/kW`). Station voltage violation counts (`>253 V` export rise and `<207 V` import drop) are integrated across the same 41 lognormal quantiles.

---

## 4. Complete Settings Reference (Sidebar Sections 1–7)

### Section 1 — Data Inputs

| Setting | Default | What It Controls |
|---|---|---|
| **District Master (`.xlsx`)** | Auto-loaded (`district_master_2024.xlsx`) | Drop a custom or rebuilt district workbook (reads the `districts` sheet). |
| **NEDU 2027 Profiles (`.csv` / `.xlsx`)** | Auto-loaded (`nedu_2027_e1_e2.csv`) | Quarter-hourly reference profiles (`E1A–E1C`, `E2A–E2B`, or legacy NEDU XLSX). |
| **NEDU category** | `E1A` | Switches residential load/PV profile between `E1A` (standard single-tariff), `E1B` (day/night tariff), and `E1C` (evening-shifted). All are normalized to unit annual sum (`1.0`). |
| **District Map (`.geojson` / `.zip`)** | Auto-loaded (`pdok_wijken_2024_simple.geojson`) | Polygon geometry file (GeoJSON or zipped Shapefile; auto-transforms RD New EPSG:28992 to WGS84). |
| **Map code field** | Auto-detected (`wk_code` / `district_code`) | Property field linking map polygons to `district_code`. |

### Section 2 — Scenario & Scope

| Setting | Default | What It Controls |
|---|---|---|
| **ElaadNL EV year** | `2026` (`2025, 2026, 2030, 2035, 2040`) | Selects ElaadNL home & public EV energy and charge-point columns (and auto-updates HP % if synced). |
| **ElaadNL scenario** | `midden` (`laag, midden, hoog`) | Selects ElaadNL growth trajectory (and auto-updates HP % if synced). |
| **DSO territory** | `ALL` | Filters simulation and KPIs to one DSO (`Enexis`, `Liander`, `Stedin`, `Coteq`, `Westland Infra`, or shared border labels). |
| **Exclude SUSPECT districts** | **Checked** | Excludes the 220 `SUSPECT` districts (`<10` or `>400` hh/st and partial Rendo gaps). Uncheck to inspect them. |
| **Max hh/station filter** | Empty (no limit) | Optional upper threshold on `hh/station` for sensitivity filtering. |

### Section 3 — V2H & V2G Flexibility

| Setting | Default (Range) | What It Controls |
|---|---|---|
| **V2H adoption (% of home EVs)** | `0%` (`0–100%`) | Share of home chargers doing behind-the-meter self-peak shaving / own-PV soaking. |
| **V2G adoption (% of home EVs)** | `0%` (`0–100%`) | Share of home chargers sharing flexibility across neighbors on the same transformer. *(V2H + V2G > 100% auto-normalizes to 100%.)* |
| **Public AC V2G (% of public CPs)** | `0%` (`0–100%`) | Share of public AC charge points (`laadpunten_publiek`, **11 kW**) providing transformer-shared V2G. |
| **Evening plug-in availability (17–22h)** | `65%` (`0–100%`) | Coincidence factor for EVs plugged in during the 17:00–22:00 discharge window (scales both power and reserve). |
| **Midday plug-in availability (10–16h)** | `35%` (`0–100%`) | Coincidence factor for EVs plugged in during the 10:00–16:00 PV soaking window. |
| **Bidirectional power (kW)** | `7.4 kW` (`1–22 kW`) | Per-charger bidirectional kW cap for home EVs (public AC V2G is fixed at `11 kW`). |
| **Usable daily reserve (kWh/EV)** | `15 kWh` (`2–60 kWh`) | Max daily discharge (and midday soak) energy per available participating EV. |
| **Round-trip efficiency ($\eta$)** | `88%` (`75–98%`) | Inverter/battery round-trip efficiency; scales overnight recharge (`E_dis / eta`). |
| **Overnight recharge profile** | `Spread 00–06h (6 h)` | Concentrates overnight EV recharge into `00–06h` (6 h), `01–04h` (3 h), or `00–02h` (2 h cliff). |

### Section 4 — Transformer Fleet & Limits

| Setting | Default (Range) | What It Controls |
|---|---|---|
| **Fleet rating mix** | `Archetype-calibrated NL fleet` | `Archetype` uses Rural `25/45/25/5%`, Suburban `5/30/45/20%`, Urban `0/10/40/50%` (`160/250/400/630 kVA`). `Custom` unlocks manual national weights below. |
| **160 / 250 / 400 / 630 kVA share weights** | Disabled in Archetype mode (`10 / 25 / 35 / 30` in Custom) | Relative fleet shares (auto-normalized to 100%) when `Custom uniform weights` is selected. |
| **Assignment mode** | `Rank by hh/station` | `Rank` assigns larger transformers to higher `hh/station` districts; `Uniform mix` gives all districts identical shares. |
| **Power factor ($\cos\phi$)** | `0.95` (`0.80–1.00`) | Converts apparent `kVA` rating to active `kW` limit. |
| **Loading threshold (% of rating)** | `80%` (`50–130%`) | Continuous planning threshold for overload counts and excess MW (while `Critical >100%` is always tracked at 100% of `kVA * cos_phi`). |
| **Allow 2x630 kVA urban rooms (>350 hh/st)** | Unchecked | Upgrades `630 kVA` stations to `1,260 kVA` in dense urban districts (`urb <= 2`, `>350 hh/st`). |
| **LV feeder voltage check (207–253 V)** | **Checked** | Evaluates EN 50160 radial voltage violations (`>253 V` / `<207 V`) & displays the 6th KPI card. |
| **Transformer tap voltage** | `235 V` (`230–240 V`) | No-load LV busbar voltage; higher tap trades PV `>253 V` headroom for winter `<207 V` margin. |
| **Feeder length scale $\times$** | `1.00` (`0.50–2.00`) | Multiplies archetype radial LV feeder impedance / length drop-or-rise sensitivity. |

### Section 5 — Demand, PV & EV Charging

| Setting | Default (Range) | What It Controls |
|---|---|---|
| **Household consumption $\times$** | `1.00` (`0.50–2.00`) | Multiplier on baseline non-EV residential electricity demand. |
| **PV feed-in $\times$** | `1.00` (`0.00–3.00`) | Multiplier on CBS rooftop PV feed-in volume. |
| **EV home charging $\times$** | `1.00` (`0.00–3.00`) | Multiplier on both ElaadNL home EV energy and home charge point count. |
| **Include public AC EV charging** | **Checked** | Toggles ElaadNL public AC charging (`elec_MWh_publiek`) load on/off; when unchecked, `Public AC EV charging x` no longer scales public CP V2G availability. |
| **Public AC EV charging $\times$** | `1.00` (`0.00–3.00`) | Multiplier on public AC EV charging demand (and public CP count when toggled on). |
| **Include small-business KV load** | **Checked** | Toggles `kv_nonres_kwh` residual load on/off. |
| **Small-business KV $\times$** | `1.00` (`0.00–2.00`) | Multiplier on small-business KV load. |
| **Small-business NEDU profile** | `E2A` (`E2A` / `E2B`) | Chooses NEDU `E2A` (standard business) or `E2B` (night/dual business) quarter-hour shape. |
| **PV homes grid use vs non-PV** | `1.00` (`0.50–1.30`) | Ratio $C_{\text{pv}} / C_{\text{np}}$ reflecting rebound or higher baseline use among PV households. |
| **Uncontrolled EV shape** | `Uncontrolled evening` | `evening` (peaks ~18–21h), `flat` (constant 24h), or `night` (concentrated 23–06h). *(Only shapes uncontrolled EV load; V2H/V2G dispatch windows remain fixed.)* |
| **Fallback PV feed-in (kWh)** | `2700 kWh` | Used to estimate PV dwelling share $p$ in districts missing CBS `dwellings_with_solar_pv`. |

### Section 6 — Heat Pumps & Cold-Snap Stress

| Setting | Default | What It Controls |
|---|---|---|
| **Sync HP adoption to year/scenario** | **Checked** | Automatically sets `% of gas homes` converted to heat pumps from `HP_PRESET`: `2025` (`0/0/2%`), `2026` (`2/3/5%`), `2030` (`15/22/30%`), `2035` (`30/45/60%`), `2040` (`50/70/85%`) for `laag / midden / hoog`. Manually moving the slider unchecks sync. |
| **Heat pump adoption (% of gas homes)** | `3%` (`0–100%`) | Share of a district's natural-gas dwellings electrified with heat pumps. |
| **Heat pump technology** | `50/50 Hybrid + All-electric` | `All-electric` (full winter cold peak), `Hybrid` (gas backup caps electric draw at `1.70 kW`), or `50/50` blend. |
| **Winter design severity** | `Cold week (-5 C)` | Severity of the 5-day January cold snap: `Average (0 C)` (~1.36 kW all-el), `Cold week (-5 C)` (~2.39 kW), `Design cold snap (-10 C)` (~3.39 kW). |

### Section 7 — Diversity & Dispersion

| Setting | Default (Range) | What It Controls |
|---|---|---|
| **Station size spread (CV)** | `0.30` (`0.00–1.00`) | Lognormal spread of households-per-station within a district across 41 quantiles (`0` = all stations equal mean `hh/st`). |
| **Peak severity $z$ ($\sigma$)** | `2.0` (`0.0–4.0`) | Standard deviations added above the mean load at each station (~97.7th percentile single-sided risk when `z = 2.0`). |
| **Household load CV ($k_c$)** | `1.00` (`0.00–1.50`) | Coefficient of variation applied to household and small-business KV demand. |
| **PV size CV ($k_{\text{pv}}$)** | `0.30` (`0.00–1.00`) | Coefficient of variation applied to PV feed-in. |
| **EV charger power ($P_{\text{ev}}$, kW)** | `7.4 kW` | Single-charger power used in the Bernoulli variance term for home EV charging (`public AC` variance is fixed at `11 kW`). |

---

## 5. Reference Verification Results & DSO Validation

Verified across **3,091 `OK` districts** (**8,083,665 households**, **88,370 public stations** after IBIS + BBG greenhouse filtering; `exclude SUSPECT = ON`, `Archetype NL fleet`, threshold = `80%`, `207–253 V` check ON):

| Scenario | Thermal >80% | Critical >100% | Voltage >253V / <207V | Excess Import | Relieved (Therm / Volt) |
|---|---:|---:|---:|---:|---:|
| **2026 `midden` DEFAULT (3% HP, `-5 C`)** | 180 (0.2%) | 18 (0.0%) | 326 (0.4%) `[120 / 286]` | 4.4 MW | 0 / 0 |
| **2026 `midden` 2x PV** | 387 (0.4%) | 47 (0.1%) | 4,136 (4.7%) `[4,110 / 285]` | 4.4 MW | 0 / 0 |
| `2026 2x PV` + **V2H 20% + Home 30% + Pub 50%** | 207 (0.2%) | 30 (0.0%) | 3,324 (3.8%) `[3,307 / 103]` | 1.7 MW | **181 / 812** |
| **2035 `midden` (45% HP `mix_50`, `-5 C`)** | 11,987 (13.6%) | 3,882 (4.4%) | 6,462 (7.3%) `[74 / 6,462]` | 741.7 MW | 0 / 0 |
| **2035 `midden` (45% HP `mix_50`, `-10 C`)** | 15,647 (17.7%) | 5,614 (6.4%) | 7,891 (8.9%) `[74 / 7,891]` | 1,075.7 MW | 0 / 0 |
| `2035 -10 C` + **V2H20+V2G30+Pub50 (`00–06h`)** | **7,110 (8.0%)** | **1,898 (2.1%)** | **4,006 (4.5%)** `[6 / 4,006]` | **399.1 MW** | **8,537 / 3,886** |
| `2035 -10 C` + **V2H20+V2G30+Pub50 (`00–02h cliff`)** | 8,160 (9.2%) | 2,389 (2.7%) | 4,751 (5.4%) `[6 / 4,751]` | 489.9 MW | 7,487 / 3,140 |

- **External Validation vs. Netbeheer NL Capaciteitskaart v2 (`3,091 / 3,091` `OK` districts):**
  - **Feed-in (`opwek` 0–3):** Monotonic agreement — `2026` mean peak feeder voltage increases from `237.0–237.4 V` (codes `0–1`) to `238.4 V` (`2`) and `238.9 V` (`3`), with Spearman rank correlation $\rho = 0.266$ (`cap_opwek_code`) and $\rho = 0.298$ (`wachtrij_invoeding_mw`, `n = 2,763`).
  - **Import (`afname` 0–3):** Congestion-free feeders (`code = 0`) show lower `2035` LV overload (`11.2%` vs. `14.1–14.2%` for codes `1–3`), while weak rank correlation ($\rho = 0.043$) reflects the physical boundary between HV/MV regional capacity constraints (large industrial/GV queues) and localized MV/LV distribution overload.
- **Dense Urban `2x630 kVA` Check (`exSus = OFF`):** Enabling `dual630` across the 46 dense urban `SUSPECT` districts (`>350 hh/st`, `451` stations) drops `2035 -5 C` overload rates from **79.9% (`360`)** to **11.5% (`52`)**.

---

## 6. Known Limitations & Modeling Caveats

1. **Stylized LV Feeder Proxy (vs. Full Topology Load-Flow):** The EN 50160 voltage check uses archetype radial feeder lengths and resistance rather than site-specific cable topology and phase-by-phase AC load flow.
2. **District (*Wijk*) Spatial Resolution:** Data is aggregated to 3,393 *wijken* (~2,500 households each). Intra-district clustering (all-electric new-build streets next to older apartments) is approximated via station-size `CV` rather than resolved at *buurt* (~14,000) level.
3. **Non-IBIS/BBG Private Substations & Rendo Coverage:** IBIS (`3,912` estates) and BBG (`2,380` greenhouses) remove most industrial/agricultural private stations, but standalone hospitals, large commercial buildings, or utility solar/wind MV stations remain in non-Enexis counts. **Rendo** (~1% of NL in Drenthe/Overijssel) publishes neither open substation GIS nor KV CSVs.
4. **Uniform / Stylized Rebound & Static Thermal Ratings:** Rebound profiles spread evenly inside `00–06h`, `01–04h`, or `00–02h`, and thermal limits use a static threshold rather than transient IEC 60076-7 oil thermal inertia.
5. **Conservative Stochastic Dispersion under V2H/V2G:** Flexibility dispatch shifts $\mu(t)$ via water-filling while keeping $\sigma(t)$ at baseline levels, slightly understating stochastic peak-smoothing benefits.
