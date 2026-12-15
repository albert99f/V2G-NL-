# Dutch LV Grid Congestion & V2G/V2H Flexibility Model — Technical & User Documentation

**Live Web App:** https://albert99f.github.io/V2G-NL-/app/lv_grid_model_v4.html  
**Repository:** https://github.com/albert99f/V2G-NL- (`workflow/`, `config/config.yaml`, `app/lv_grid_model_v4.html`)

---

## 1. Overview & Quick Start

The **NL LV Grid & V2G/V2H Flexibility Model (`v4`)** is a national, bottom-up engineering model focused strictly on **Low-Voltage (LV) neighborhood grid congestion** across **3,393 CBS districts (*wijken*)**. In Dutch grids, each street-corner kiosk (*transformatorhuisje*) steps 10 kV Medium Voltage down to 230/400 V Low Voltage; the model refers to these units formally as **MV/LV transformers** and checks both their thermal `kVA` ratings and outgoing **LV feeder voltage limits (`207–253 V`)**. Running a full-year quarter-hourly simulation (**35,040 steps/year**, or 35,136 in leap years), it quantifies:

1. **Baseline & future LV congestion:** Both thermal transformer overloads (winter/evening *import* and midday solar *feed-in*) and EN 50160 cable voltage violations (`>253 V` solar rise / `<207 V` winter sag).
2. **Grid relief from bidirectional EV charging:** Compares **V2H** (behind-the-meter home peak-shaving), **Home V2G** (transformer-shared neighbor support), and **Public AC V2G** (11 kW street poles), including **overnight recharge rebound (`00–06h`, `01–04h`, or `00–02h cliff`)** and round-trip losses.

### Running the App

- **Zero-install browser mode:** Open the GitHub Pages link above. The app auto-fetches `district_master.xlsx`, `nedu_2027_e1_e2.csv`, and `pdok_wijken_2024_simple.geojson` from `app/data/`.
- **Local mode:** Run `python -m http.server 8000` inside `app/` and open `http://localhost:8000/lv_grid_model_v4.html`. *(Direct `file://` blocks `fetch()`; drop the three files manually into Section 1 instead.)*
- **Workspace Tour:** Left sidebar (`Sections 1–7`) adjusts inputs, scenario scope, flexibility, transformer fleet & voltage limits, demand/PV/EV, heat pumps, and diversity; top KPI cards show national totals and V2G/V2H deltas; tabs switch between **Spatial Map** (with thermal, voltage, and Capaciteitskaart overlays), **District Table**, **Breakdowns** (Urbanity / DSO / kVA Class), **Methodology**, and the **District Inspector** (click any district for 24h peak curves and **Export Results CSV** `lv_grid_flex_results_v4.csv`).

---

## 2. How the Model Was Built — Data Pipeline & Sources

All inputs are compiled reproducibly via **Snakemake** (`workflow/Snakefile` + `config/config.yaml`), producing `data/processed/district_master_2024.parquet` + `district_master.xlsx` (**3,393 districts × 171 columns**, omitting `_2024` from the Excel name because it combines 2024 boundaries with 2026 grid/KV data and 2025–2040 EV scenarios) and publishing web assets via `snakemake all publish_app_data --cores 4`.

### 2.1 Integrated Open Datasets & Substation Filtering (`Enexis` vs. `IBIS`/`BBG`)

Open DSO datasets contain two different `10 kV → 400 V` stations: **public neighborhood LV stations (*netstations*)** serving 50–150 homes, and **private MV customer stations (*klantstations*)** serving factories, warehouses, or commercial greenhouses with zero residential load. **Enexis** natively labels station ownership in its open GIS layer, so the pipeline retains public `Netstation` (`37,005`) and shared `Klantstation met medegebruik` (`1,261`) directly (`38,266` stations) without spatial masking. **Liander, Stedin, Coteq, and Westland Infra** publish unlabeled station points (`100,240` raw nationally); therefore, non-Enexis stations falling inside **BIJ12 IBIS 2024** industrial/business estates (`3,912` polygons) or **CBS BBG 2017** *Glastuinbouw* greenhouse complexes (`2,380` polygons) are excluded (`8,133` private stations removed → **`92,107` est. public** stations). For instance, removing Westland Infra's `666` industrial/greenhouse stations raises its median density from an artificially low `54.8` to **`93.1 hh/station`**, matching Liander (`81.6`) and Stedin (`80.0`).

| Dataset | Source & Version | Coverage & Verified Figures | Role in Model |
|---|---|---|---|
| **CBS KWB 2024** | CBS Open Data OData (`85984NED`) | **3,393 districts**; 8.37M hh; urbanity (`1–5`); gross res. delivery (`20.915 TWh`); PV % & feed-in; `avg_natural_gas_m3` (**98.2%**), `dwellings_natural_gas_pct` (**90.5%**), `dwellings_district_heating_pct` (**10.8%**) | Households, residential demand & PV feed-in, and gas/heating mix for heat pumps |
| **PDOK Wijken 2024** | PDOK Atom (`wijkenbuurten/2024`) | 3,393 polygons (simplified at `25 m` to `7.40 MB` GeoJSON) | Spatial join keys & interactive choropleth map |
| **5-DSO Substations** | Liander ArcGIS, Enexis WFS, Stedin ZIPs, Coteq (`2026_01`), Westland (`2026_08`) | **100,240 raw** → **92,107 est. public** (`Liander`: 36,097→32,447; `Enexis`: 38,266 native; `Stedin`: 24,110→20,381; `Coteq`: 438→350; `Westland`: 1,329→663); 100 m fallback | Public LV transformer count `S` (`Rendo`, ~1% NL, lacks open GIS) |
| **IBIS 2024 & BBG 2017** | `IBIS-2024.zip` & PDOK OGC `bbg2017` (`Glastuinbouw`) | **3,912 estates** (`1,078.1 km2`) + **2,380 greenhouses** (`157.7 km2`) | Excludes `8,133` non-Enexis private MV stations (`7,374` IBIS + `759` additional GH) |
| **5-DSO KV 2026 & PC6** | 5-DSO 2026 KV CSVs + CBS PC6 lookup (`2024`) & geo (`2025`) | **33.161 TWh** gross (`9.04M` conn.); **15,493 non-Enexis PC6s** (`14,659` IBIS + `838` GH) excluded (`1.381 TWh`) → **31.780 TWh** public KV | Aligns KV energy numerator with IBIS + greenhouse station denominator |
| **Capaciteitskaart v2** | Netbeheer NL ArcGIS (`Capaciteitskaart_v2`) | **1,086 feeders** joined to **3,393 / 3,393** districts (median share `92.5%`) | Validation benchmark & map overlay only (does **not** alter LV calculations) |
| **ElaadNL & NEDU 2027** | `outlook_mobiliteit...2026-10-16.csv` (`car_bev`) & NEDU 2027 CSV | **5 yrs** (`2025–2040`) × **3 scen.** (`laag/midden/hoog`); **35,040 steps** (`E1A/B/C`, `E2A/B` normalized to `1.0`) | Home/public EV demand & CPs; 15-min residential, PV, and KV shapes |

### 2.2 Non-Residential Small-Business KV Residual (`kv_nonres_kwh`) & District QA

Local shops, offices, and schools share neighborhood LV transformers alongside households via `<=3×80 A` *Kleinverbruik* (`KV`) meters. Because DSOs publish only total gross `KV` electricity (*bruto afname*, keeping solar feed-in `SJI` separate), we isolate small-business consumption by subtracting the two known public slices (after removing non-Enexis `PC6`s inside IBIS/greenhouses, `1.381 TWh`, to match station filtering):

$$\text{kv\_nonres\_kwh} = \max\Big(0,\; \text{dso\_kv\_public\_scope\_kwh} - \text{cbs\_residential\_kwh} - \text{baseline\_public\_ev\_kwh}\Big)$$

Nationally (`1 TWh = 10⁹ kWh`), public-scope `KV` (`31.780 TWh`) decomposes into CBS residential (`20.915 TWh`, 65.8%), ElaadNL `2026 midden` public EV (`1.171 TWh`, 3.7%), and small-business load (**9.768 TWh**, 30.7%; minor negative boundary/year residuals in 50 of 3,386 districts clamp cleanly to `0`). Districts are classified into **`OK`** (`3,091` districts, **96.5% hh = 8,083,665 hh**, `88,370` stations, `10 <= hh/st <= 400`), **`SUSPECT`** (`220` districts, `3.3% hh`, `<10` or `>400 hh/st` or partial Rendo gap—excluded by default), and **`EXCLUDE`** (`82` districts, `0.2% hh`, water/minimal hh/`0` public stations/full Rendo gap). *Capaciteitskaart v2* (`cap_afname_code`, `cap_opwek_code` 0–3) is included purely for validation and comparison—illustrating where upstream regional HV/MV congestion differs from local LV street bottlenecks.

---

## 3. Mathematical & Physical Engine

For a district with $N$ households and $S$ public substations ($n_0 = N / S$), 15-minute energy shares are multiplied by **4** to convert $\text{kWh / 15 min}$ into instantaneous mean power ($\text{kW}$).

### 3.1 Per-Household Mean Load $\mu_0(t)$

CBS 2024 residential delivery ($C_{\text{CBS}}$) already includes early 2024 home EV charging. To prevent double-counting when adding future ElaadNL EV growth, the model first de-embeds `2025_midden` home EV energy (capped at 50% of $C_{\text{CBS}}$) before scaling by $m_{\text{cons}}$, and splits $C$ between non-PV ($C_{\text{np}}$) and PV homes ($C_{\text{pv}} = r_{\text{pv}}\,C_{\text{np}}$):

$$C = \max\!\left(0,\; C_{\text{CBS}} - \min\!\left(0.5\,C_{\text{CBS}},\; \frac{1000\,E_{\text{thuis},2025,\text{midden}}}{N}\right)\right) \cdot m_{\text{cons}}$$

$$\mu_{\text{home}}(t) = m_c(t) + m_{\text{hp}}(t) + m_{\text{ev}}(t) - m_{\text{pv}}(t), \qquad \mu_0(t) = \mu_{\text{home}}(t) + m_{\text{ev,pub}}(t) + m_{\text{kv}}(t)$$

Tracking own-meter load $\mu_{\text{home}}$ separately from total transformer load $\mu_0$ (which adds public street poles $m_{\text{ev,pub}}$ and local shops $m_{\text{kv}}$) ensures behind-the-meter V2H only sees the house meter while V2G can serve the whole neighborhood transformer.

### 3.2 Heat Pump & Cold-Snap Winter Stress (`hpSeries`)

To avoid adding heat pumps onto already gas-free homes or sizing apartments like villas, adoption $f_{\text{hp}}$ (`Sync HP` links automatically to `HP_PRESET`: `3% → 22% → 45% → 70%` across `2026–2040 midden`) multiplies only the CBS share still on gas boilers (`dwellings_natural_gas_pct`, excluding existing electric heating `dwellings_mainly_electric_heating` already embedded in CBS electricity and district heating), and scales thermal draw by relative gas consumption `clamp(avg_natural_gas_m3 / 1050, 0.3, 2.5)`. *(Note: CBS averages `avg_natural_gas_m3` over all dwellings including `0 m³` gas-free homes, slightly pulling intensity down in mixed districts.)* A seasonal cosine + diurnal curve + 5-day January cold snap (days 13–17) yields reference `1,050 m³/yr` all-electric peaks of **1.36 kW** (`avg`, 0°C, ×1.60), **2.39 kW** (`mod`, −5°C, ×2.82), and **3.39 kW** (`extreme`, −10°C, ×4.00); **Hybrid** units hand frost heating back to gas below ~0°C (capped at **1.70 kW**); **50/50 Mix** averages both (`2.55 kW` at −10°C).

### 3.3 Coincidence, Diversity & Spread (`kc`, `kpv`, `z`, `Station CV`)

Simply multiplying the district average by $n$ households misses peak neighbor spikiness. **CV** (Coefficient of Variation) measures spread around the average; because independent fluctuations partially cancel across $n$ homes ($\propto \sqrt{n}$), per-household variance combines appliance diversity ($k_c = 1.00$), small-business KV ($k_c$), weather-coincident HP load ($\text{CV} = 0.35$), Bernoulli EV on/off draws ($P_{\text{ev}} = 7.4\text{ kW}$ home, $11\text{ kW}$ public), and PV roof spread ($k_{\text{pv}} = 0.30$):

$$\sigma(t) = \sqrt{k_c^2\,m_c^2 + k_c^2\,m_{\text{kv}}^2 + 0.1225\,m_{\text{hp}}^2 + \max(0, P_{\text{ev}} m_{\text{ev}} - m_{\text{ev}}^2) + \max(0, 11\,m_{\text{ev,pub}} - m_{\text{ev,pub}}^2) + k_{\text{pv}}^2\,m_{\text{pv}}^2}$$

Adding safety margin $z$ (`2.0 σ` default ≈ 97.7th-percentile coincidence) gives $L_{\text{imp/exp}}(n,t) = \pm n\,\mu(t) + z\,\sqrt{n}\,\sigma(t)$. Because transformers within a district also vary around the mean `hh/station`, **Station CV (`0.30`)** integrates over **41 lognormal quantiles** so the heaviest transformers overload progressively rather than all at once.

### 3.4 V2H/V2G Water-Filling Dispatch & Overnight Rebound

During evening peak (`17:00–22:00`) and midday PV surplus (`10:00–16:00`), participating chargers are bounded by availability ($a_{\text{eve}}, a_{\text{day}}$), bidirectional power ($P_{\text{bi}} = 7.4\text{ kW}$ home, $11\text{ kW}$ public), and daily reserve $E_{\text{res}}$. Rather than draining $E_{\text{res}}$ greedily at 17:00 before the 19:00 peak, a 30-step **water-filling** solver (`dispatchWindow`) shaves the **highest quarter-hour peaks first**. Evening discharged energy $E_{\text{dis}}$ recharges overnight with losses ($E_{\text{dis}} / \eta$) spread across **00–06h (6 h default)**, **01–04h (3 h)**, or **00–02h (2 h tariff cliff)**—exposing how narrow price cliffs triple rebound `kW` and can trigger midnight overloads. *($\sigma(t)$ stays conservatively at baseline.)*

### 3.5 Transformer Fleet & EN 50160 LV Voltage Proxy (`207–253 V`)

- **Archetype Fleet (`160/250/400/630 kVA`):** Rural **25/45/25/5%**, Suburban **5/30/45/20%**, Urban **0/10/40/50%**, ranked by `hh/st` with active limit `kVA * cos(phi) * limit`. Optional `dual630` upgrades `630 kVA` to `1,260 kVA` (`2×630`) in dense urban rooms (`>350 hh/st`).
- **EN 50160 Voltage Limits (`230 V ± 10% = 207–253 V`):** Pushing PV power backward up long rural cables raises voltage above **253 V** (tripping solar inverters off even at <50% transformer `kVA`), while heavy winter demand sags below **207 V**. Because Dutch DSOs set transformer taps near **235 V** to guard winter minimums, summer PV has only **18 V** headroom vs. **28 V** downward. Radial sensitivity $v_{\text{per kW}} = \frac{230\,r\,L\,f_{\text{asym}}}{320\,K}\,m_{\text{flen}}$ gives Urban `0.0051`, Suburban `0.0474`, and Rural `0.1268 V/kW`, integrated over the same 41 quantiles.

---

## 4. Complete Settings Reference (Sidebar Sections 1–7)

| Section | Setting | Default (Range) | Physical & Model Effect |
|---|---|---|---|
| **1. Inputs & 2. Scope** | Data files / NEDU / Map field | Auto (`district_master.xlsx`, `E1A`, 2027 CSV) | Master workbook, NEDU `E1A/E1B/E1C` (unit sum), GeoJSON polygons. |
| | ElaadNL year / scen / DSO | `2026` / `midden` / `ALL` | Selects `2025–2040` EV & CP columns, growth scenario, DSO filter. |
| | Exclude SUSPECT / Max `hh/st` | **Checked** / Empty | Omits `220` `SUSPECT` districts (`<10` or `>400 hh/st`, partial Rendo). |
| **3. V2H & V2G** | V2H / V2G / Public AC V2G | `0% / 0% / 0%` (`0–100%`) | Own-home V2H, neighbor V2G (`7.4 kW`), and public street V2G (`11 kW`). |
| | Evening / Midday plug-in | `65% / 35%` (`0–100%`) | Coincidence factors for `17–22h` discharge and `10–16h` PV soaking. |
| | Power / Reserve / Efficiency | `7.4 kW / 15 kWh / 88%` | Home kW cap (`1–22`), daily budget (`2–60 kWh`), and round-trip $\eta$. |
| | Overnight recharge profile | `Spread 00–06h (6 h)` | Spread `6 h`, off-peak `01–04h (3 h)`, or tariff cliff `00–02h (2 h)`. |
| **4. Fleet & Voltage** | Fleet mix & `160–630` weights | `Archetype NL` (`rank`) | Urbanity-calibrated shares vs. custom weights; rank vs. uniform assign. |
| | `cos(phi)` / Thermal threshold | `0.95` / `80%` (`50–130%`) | Active power factor and planning limit (Critical fixed at `100%`). |
| | Allow `2×630 kVA` urban rooms | Unchecked | Upgrades `630 kVA` to `1,260 kVA` in urban districts `>350 hh/st`. |
| | LV voltage check / Tap / Length | **Checked** / `235 V` / `1.00×` | EN 50160 `207–253 V` check, tap (`230–240 V`), cable length (`0.5–2×`). |
| **5. Demand, PV, EV** | House / PV / Home EV mults | `1.00 / 1.00 / 1.00` | Multipliers on residential demand, PV feed-in, and home EV + CPs. |
| | Public AC EV & Small-bus KV | **Checked** `1.00×` / `E2A` | Toggles/scales public EV and `kv_nonres_kwh` (`E2A` vs. `E2B`). |
| | PV ratio / EV shape / Fallback | `1.00` / `evening` / `2700 kWh` | `C_pv/C_np` ratio, uncontrolled EV shape, fallback kWh for missing PV%. |
| **6. Heat Pumps** | Sync HP / `% of gas homes` | **Checked** / `3%` | Links adoption to year/scenario; applies to gas-boiler dwellings only. |
| | HP tech / Cold-snap severity | `50/50 Mix` / `−5°C (Cold wk)` | `All-electric`, `Hybrid` (max `1.70 kW`), or blend; `0 / −5 / −10°C`. |
| **7. Diversity** | Station CV / `z` / `kc` / `kpv` / `Pev` | `0.30 / 2.0σ / 1.00 / 0.30 / 7.4 kW` | Station spread, peak σ margin, load & PV CVs, home EV charger power. |

---

## 5. Reference Verification Results & DSO Validation

These benchmarks across **3,091 `OK` districts** (**8,083,665 households**, **88,370 public stations**, `Archetype NL fleet`, `80%` limit, `207–253 V` check ON) verify how the model behaves from `2026` to `2035`:

| Scenario | Thermal >80% | Critical >100% | Voltage >253V / <207V | Excess Import | Relieved (Therm / Volt) |
|---|---:|---:|---:|---:|---:|
| **2026 `midden` DEFAULT (3% HP, `−5°C`)** | 180 (0.2%) | 18 (0.0%) | 326 (0.4%) `[120 / 286]` | 4.4 MW | 0 / 0 |
| **2026 `midden` `2× PV`** | 387 (0.4%) | 47 (0.1%) | **4,136 (4.7%)** `[4,110 / 285]` | 4.4 MW | 0 / 0 |
| `2026 2× PV` + **V2H 20% + Home 30% + Pub 50%** | 207 (0.2%) | 30 (0.0%) | **3,324 (3.8%)** `[3,307 / 103]` | 1.7 MW | **181 / 812** |
| **2035 `midden` (45% HP `mix_50`, `−5°C`)** | 11,987 (13.6%) | 3,882 (4.4%) | 6,462 (7.3%) `[74 / 6,462]` | 741.7 MW | 0 / 0 |
| **2035 `midden` (45% HP `mix_50`, `−10°C`)** | 15,647 (17.7%) | 5,614 (6.4%) | 7,891 (8.9%) `[74 / 7,891]` | 1,075.7 MW | 0 / 0 |
| `2035 −10°C` + **V2H20+V2G30+Pub50 (`00–06h`)** | **7,110 (8.0%)** | **1,898 (2.1%)** | **4,006 (4.5%)** `[6 / 4,006]` | **399.1 MW** | **8,537 / 3,886** |
| `2035 −10°C` + **V2H20+V2G30+Pub50 (`00–02h cliff`)** | 8,160 (9.2%) | 2,389 (2.7%) | 4,751 (5.4%) `[6 / 4,751]` | 489.9 MW | 7,487 / 3,140 |

- **Key Takeaways:** (1) Doubling `2026` PV causes almost no transformer overheating (`0.4%`), yet triggers **`4,110` rural `>253 V` cable violations**—and midday V2G/V2H rescues **`812`** stations. (2) Under a `-10°C` `2035` evening, V2H + Home + Street V2G cuts thermal overloads by **55% (`15,647 → 7,110`)** and halves `<207 V` sags (`7,891 → 4,006`), whereas compressing recharge into a `00–02h` tariff cliff adds back **`+1,050`** overloads. (3) **Capaciteitskaart v2 (`3,091 / 3,091` `OK` districts):** `2026` peak voltage rises monotonically across official feed-in congestion codes `0–3` ($\rho = 0.266$ on `cap_opwek_code`, $\rho = 0.298$ on `wachtrij_invoeding_mw`), while low import $\rho = 0.043$ reflects the split between HV/MV substation queues and local LV bottlenecks. (4) Enabling `dual630` across the 46 dense urban `SUSPECT` districts (`>350 hh/st`) drops `2035 −5°C` overloads from **79.9% (`360`)** to **11.5% (`52`)**.

---

## 6. Known Limitations & Modeling Caveats

1. **Stylized LV Feeder Proxy:** Checks archetype radial cable drop/rise rather than site-specific cable topology and full three-phase load flow.
2. **District (*Wijk*) Averaging:** Aggregates to 3,393 *wijken* (~2,500 hh); intra-district clustering is represented statistically via `Station CV` rather than *buurt* (~14,000) resolution.
3. **Remaining Non-IBIS/BBG Private Stations & Rendo:** Standalone hospitals, large commercial sites, or utility solar MV stations outside IBIS/BBG remain in non-Enexis raw counts; **Rendo** (~1% NL) lacks open GIS/KV data.
4. **Uniform Rebound Blocks & Static Thermal Limits:** Rebound distributes evenly inside `00–06h`, `01–04h`, or `00–02h`, and thermal limits are static rather than transient IEC 60076-7 oil curves.
5. **Conservative Flexibility Variance:** Flexibility dispatch shifts $\mu(t)$ via water-filling while holding $\sigma(t)$ at baseline, slightly understating stochastic peak smoothing.
