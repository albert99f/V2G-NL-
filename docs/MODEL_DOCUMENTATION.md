# Dutch LV Grid Congestion & V2G/V2H Flexibility Model — Technical & User Documentation

**Live Web App:** https://albert99f.github.io/V2G-NL-/app/lv_grid_model_v4.html  
**Repository:** https://github.com/albert99f/V2G-NL- (`workflow/`, `config/config.yaml`, `app/lv_grid_model_v4.html`)

---

## 1. Overview & Quick Start

The **NL LV Grid & V2G/V2H Flexibility Model (`v4`)** is a national, bottom-up engineering model focused strictly on **Low-Voltage (LV) neighborhood grid congestion** across **3,393 CBS districts (*wijken*)**. In Dutch grids, each street-corner kiosk (*transformatorhuisje*) steps 10 kV Medium Voltage down to 230/400 V Low Voltage; the model refers to these units formally as **MV/LV transformers** and checks both their thermal `kVA` ratings and outgoing **LV feeder voltage limits (`207–253 V`)**. Running a full-year quarter-hourly simulation (**35,040 steps/year**, or 35,136 in leap years), it quantifies:

1. **Baseline & future LV congestion:** Both thermal transformer overloads (winter/evening *import* and midday solar *feed-in*) and EN 50160 cable voltage violations (`>253 V` solar rise / `<207 V` winter sag).
2. **Grid relief from smart charging, bidirectional EVs & storage:** Compares **V1G smart charging** (Home + Public AC *Netbewust Laden*, solar- & valley-aware), **V2H** (behind-the-meter home peak-shaving), **Home V2G** (transformer-shared neighbor support), **Public AC V2G** (11 kW street poles), and **Local BESS** (`kW/kWh` per station)—including **closed-loop nocturnal valley-filling (`00–06h`)** alongside uniform/cliff rebound profiles, a **24-hour energy-headroom feasibility check (`energyBlocked` / `24h E-Ratio %`)**, and the **Minimum-Sufficient Solution Classifier** map overlay (`0 No congestion` → `1 V1G` → `2 Home V2H/V2G` → `3 Public AC V2G` → `4 Local BESS` → `5 Grid upgrade req.`).

### Running the App

- **Zero-install browser mode:** Open the GitHub Pages link above. The app auto-fetches `district_master.xlsx`, `nedu_2027_e1_e2.csv`, and `pdok_wijken_2024_simple.geojson` from `app/data/`.
- **Local mode:** Run `python -m http.server 8000` inside `app/` and open `http://localhost:8000/lv_grid_model_v4.html`. *(Direct `file://` blocks `fetch()`; drop the three files manually into Section 1 instead.)*
- **Workspace Tour:** Left sidebar (`Sections 1–7`) adjusts inputs, scenario scope, flexibility (V1G/V2H/V2G/BESS), transformer fleet & voltage limits, demand/PV/EV, heat pumps, and diversity (incl. Empirical PC6 Station CV); top KPI cards show national totals and flexibility deltas; tabs switch between **Spatial Map** (thermal, voltage, Capaciteitskaart, and Minimum-Sufficient Solution overlays), **District Table**, **Breakdowns** (Urbanity / DSO / kVA Class / Solution Tier), **Methodology**, and the **District Inspector** (click any district for 24h peak curves and **Export Results CSV** `lv_grid_flex_results_v4.csv`).

---

## 2. How the Model Was Built — Data Pipeline & Sources

All inputs are compiled reproducibly via **Snakemake** (`workflow/Snakefile` + `config/config.yaml`), producing `data/processed/district_master_2024.parquet` + `district_master.xlsx` (**3,393 districts × 335 columns**, adding `station_cv_emp` and `pc6_res_count` and omitting `_2024` from the Excel name because it combines 2024 boundaries with 2026 grid/KV data and 2025–2050 EV and CBS/PBL district outlooks) and publishing web assets via `snakemake all publish_app_data --cores 4`.

### 2.1 Integrated Open Datasets & Substation Filtering (`Enexis` vs. `IBIS`/`BBG`)

Open DSO datasets contain two different `10 kV → 400 V` stations: **public neighborhood LV stations (*netstations*)** serving 50–150 homes, and **private MV customer stations (*klantstations*)** serving factories, warehouses, or commercial greenhouses with zero residential load. **Enexis** natively labels station ownership in its open GIS layer, so the pipeline retains public `Netstation` (`37,005`) and shared `Klantstation met medegebruik` (`1,261`) directly (`38,266` stations) without spatial masking. **Liander, Stedin, Coteq, and Westland Infra** publish unlabeled station points (`100,240` raw nationally); therefore, non-Enexis stations falling inside **BIJ12 IBIS 2024** industrial/business estates (`3,912` polygons) or **CBS BBG 2017** *Glastuinbouw* greenhouse complexes (`2,380` polygons) are excluded (`8,133` private stations removed → **`92,107` est. public** stations). For instance, removing Westland Infra's `666` industrial/greenhouse stations raises its median density from an artificially low `54.8` to **`93.1 hh/station`**, matching Liander (`81.6`) and Stedin (`80.0`). **PC6 proximity validation against Enexis ground truth:** across all `92,107` public-est stations, only `1.8%` of Liander and `2.1%` of Stedin stations sit `>300 m` from populated residential PC6s (`0.3%` Westland, `0.0%` Coteq)—lower than **Enexis's native public ground truth (`2.8%`)**, confirming IBIS+BBG filtering leaves no excess isolated private stations (while `57.6%` of zero-catchment stations sit at `0 m` inside a populated PC6 as twin/dense neighbors within `150 m`).

| Dataset | Source & Version | Coverage & Verified Figures | Role in Model |
|---|---|---|---|
| **CBS KWB 2024** | CBS Open Data OData (`85984NED`) | **3,393 districts**; 8.37M hh; urbanity (`1–5`); gross res. delivery (`20.915 TWh`); PV % & feed-in; `avg_natural_gas_m3` (**98.2%**), `dwellings_natural_gas_pct` (**90.5%**), `dwellings_district_heating_pct` (**10.8%**) | Households, residential demand & PV feed-in, and gas/heating mix for heat pumps |
| **PDOK Wijken 2024** | PDOK Atom (`wijkenbuurten/2024`) | 3,393 polygons (simplified at `25 m` to `7.40 MB` GeoJSON) | Spatial join keys & interactive choropleth map |
| **5-DSO Substations** | Liander ArcGIS, Enexis WFS, Stedin ZIPs, Coteq (`2026_01`), Westland (`2026_08`) | **100,240 raw** → **92,107 est. public** (`Liander`: 36,097→32,447; `Enexis`: 38,266 native; `Stedin`: 24,110→20,381; `Coteq`: 438→350; `Westland`: 1,329→663); `1.8–2.1%` `>300 m` vs. `2.8%` Enexis | Public LV transformer count `S` & PC6 catchment clusters (`Rendo`, ~1% NL, lacks open GIS) |
| **IBIS 2024 & BBG 2017** | `IBIS-2024.zip` & PDOK OGC `bbg2017` (`Glastuinbouw`) | **3,912 estates** (`1,078.1 km2`) + **2,380 greenhouses** (`157.7 km2`) | Excludes `8,133` non-Enexis private MV stations (`7,374` IBIS + `759` additional GH) |
| **5-DSO KV 2026 & PC6** | 5-DSO 2026 KV CSVs + CBS PC6 lookup (`2024`) & geo (`2025`) | **33.161 TWh** gross (`9.04M` conn.); **15,493 non-Enexis PC6s** (`14,659` IBIS + `838` GH) excluded (`1.381 TWh`) → **31.780 TWh** public KV; **405,934 populated PC6s** (`8.32M` hh) | Aligns KV energy numerator & calibrates empirical `station_cv_emp` |
| **Capaciteitskaart v2** | Netbeheer NL ArcGIS (`Capaciteitskaart_v2`) | **1,086 feeders** joined to **3,393 / 3,393** districts (median share `92.5%`) | Validation benchmark & map overlay only (does **not** alter LV calculations) |
| **ElaadNL & NEDU 2027** | `outlook_mobiliteit...2026-10-16.csv` (`car_bev`) & NEDU 2027 CSV | **7 yrs** (`2025–2050`) × **3 scen.** (`laag/midden/hoog`); **35,040 steps** (`E1A/B/C`, `E2A/B` normalized to `1.0`) | Home/public EV demand & CPs; 15-min residential, PV, and KV shapes |
| **PBL Startanalyse 2026 (`ASA26`)** | `dataportaal.pbl.nl` (`341` municipal ZIPs, *Vesta MAIS*) | **3,346 districts** (`7.88M` dwellings); `Laagste_Nationale_Kosten` (`LNK`: `2.61M` eWP, `3.18M` hWP, `0.52M` LT, `2.07M` MT) & `LN_0BCM` (`5.45M` eWP, `0.00M` hWP, `0.68M` LT, `2.26M` MT) | District 2050 heating conversion target & All-Electric/Hybrid mix across `laag/midden/hoog` |
| **CBS Outlooks (`85173NED`, `86030NED`, `85005NED`, `85523NED`, `81528NED`, `82117NED`)** | CBS Open Data OData (`2024–2050`, incl. 4 municipal mergers) | **342/342** municipalities matched; `85173NED` pop `MW00000` + 67% intervals (`MOG0067`/`MBG0067`), `86030NED` `pph`, `85005NED` `2024–2026` municipal PV, national HP/dwelling/services anchors | District `hh_low/mid/high`, dwelling-weighted base electricity, roof-capped PV (`21.0–36.0 GWp`), and services KV growth |

### 2.2 Non-Residential Small-Business KV Residual (`kv_nonres_kwh`) & District QA

Local shops, offices, and schools share neighborhood LV transformers alongside households via `<=3×80 A` *Kleinverbruik* (`KV`) meters. Because DSOs publish only total gross `KV` electricity (*bruto afname*, keeping solar feed-in `SJI` separate), we isolate small-business consumption by subtracting the two known public slices (after removing non-Enexis `PC6`s inside IBIS/greenhouses, `1.381 TWh`, to match station filtering):

$$\text{kv\_nonres\_kwh} = \max\Big(0,\; \text{dso\_kv\_public\_scope\_kwh} - \text{cbs\_residential\_kwh} - \text{baseline\_public\_ev\_kwh}\Big)$$

Nationally (`1 TWh = 10⁹ kWh`), public-scope `KV` (`31.780 TWh`) decomposes into CBS residential (`20.915 TWh`, 65.8%), ElaadNL `2026 midden` public EV (`1.171 TWh`, 3.7%), and small-business load (**9.768 TWh**, 30.7%; minor negative boundary/year residuals in 50 of 3,386 districts clamp cleanly to `0`). Districts are classified into **`OK`** (`3,091` districts, **96.5% hh = 8,083,665 hh**, `88,370` stations, `10 <= hh/st <= 400`), **`SUSPECT`** (`220` districts, `3.3% hh`, `<10` or `>400 hh/st` or partial Rendo gap—excluded by default), and **`EXCLUDE`** (`82` districts, `0.2% hh`, water/minimal hh/`0` public stations/full Rendo gap). *Capaciteitskaart v2* (`cap_afname_code`, `cap_opwek_code` 0–3) is included purely for validation and comparison—illustrating where upstream regional HV/MV congestion differs from local LV street bottlenecks.

### 2.3 2025–2050 District Outlooks & Scenario Bands (`laag / midden / hoog`)

To extend simulations through **2050** without applying uniform national growth to rural and urban streets alike, `build_district_outlooks.py` constructs district-specific trajectories across `2025–2050`:

- **Households (`hh_low_{yr}` / `hh_{yr}` / `hh_high_{yr}`):** Scales each district's 2024 households by its municipality's `85173NED` population ratio (`MW00000` central, `MOG0067`/`MBG0067` 67% bounds) and national `86030NED` persons-per-household ratio (`8.37M` in 2024 → `8.84M / 9.53M / 10.28M` in 2050, `-7.2% / +7.8%`), capturing faster urbanization (`+19.2%` urban vs. `+4.9%` rural by 2050).
- **Rooftop Solar PV (`pv_pct_{yr}`, `pv_feed_in_kwh_{yr}` + `_low`/`_high`):** Anchored to municipal CBS `85005NED` growth in `2025–2026`. For `2030–2050`, a 45-step roof-capped bisection solver allocates PV across each district's remaining roof headroom (`85%` single-family / `30%` multi-family ceilings for `laag`/`midden`; `90% / 38%` for `hoog`) to hit II3050-aligned national targets (`2050`: `21.0 / 28.5 / 36.0 GWp`; `52.8% / 61.0% / 66.1%` of homes; `4.5 / 4.9 / 5.3 kWp/inst`).
- **Heat Pumps & Heating Mix (`hp_gas_conv_pct_{yr}`, `hp_ae_share_{yr}` + `_low`/`_high`):** Combines S-curve rollout speed (`2035`: `32% / 50% / 68%`, `2050`: `82% / 98% / 100%` of target) with PBL Startanalyse 2026 district shares—`laag` retains Hybrid-heavy `LNK` (`2050`: `60.5%` gas conv, `55.0%` AE), `midden` transitions gradually (`72.3%` conv, `74.6%` AE), and `hoog` uses PBL's `LN_0BCM` zero-green-gas scenario (`73.7%` conv, `99.0%` AE).
- **Single-Scenario Central Trends & Static Layers:** Dwelling-type weighted base household electricity (`base_cons_mult_{yr}`, `1.070` urban vs. `1.096` rural in 2050) and small-business KV (`kv_nonres_kwh_{yr}`, `9.77 → 12.44 TWh`) keep a single central trajectory; MV/LV substations (`2026`), NEDU `2027` 15-min profiles, IBIS `2024`, and BBG `2017` remain static reference snapshots.

---

## 3. Mathematical & Physical Engine

For a district with $N$ households and $S$ public substations ($n_0 = N / S$), 15-minute energy shares are multiplied by **4** to convert $\text{kWh / 15 min}$ into instantaneous mean power ($\text{kW}$).

### 3.1 Per-Household Mean Load $\mu_0(t)$

CBS 2024 residential delivery ($C_{\text{CBS}}$) already includes early 2024 home EV charging. To prevent double-counting when adding future ElaadNL EV growth, the model first de-embeds `2025_midden` home EV energy using baseline households $N_0$ (capped at 50% of $C_{\text{CBS}}$) before scaling by scenario consumption `cons` and outlook `base_cons_mult_{yr}` (when outlooks are active, while future EV/KV energy divides by projected $N_{\text{yr}}$), and splits $C$ between non-PV ($C_{\text{np}}$) and PV homes ($C_{\text{pv}} = r_{\text{pv}}\,C_{\text{np}}$):

$$C = \max\!\left(0,\; C_{\text{CBS}} - \min\!\left(0.5\,C_{\text{CBS}},\; \frac{1000\,E_{\text{thuis},2025,\text{midden}}}{N_0}\right)\right) \cdot m_{\text{base},\text{yr}} \cdot m_{\text{cons}}$$

$$\mu_{\text{home}}(t) = m_c(t) + m_{\text{hp}}(t) + m_{\text{ev}}(t) - m_{\text{pv}}(t), \qquad \mu_0(t) = \mu_{\text{home}}(t) + m_{\text{ev,pub}}(t) + m_{\text{kv}}(t)$$

Tracking own-meter load $\mu_{\text{home}}$ separately from total transformer load $\mu_0$ (which adds public street poles $m_{\text{ev,pub}}$ and local shops $m_{\text{kv}}$) ensures behind-the-meter V2H only sees the house meter while V2G can serve the whole neighborhood transformer.

### 3.2 Heat Pump & Cold-Snap Winter Stress (`hpSeries`)

To avoid adding heat pumps onto already gas-free homes or sizing apartments like villas, adoption $f_{\text{hp}}$ (`Sync HP` reads district PBL `hp_gas_conv_pct_{yr}` when outlooks are active, or national `HP_PRESET` when OFF) multiplies only the CBS share still on gas boilers (`dwellings_natural_gas_pct`, excluding existing electric heating `dwellings_mainly_electric_heating` already embedded in CBS electricity and district heating), and scales thermal draw by relative gas consumption `clamp(avg_natural_gas_m3 / 1050, 0.3, 2.5)`. *(Note: CBS averages `avg_natural_gas_m3` over all dwellings including `0 m³` gas-free homes, slightly pulling intensity down in mixed districts.)* A seasonal cosine + diurnal curve + 5-day January cold snap (days 13–17) yields reference `1,050 m³/yr` all-electric peaks of **1.36 kW** (`avg`, 0°C, ×1.60), **2.39 kW** (`mod`, −5°C, ×2.82), and **3.39 kW** (`extreme`, −10°C, ×4.00); **Hybrid** units hand frost heating back to gas below ~0°C (capped at **1.70 kW**). The default **`PBL/CBS district outlook mix`** linearly blends All-Electric and Hybrid using each district's projected `hp_ae_share_{yr}`, alongside manual `All-electric`, `Hybrid`, and `50/50 Mix` overrides.

### 3.3 Coincidence, Diversity & Spread (`kc`, `kpv`, `z`, `Station CV`)

Simply multiplying the district average by $n$ households misses peak neighbor spikiness. **CV** (Coefficient of Variation) measures spread around the average; because independent fluctuations partially cancel across $n$ homes ($\propto \sqrt{n}$), per-household variance combines appliance diversity ($k_c = 1.00$), small-business KV ($k_c$), weather-coincident HP load ($\text{CV} = 0.35$), Bernoulli EV on/off draws ($P_{\text{ev}} = 7.4\text{ kW}$ home, $11\text{ kW}$ public), and PV roof spread ($k_{\text{pv}} = 0.30$):

$$\sigma(t) = \sqrt{k_c^2\,m_c^2 + k_c^2\,m_{\text{kv}}^2 + 0.1225\,m_{\text{hp}}^2 + \max(0, P_{\text{ev}} m_{\text{ev}} - m_{\text{ev}}^2) + \max(0, 11\,m_{\text{ev,pub}} - m_{\text{ev,pub}}^2) + k_{\text{pv}}^2\,m_{\text{pv}}^2}$$

Adding safety margin $z$ (`2.0 σ` default ≈ 97.7th-percentile coincidence) gives $L_{\text{imp/exp}}(n,t) = \pm n\,\mu(t) + z\,\sqrt{n}\,\sigma(t)$. Because transformers within a district vary around the mean `hh/station`, **Empirical PC6 `Station CV` (`station_cv_emp` in `[0.18, 0.45]`, default ON)** groups substations within `75 m` into twin clusters, assigns `405,934` populated PC6 centroids (`8.32M` hh, median `111 m`) to their nearest cluster, and damps/clips raw household spread via `clip(0.30 + 0.35 × (CV_raw − 0.736), 0.18, 0.45)` (`p50 = 0.300`; Urban median `0.240`, Suburban `0.258`, Rural `0.351`), integrating across **41 lognormal quantiles**. Unchecking `#emp_cv` reverts to the uniform slider (`0.30`). Optional **Coordinated EV $\sigma$ smoothing (`coord_sd`)** scales EV Bernoulli on/off variance by `1 − 0.70 × max(f_V1G, f_V2H + f_V2G)` (up to `70%` reduction when automated dispatch coordinates plug-in bursts), vs. conservative baseline $\sigma(t)$ when unchecked.

### 3.4 V1G, V2H/V2G & Local BESS Water-Filling, Valley-Fill Rebound & Solution Classifier

Within `runDayFlex()`, flexibility acts in a 3-stage daily cascade: **(A) V1G Smart Charging (no discharge)** defers participating Home (`#v1g`) and Public AC (`#v1g_pub`, *Netbewust Laden*) evening charging (`17:00–22:00`), absorbing midday PV surplus (`10:00–16:00`, weighted by plug-in availability) first and placing remaining deferred energy into the overnight valley without round-trip discharge losses. **(B) Bidirectional V2H & V2G (`dispatchWindow`)** uses a 30-step **water-filling** solver to shave the **highest remaining `17:00–22:00` import and `10:00–16:00` export peaks first**, bounded by availability ($a_{\text{eve}}, a_{\text{day}}$), bidirectional power ($P_{\text{bi}} = 7.4\text{ kW}$ home, $11\text{ kW}$ public), and daily reserve $E_{\text{res}}$. **(C) Local Neighborhood BESS (`#bess_kw`, `#bess_kwh` per station)** dispatches residual transformer-level peaks after EVs and recharges overnight at $\eta_{\text{BESS}} = 90\%$.

Evening discharged/deferred energy (with losses $E_{\text{dis}} / \eta$) recharges overnight via **closed-loop nocturnal valley-filling (`00–06h`, `valleyFillWindow`)**—filling the deepest post-midnight trough slots first so late-night heat-pump ramps are not pushed into new peaks—or via uniform **00–06h (6 h)**, **01–04h (3 h)**, or **00–02h (2 h tariff cliff)** blocks. A **24-hour energy-headroom check (`energyBlocked` / `24h E-Ratio %`)** flags districts where the coldest day's 24-hour mean net load exceeds continuous transformer active rating (`energyRatio > 1.0`, physically unsolvable by intra-day storage alone). The on-demand **5-Tier Minimum-Sufficient Solution Classifier (`#btn_classify`)** tests each district against thermal + EN 50160 voltage limits (`<0.5%` residual stations) in escalating order: **`0` No congestion** → **`1` V1G Smart Charging** (`70%` Home + `70%` Public AC, valley-fill) → **`2` + Home V2H/V2G** (`+25%` V2H + `45%` Home V2G) → **`3` + Public AC V2G** (`+60%` Street V2G) → **`4` + Local BESS** (`+100 kW / 250 kWh` per station) → **`5` Grid upgrade req.** (or 24h energy-blocked).

### 3.5 Transformer Fleet & EN 50160 LV Voltage Proxy (`207–253 V`)

- **Archetype Fleet (`160/250/400/630 kVA`):** Rural **25/45/25/5%**, Suburban **5/30/45/20%**, Urban **0/10/40/50%**, ranked by `hh/st` with active limit `kVA * cos(phi) * limit`. Optional `dual630` upgrades `630 kVA` to `1,260 kVA` (`2×630`) in dense urban rooms (`>350 hh/st`).
- **EN 50160 Voltage Limits (`230 V ± 10% = 207–253 V`):** Pushing PV power backward up long rural cables raises voltage above **253 V** (tripping solar inverters off even at <50% transformer `kVA`), while heavy winter demand sags below **207 V**. Because Dutch DSOs set transformer taps near **235 V** to guard winter minimums, summer PV has only **18 V** headroom vs. **28 V** downward. Radial sensitivity $v_{\text{per kW}} = \frac{230\,r\,L\,f_{\text{asym}}}{320\,K}\,m_{\text{flen}}$ gives Urban `0.0051`, Suburban `0.0474`, and Rural `0.1268 V/kW`, integrated over the same 41 quantiles.

---

## 4. Complete Settings Reference (Sidebar Sections 1–7)

| Section | Setting | Default (Range) | Physical & Model Effect |
|---|---|---|---|
| **1. Inputs & 2. Scope** | Data files / NEDU / Map field | Auto (`district_master.xlsx`, `E1A`, 2027 CSV) | Master workbook, NEDU `E1A/E1B/E1C` (unit sum), GeoJSON polygons. |
| | Outlook year / Master scen / DSO | `2026` / `midden` / `ALL` | Selects `2025–2050` year, master `laag/midden/hoog` bundle, and DSO filter. |
| | Customise scenarios per metric | Unchecked (`5` sub-selects) | Independently sets `laag/midden/hoog` for Home EVs, Public EVs, Solar PV, Heat Pumps, and Households (base elec. & KV stay central). |
| | Apply `2025–2050` district outlooks | **Checked** | Uses CBS/PBL HH, base elec., PV, HP, & KV projections (uncheck for 2024 static baseline). |
| | Exclude SUSPECT / Max `hh/st` | **Checked** / Empty | Omits `220` `SUSPECT` districts (`<10` or `>400 hh/st`, partial Rendo). |
| **3. Flexibility: V1G, V2H/V2G & BESS** | V1G Home / Public AC (`%`) | `0% / 0%` (`0–100%`) | Solar- & valley-aware smart charging (*Netbewust Laden*, no discharge). |
| | V2H / Home V2G / Public AC V2G | `0% / 0% / 0%` (`0–100%`) | Own-home V2H, neighbor V2G (`7.4 kW`), and public street V2G (`11 kW`). |
| | Evening / Midday plug-in | `65% / 35%` (`0–100%`) | Coincidence factors for `17–22h` shifting/discharge and `10–16h` PV soaking. |
| | Power / Reserve / Efficiency | `7.4 kW / 15 kWh / 88%` | Home kW cap (`1–22`), daily budget (`2–60 kWh`), and round-trip $\eta$. |
| | Overnight recharge & Coord. EV $\sigma$ | `Spread 00–06h` / Off | `Spread 00–06h`, `Valley-fill 00–06h`, `01–04h`, `00–02h cliff`; optional `coord_sd` (up to `−70%` EV var.). |
| | Local BESS (`kW / kWh`) & Solution Map | `0 kW / 0 kWh` per st | Neighborhood battery (`90%` $\eta$) + `Classify Solutions` map overlay button. |
| **4. Fleet & Voltage** | Fleet mix & `160–630` weights | `Archetype NL` (`rank`) | Urbanity-calibrated shares vs. custom weights; rank vs. uniform assign. |
| | `cos(phi)` / Thermal threshold | `0.95` / `80%` (`50–130%`) | Active power factor and planning limit (Critical fixed at `100%`). |
| | Allow `2×630 kVA` urban rooms | Unchecked | Upgrades `630 kVA` to `1,260 kVA` in urban districts `>350 hh/st`. |
| | LV voltage check / Tap / Length | **Checked** / `235 V` / `1.00×` | EN 50160 `207–253 V` check, tap (`230–240 V`), cable length (`0.5–2×`). |
| **5. Demand, PV, EV** | House / PV / Home EV mults | `1.00 / 1.00 / 1.00` | Multipliers on residential demand, PV feed-in, and home EV + CPs. |
| | Public AC EV & Small-bus KV | **Checked** `1.00×` / `E2A` | Toggles/scales public EV and `kv_nonres_kwh` (`E2A` vs. `E2B`). |
| | PV ratio / EV shape / Fallback | `1.00` / `evening` / `2700 kWh` | `C_pv/C_np` ratio, uncontrolled EV shape, fallback kWh for missing PV%. |
| **6. Heat Pumps** | Sync HP / `% of gas homes` | **Checked** / `3%` | Reads PBL `hp_gas_conv_pct` when outlooks are ON (or `HP_PRESET` when OFF); gas homes only. |
| | HP tech / Cold-snap severity | `PBL/CBS outlook mix` / `−5°C (Cold wk)` | `PBL/CBS outlook mix`, `All-electric`, `Hybrid` (max `1.70 kW`), or `50/50 Mix`; `0 / −5 / −10°C`. |
| **7. Diversity** | Empirical PC6 `Station CV` (`0.18–0.45`) | **Checked** (`0.30` manual) | 75m twin-smoothed PC6 spread; uncheck to use uniform slider. |
| | Peak severity `z` / `kc` / `kpv` / `Pev` | `2.0σ / 1.00 / 0.30 / 7.4 kW` | Peak σ margin, load & PV CVs, and home EV charger power. |

---

## 5. Reference Verification Results & DSO Validation

These benchmarks across **3,091 `OK` districts** (`88,370` public stations, `Archetype NL fleet`, `80%` limit, `207–253 V` check ON) use flat **`Station CV = 0.30`** for parity across legacy `2026–2035` (`outlooks OFF`, `8,083,665 hh`) and `2050` outlook runs (`outlooks ON`), with an added row showing **`Empirical PC6 CV` ON**:

| Scenario | Thermal >80% | Critical >100% | Voltage >253V / <207V | Excess Import | Relieved (Therm / Volt) |
|---|---:|---:|---:|---:|---:|
| **2026 `midden` DEFAULT (`outlooks OFF`, 3% HP, `−5°C`)** | 180 (0.2%) | 18 (0.0%) | 326 (0.4%) `[120 / 286]` | 4.4 MW | 0 / 0 |
| **2026 `midden` `2× PV` (`outlooks OFF`)** | 387 (0.4%) | 47 (0.1%) | **4,136 (4.7%)** `[4,110 / 285]` | 4.4 MW | 0 / 0 |
| `2026 2× PV` + **V2H 20% + Home 30% + Pub 50%** | 207 (0.2%) | 30 (0.0%) | **3,324 (3.8%)** `[3,307 / 103]` | 1.7 MW | **181 / 812** |
| **2035 `midden` (`outlooks OFF`, 45% HP `mix_50`, `−5°C`)** | 11,987 (13.6%) | 3,882 (4.4%) | 6,462 (7.3%) `[74 / 6,462]` | 741.7 MW | 0 / 0 |
| **2035 `midden` (`outlooks OFF`, 45% HP `mix_50`, `−10°C`)** | 15,647 (17.7%) | 5,614 (6.4%) | 7,891 (8.9%) `[74 / 7,891]` | 1,075.7 MW | 0 / 0 |
| `2035 −10°C` + **V2H20+V2G30+Pub50 (`00–06h`)** | **7,110 (8.0%)** | **1,898 (2.1%)** | **4,006 (4.5%)** `[6 / 4,006]` | **399.1 MW** | **8,537 / 3,886** |
| `2035 −10°C` + **V2H20+V2G30+Pub50 (`00–02h cliff`)** | 8,160 (9.2%) | 2,389 (2.7%) | 4,751 (5.4%) `[6 / 4,751]` | 489.9 MW | 7,487 / 3,140 |
| **2050 `laag` (`outlooks ON`, HH 8.51M, PV 21 GWp, LNK Hyb, `−5°C`)** | 36,257 (41.0%) | 18,691 (21.1%) | `[403 / 16,205]` | 3,741 MW | 0 / 0 |
| **2050 `midden` (`outlooks ON`, HH 9.17M, PV 28.5 GWp, PBL mix, `−5°C`)** | 47,979 (54.3%) | 28,939 (32.7%) | `[1,939 / 21,269]` | 6,253 MW | 0 / 0 |
| `2050 midden` (**`Empirical PC6 CV` ON**, `0.18–0.45`) | 48,267 (54.6%) | 28,993 (32.8%) | `[2,145 / 21,945]` | 6,421 MW | — |
| **2050 `hoog` (`outlooks ON`, HH 9.88M, PV 36 GWp, PBL 0-BCM, `−5°C`)** | 55,247 (62.5%) | 36,257 (41.0%) | `[5,497 / 24,896]` | 8,282 MW | 0 / 0 |
| `2050 midden` + **V1G 70/70% (`valley-fill`)** | 36,475 (41.3%) | 18,895 (21.4%) | `[281 / 16,257]` | 3,968 MW | 11,504 / −86% >253V |
| `2050 midden` + **Local BESS `100 kW / 250 kWh` (`valley-fill`)** | 35,274 (39.9%) | 17,843 (20.2%) | `[280 / 14,455]` | 3,489 MW | 12,705 / −86% >253V |
| `2050 midden` + **V2H20+V2G40+Pub50 (`00–06h`)** | 32,012 (36.2%) | 16,008 (18.1%) | `[312 / 14,359]` | 3,246 MW | 15,967 / −84% >253V |
| `2050 midden` + **V1G70/70 + V2H25 + V2G45 + Pub60 (`valley + coord σ`)** | **29,395 (33.3%)** | **14,358 (16.2%)** | `[172 / 13,262]` | **2,936 MW** | **18,584 / −91% >253V** |

- **Key Takeaways:** (1) Doubling `2026` PV causes almost no transformer overheating (`0.4%`), yet triggers **`4,110` rural `>253 V` cable violations**—and midday V2G/V2H rescues **`812`** stations. (2) Under a `-10°C` `2035` evening, V2H + Home + Street V2G cuts thermal overloads by **55% (`15,647 → 7,110`)** and halves `<207 V` sags (`7,891 → 4,006`), whereas compressing recharge into a `00–02h` tariff cliff adds back **`+1,050`** overloads. (3) **Capaciteitskaart v2 (`3,091 / 3,091` `OK` districts):** `2026` peak voltage rises monotonically across official feed-in congestion codes `0–3` ($\rho = 0.266$ on `cap_opwek_code`, $\rho = 0.298$ on `wachtrij_invoeding_mw`). (4) Enabling `dual630` across the 46 dense urban `SUSPECT` districts (`>350 hh/st`) drops `2035 −5°C` overloads from **79.9% (`360`)** to **11.5% (`52`)**. (5) **2050 Solution Classifier & Empirical PC6 CV (`2050 midden`):** `198` districts (`6,418` st, `7.3%`) stay congestion-free, **V1G alone** resolves `308` districts (`9,116` st, `10.3%`, cutting `>253 V` by `86%`), **Home + Street V2G** resolves another `75` districts (`2,076` st, `2.3%`), and `2,510` districts (`70,760` st, `80.1%`—incl. `195` districts / `4,015` st where 24h cold-day energy exceeds continuous transformer capacity) require transformer/cable reinforcement. Switching on Empirical PC6 CV shifts `2026` overloads from uniform urban assumptions toward heterogeneous rural villages (`24 → 70` stations) while lowering uniform-grid urban count (`109 → 80`).

---

## 6. Known Limitations & Modeling Caveats

1. **Stylized Radial Feeder, Balanced 3-Phase & Fixed-Tap Assumption:** Evaluates archetype balanced radial impedance rather than site-specific DSO LV cable GIS topology, single-phase load/PV phase unbalance (neutral-shift overvoltage on the heaviest phase), on-load tap changers (OLTC), or inverter `Q(U)` / `P(U)` Volt-Var/Volt-Watt curtailment.
2. **Intra-District Adoption Homogeneity & Fixed 2026 Substation Count (`S`):** Although `Station CV` is now empirically calibrated from PC6 customer catchments (`0.18–0.45`), district PV%, EV%, and HP shares still apply uniformly across stations within a *wijk* (missing sub-*wijk* socio-economic clustering), and `S` stays frozen at 2026 counts even in high-growth urbanization districts where new housing estates will include new greenfield substations.
3. **Static `kVA` Threshold vs. Transient `IEC 60076-7` Thermal Inertia & Archetype Nameplates:** Checks static `%` of archetype `160–630 kVA` shares rather than DSO-published per-station nameplate `kVA` or top-oil/hot-spot thermal time constants ($\tau \approx 2.5\text{–}4\text{ h}$, where brief spikes cause less heating than multi-hour EV+HP plateaus).
4. **Single Profile Year & Synthetic 5-Day Cosine Cold Snap:** Uses NEDU 2027 standard profiles and a stylized January cold-snap multiplier rather than multi-year historical KNMI *Dunkelflaute* weather series (simultaneous multi-day freezing temperatures driving dynamic `COP(T)` and near-zero solar/wind).
5. **Rendo Coverage Gap (~1% NL) & Residual Non-IBIS Commercial Stations:** Rendo lacks open substation GIS/KV feeds; standalone non-IBIS commercial MV stations are `<2.2%` nationally (`1.8–2.1%` `>300 m` from homes in Liander/Stedin vs. `2.8%` in Enexis's native public layer).
