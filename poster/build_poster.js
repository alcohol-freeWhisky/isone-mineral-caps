// Academic poster, 24 in wide x 32 in tall, one slide. Every text block, table, diagram and tile is a native,
// editable PowerPoint object; only the four data figures are pictures (make_poster_figs.py, data in img/*_data.csv).
// Numbers come from the study report (Tables 2-8), params/mineral_caps/caps_table.csv,
// the mineral contents in params/template/assets/*.csv and the PowerGenome case inputs.
const path = require("path");
const pptxgen = require("pptxgenjs");
// Optional: write the theme colors into the file (all shapes use explicit colors, so this only names the theme).
const applyTheme = process.env.PPTX_THEME_JS ? require(process.env.PPTX_THEME_JS).applyTheme : async () => {};

const THEME = {
  name: "Minerals poster", headFontFace: "Arial", bodyFontFace: "Arial",
  colors: { dk1: "1F2A33", lt1: "FFFFFF", dk2: "1F2A33", lt2: "F3F5F7", accent1: "B8551F", accent2: "E3A16F",
            accent3: "8C99A6", accent4: "5B6670", accent5: "2E6F8E", accent6: "6B8E5A", hlink: "2E6F8E", folHlink: "6B4C9A" },
};
const INK = "1F2A33", MUTED = "5B6670", COPPER = "B8551F", CARD = "F3F5F7", TINT = "FBEEE6", RULE = "D5DAE0";
const FONT = "Arial";
const BODY = 20, TAB = 15.5, SMALL = 15.5, REF = 11.5;

const pres = new pptxgen();
pres.defineLayout({ name: "POSTER_24x32", width: 24, height: 32 });
pres.layout = "POSTER_24x32";
pres.author = "Daniel Xue and Ziqi Wei";
pres.title = "Limits on critical minerals raise the cost of deep emission cuts in New England's 2050 power grid";
pres.theme = { headFontFace: FONT, bodyFontFace: FONT };
const slide = pres.addSlide();
slide.background = { color: "FFFFFF" };

// ---------- helpers ----------
// rich(): "**bold**", "^^copper bold^^", and CO2 -> CO with subscript 2. Paragraphs = array items.
function rich(paras, base = {}) {
  const out = [];
  paras.forEach((p, pi) => {
    const para = typeof p === "string" ? { t: p } : p;
    const popt = { ...base, ...(para.o || {}) };
    const toks = para.t.split(/(\*\*[^*]+\*\*|\^\^[^^]+\^\^|CO2)/).filter(s => s !== "");
    toks.forEach((tk, ti) => {
      let runs;
      if (tk.startsWith("**")) runs = rich([{ t: tk.slice(2, -2), o: { ...popt, bold: true } }]);
      else if (tk.startsWith("^^")) runs = rich([{ t: tk.slice(2, -2), o: { ...popt, bold: true, color: COPPER } }]);
      else if (tk === "CO2") runs = [{ text: "CO", options: { ...popt } }, { text: "2", options: { ...popt, subscript: true } }];
      else runs = [{ text: tk, options: { ...popt } }];
      runs.forEach(r => { delete r.options.breakLine; });
      out.push(...runs);
    });
    if (pi < paras.length - 1) out[out.length - 1].options.breakLine = true;
  });
  return out;
}
// rough line estimate for Arial (average glyph ~0.5 em), used only to size boxes; checked in the render
const plain = s => s.replace(/\*\*|\^\^/g, "");
const LS = 1.13;                                                            // rendered line height / font size (single spacing)
function lines(s, fs, w) { return Math.max(1, Math.ceil(plain(s).length * fs * 0.485 / 72 / w)); }
function textH(paras, fs, w, gapPt = 0) {
  const n = paras.reduce((a, p) => a + lines(typeof p === "string" ? p : p.t, fs, w), 0);
  return n * fs * LS / 72 + (paras.length - 1) * gapPt / 72 + 0.04;
}
function text(name, paras, x, y, w, h, o = {}) {
  const fs = o.fontSize || BODY;
  slide.addText(rich(paras, { fontFace: FONT, fontSize: fs, color: o.color || INK, paraSpaceAfter: o.gap || 0 }), {
    isTextBox: true, objectName: name, x, y, w, h, margin: 0, valign: o.valign || "top", align: o.align || "left",
    fontFace: FONT, fontSize: fs, color: o.color || INK, bold: o.bold,
  });
}
function card(name, x, y, w, h, fill = CARD) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: fill }, line: { color: fill, width: 0.5 },
    rectRadius: 0.12, objectName: name });
}
function header(n, title, x, y) {                                           // numbered copper circle + section title
  slide.addShape(pres.shapes.OVAL, { x, y, w: 0.58, h: 0.58, fill: { color: COPPER }, line: { color: COPPER, width: 0.5 },
    objectName: `Section ${n} number circle` });
  text(`Section ${n} number`, [String(n)], x, y, 0.58, 0.58, { fontSize: 24, bold: true, color: "FFFFFF", align: "center", valign: "middle" });
  text(`Section ${n} title`, [title], x + 0.78, y - 0.02, 9.6, 0.62, { fontSize: 31, bold: true, valign: "middle" });
  return 0.58;
}
function table(name, rows, x, y, colW, o = {}) {
  const fs = o.fontSize || TAB;
  const th = t => ({ text: rich([t], { fontFace: FONT, fontSize: fs, bold: true, color: "FFFFFF" }), options: { fill: { color: INK } } });
  const td = t => ({ text: rich([String(t)], { fontFace: FONT, fontSize: fs, color: INK }), options: { fill: { color: "FFFFFF" } } });
  slide.addTable([rows[0].map(th), ...rows.slice(1).map(r => r.map(td))], {
    x, y, w: colW.reduce((a, b) => a + b, 0), colW, objectName: name, fontFace: FONT, fontSize: fs, color: INK,
    valign: "middle", margin: [0.05, 0.09, 0.05, 0.09], border: { type: "solid", pt: 0.75, color: RULE },
  });
  // height estimate: per row the tallest cell
  return rows.reduce((a, r) => a + Math.max(...r.map((c, i) => lines(String(c), fs, colW[i] - 0.2))) * fs * 1.2 / 72 + 0.11, 0);
}
const estTable = (rows, colW, fs = TAB) => rows.reduce((a, r) => a + Math.max(...r.map((c, i) => lines(String(c), fs, colW[i] - 0.2))) * fs * 1.02 / 72 + 0.11, 0);
const pic = (name, file, x, y, w, h, alt) => slide.addImage({ path: path.join(__dirname, "img", file), x, y, w, h, objectName: name, altText: alt });

// ---------- geometry ----------
const M = 0.6, G = 0.5, CW = (24 - 2 * M - G) / 2, P = 0.32, IW = CW - 2 * P;
const XL = M, XR = M + CW + G, TOP = 3.6, GAP = 0.27;

// ---------- title block ----------
text("Title", ["Limits on critical minerals raise the cost of deep emission cuts in New England's 2050 power grid"],
  M, 0.45, 24 - 2 * M, 1.8, { fontSize: 56, bold: true, valign: "top" });
text("Authors", ["Daniel Xue and Ziqi Wei"], M, 2.35, 14, 0.5, { fontSize: 30 });
text("Affiliation", ["Massachusetts Institute of Technology"], M, 2.86, 14, 0.4, { fontSize: 22, color: MUTED });

// ================= LEFT COLUMN =================
let y = TOP;
// 1 Background
{
  const paras = ["US batteries reached nearly 52 GW by mid-2026, and operators plan another 54 GW by the end of 2028 [1]. Most are lithium-ion, which needs lithium and graphite and, in some types, nickel and cobalt. Their processing is concentrated in a few countries [2]. Wind turbines and solar panels also contain critical minerals [3]. Few capacity expansion studies limit mineral supply [4, 5]. A plan that is cheapest for one year of weather can also do poorly in another."];
  const th = textH(paras, BODY, IW, 8);
  const h = P + 0.58 + 0.22 + th + P;
  card("Background card", XL, y, CW, h);
  header(1, "Background", XL + P, y + P);
  text("Background text", paras, XL + P, y + P + 0.8, IW, th, { gap: 8 });
  y += h + GAP;
}
// 2 Core questions
{
  const intro = ["We add limits on 13 minerals to a model of the ISO New England (ISO-NE) grid in 2050 and plan it for each of 260 simulated weather-years."];
  const qs = ["^^Q1^^  How does a mineral cap change the least-cost grid?",
              "^^Q2^^  How do the CO2 limit and buying extra tonnes change its cost?",
              "^^Q3^^  Does its cost depend more on scenario or on weather-year?",
              "^^Q4^^  How do capped plans do in weather they were not built for?"];
  const t1 = textH(intro, BODY, IW), t2 = textH(qs, BODY, IW - 0.2, 6);
  const h = P + 0.58 + 0.22 + t1 + 0.12 + t2 + P;
  card("Core questions card", XL, y, CW, h);
  header(2, "Core questions", XL + P, y + P);
  text("Core questions intro", intro, XL + P, y + P + 0.8, IW, t1);
  text("Core questions list", qs, XL + P + 0.2, y + P + 0.8 + t1 + 0.12, IW - 0.2, t2, { gap: 6 });
  y += h + GAP;
}
// 3 Data
{
  const boxes = [["Climate model", "MRI-ESM2-0 [6], 13 runs of 5 SSP emissions scenarios [7], 2041–2060"],
                 ["Bias correction", "Quantile delta mapping [8] to WIND Toolkit [9] and NSRDB [10], 2007–2013"],
                 ["Hourly series", "Wind interpolated from 3-hourly, sunlight from daily using similar observed days [11]"],
                 ["Capacity factors", "Power curve and tracking PV, 6 zones × 8,760 hours"]];
  const bw = (IW - 3 * 0.3) / 4, bh = 1.55;
  const rows = [["Input", "Source", "Varies by year"],
                ["Wind and solar capacity factors", "Pipeline above, 13 runs × 20 years = 260 weather-years", "Yes"],
                ["Demand, 201 TWh/yr, 40 GW peak", "ReEDS 2050 projection [12] via PowerGenome [13], 2013 hourly shape", "No"],
                ["Costs, existing plants, grid, fuels, hydro", "NREL Annual Technology Baseline 2024 [14], PowerGenome [13]", "No"],
                ["Mineral content and supply", "Collins et al. [3], Van Roijen et al. [15], USGS [16]", "No"]];
  const colW = [3.4, 5.6, IW - 9.0];
  const tH = estTable(rows, colW);
  const h = P + 0.58 + 0.25 + bh + 0.18 + tH + P;
  card("Data card", XL, y, CW, h);
  header(3, "Data", XL + P, y + P);
  let yy = y + P + 0.83;
  boxes.forEach(([t, s], i) => {
    const bx = XL + P + i * (bw + 0.3);
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: bx, y: yy, w: bw, h: bh, fill: { color: "FFFFFF" }, line: { color: "C9CED3", width: 1 },
      rectRadius: 0.08, objectName: `Data step ${i + 1} box` });
    text(`Data step ${i + 1} text`, [`^^${t}^^`, s], bx + 0.1, yy + 0.1, bw - 0.2, bh - 0.2, { fontSize: SMALL, gap: 3 });
    if (i < 3) slide.addShape(pres.shapes.RIGHT_ARROW, { x: bx + bw + 0.04, y: yy + bh / 2 - 0.13, w: 0.22, h: 0.26,
      fill: { color: COPPER }, line: { color: COPPER, width: 0.5 }, objectName: `Data arrow ${i + 1}` });
  });
  yy += bh + 0.18;
  table("Data inputs table", rows, XL + P, yy, colW);
  y += h + GAP;
}
// 4 Model
{
  const desc = ["MacroEnergy.jl [17] picks 2050 capacity and hourly operation in 6 zones at least cost, knowing the weather of the plan year. Options are onshore wind, solar PV, gas with or without carbon capture, nuclear, and equal-cost batteries (lithium iron phosphate LFP, sodium-ion, nickel manganese cobalt NMC). No new offshore wind."];
  const cons = [["Constraint", "Setting"],
                ["Energy balance", "Demand met in each zone and hour, unserved energy (outage) $10,000/MWh"],
                ["Wind and solar", "Hourly output ≤ capacity × capacity factor of the year"],
                ["Operation", "Gas and nuclear ramping, minimum output, up/down times, storage, lines"],
                ["CO2 limit", "50% cut (19.6 Mt) or 95% cut (2.0 Mt) from 39.2 Mt, or none"],
                ["Mineral cap (added)", "For each of 13 minerals, Σ new capacity × mineral content ≤ cap"]];
  const formula = ["**Mineral cap** = US supply, 2020–2024 mean held flat [16] × New England share 3.95% (mean of its shares of US GDP [18] and electricity sales [19]) × 30% or 10% for energy use × 25 years, simplified from Yao et al. [4, 20]. The caps are deliberately tight."];
  const mins = [["Mineral", "10% cap (t)", "Content of new capacity"],
                ["Lithium", "1,582", "LFP 0.68, NMC 0.70 t/MWh, enough for 2.3 GWh of LFP"],
                ["Nickel", "22,100", "Wind 2.5, solar 1.8, gas with capture 1.1, nuclear 0.26 t/MW, NMC 1.33, sodium-ion 0.63 t/MWh"],
                ["Dysprosium", "9", "Wind 0.00189 t/MW, enough for 4.8 GW of wind"]];
  const note = ["The 30% cap is three times these tonnes. Lithium in carbonate-equivalent tonnes. Also capped are Al, Co, Ga, graphite, Mn, Nd, Pr, Si, Sn and Ti. Contents from [3, 4, 15], which differ between sources."];
  const dH = textH(desc, BODY, IW);
  const cW = [2.45, IW - 2.45], mW = [1.75, 1.6, IW - 3.35];
  const est = estTable;
  const cH = est(cons, cW), fH = textH(formula, 18, IW - 0.4) + 0.12, mH = est(mins, mW), nH = textH(note, SMALL, IW);
  const tileH = 1.0;
  const h = P + 0.58 + 0.25 + dH + 0.18 + cH + 0.38 + fH + 0.18 + mH + 0.2 + nH + 0.2 + tileH + P;
  card("Model card", XL, y, CW, h);
  header(4, "Model", XL + P, y + P);
  let yy = y + P + 0.83;
  text("Model description", desc, XL + P, yy, IW, dH); yy += dH + 0.18;
  table("Model constraints table", cons, XL + P, yy, cW); yy += cH + 0.38;
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: XL + P, y: yy, w: IW, h: fH, fill: { color: TINT }, line: { color: TINT, width: 0.5 },
    rectRadius: 0.08, objectName: "Mineral cap formula box" });
  text("Mineral cap formula", formula, XL + P + 0.2, yy + 0.15, IW - 0.4, fH - 0.3, { fontSize: 18, valign: "middle" }); yy += fH + 0.18;
  table("Mineral caps table", mins, XL + P, yy, mW); yy += mH + 0.2;
  text("Mineral caps note", note, XL + P, yy, IW, nH, { fontSize: SMALL, color: MUTED }); yy += nH + 0.2;
  const tiles = [["2,340", "plans, 260 weather-years × 3 CO2 limits × 3 mineral caps"],
                 ["1,320", "runs of fixed plans in weather-years they were not built for"],
                 ["60", "plans that may buy tonnes above the 10% cap"]];
  const tw = (IW - 2 * 0.2) / 3;
  tiles.forEach(([n, s], i) => {
    const tx = XL + P + i * (tw + 0.2);
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: tx, y: yy, w: tw, h: tileH, fill: { color: "FFFFFF" }, line: { color: "FFFFFF", width: 0.5 },
      rectRadius: 0.08, objectName: `Experiment tile ${i + 1}` });
    text(`Experiment tile ${i + 1} number`, [n], tx + 0.15, yy + 0.05, tw - 0.3, 0.45, { fontSize: 28, bold: true, color: COPPER });
    text(`Experiment tile ${i + 1} label`, [s], tx + 0.12, yy + 0.45, tw - 0.24, tileH - 0.47, { fontSize: 13, color: INK });
  });
  y += h;
}
const leftBottom = y;

// ================= RIGHT COLUMN =================
y = TOP;
const FIG_W = 10.3, FIG_H = 2.55, RT = 18;
const results = [
  { q: "Q1", head: "At a 95% CO2 cut the cap swaps batteries and wind for nuclear", fig: "r1_capacity.png",
    alt: "New capacity under the 95% CO2 cut with no, 30% and 10% mineral caps",
    txt: "95% CO2 cut, mean of 260 weather-years. At the 10% cap the lithium and nickel limits bind in every year. In our mineral data nuclear holds a tenth of the nickel of wind per MW. Solar PV drops out. Sodium-ion, which needs no lithium, is most of the storage left at 30%." },
  { q: "Q2", head: "The cap costs more under deeper CO2 cuts", fig: "r2_co2_and_purchase.png",
    alt: "Cost of the mineral cap by CO2 cut, and when tonnes above the cap can be bought",
    txt: "Left, mean of 260 weather-years. Right, median of 10 test years. Without a CO2 limit the 10% cap adds 0.1%. Buying tonnes above the cap at market price brings its cost below 1%." },
  { q: "Q3", head: "The cost of the cap varies more by weather-year than by scenario", fig: "r3_weather.png",
    alt: "Cost of the 10% cap by emissions scenario, by run of SSP3-7.0, and against wind capacity factor",
    txt: "95% CO2 cut. The cost ranges from 4.5% to 16.9%, and 90% of its variance is between years of one run. Scenarios differ no more than runs of one scenario, though five runs could not detect a gap under 1.7 points (SSP2-4.5 vs SSP3-7.0). The cap tends to cost more in windier years." },
  { q: "Q4", head: "In unseen weather the cap adds less cost and cuts the worst year", fig: "r4_out_of_sample.png",
    alt: "Change in expected and worst-year cost from the 10% cap when plans run in other weather-years, 95% CO2 cut",
    txt: "95% CO2 cut. Plans are fixed and run in 9 other test years, with CO2 above the limit banned or charged $2,500/t (fee). Bars give the median of 10 pairs of plans built for the same year, lines the range. Expected cost is the weighted mean over test years. The cap lowers the worst-year cost in 8 or more of 10 pairs in every case." },
];
{
  const blocks = results.map(r => {
    const hh = textH([`${r.q}  ${r.head}`], 22, IW), tt = textH([r.txt], RT, IW);
    return { hh, tt, h: hh + 0.06 + FIG_H + 0.06 + tt };
  });
  const h = P + 0.58 + 0.25 + blocks.reduce((a, b) => a + b.h, 0) + 3 * 0.2 + P;
  card("Results card", XR, y, CW, h);
  header(5, "Results", XR + P, y + P);
  let yy = y + P + 0.83;
  results.forEach((r, i) => {
    const b = blocks[i];
    text(`Result ${i + 1} heading`, [`^^${r.q}^^  **${r.head}**`], XR + P, yy, IW, b.hh, { fontSize: 22 });
    yy += b.hh + 0.06;
    pic(`Result ${i + 1} figure`, r.fig, XR + P + (IW - FIG_W) / 2, yy, FIG_W, FIG_H, r.alt);
    yy += FIG_H + 0.06;
    text(`Result ${i + 1} text`, [r.txt], XR + P, yy, IW, b.tt, { fontSize: RT });
    yy += b.tt + 0.2;
  });
  y += h + GAP;
}
// 6 Takeaways
{
  const items = ["^^1^^  Under a 95% CO2 cut, a tight mineral cap moves the plan from batteries, wind and solar toward nuclear.",
                 "^^2^^  The cap raises planned cost by about a tenth under a 95% cut and very little without a CO2 limit. Buying extra tonnes at market price removes most of it.",
                 "^^3^^  The cost of the cap changes more between weather-years than between scenarios, so one weather-year is not enough to judge it.",
                 "^^4^^  In weather they were not built for, capped plans add 6% or less instead of the planned 10%, and their worst year is cheaper. Whether they save money depends on the cost of outages."];
  const lim = ["**Limitations.** One climate model, acting only through wind and sunlight. Demand, hydropower and fuel prices are the same every year. No new offshore wind. Caps hold 2020–2024 US supply flat for 25 years, and mineral contents differ between sources."];
  const iH = textH(items, BODY, IW, 8) + 0.15, lH = textH(lim, 18, IW);   // + slack: CO2 subscript lines render taller
  const h = P + 0.58 + 0.25 + iH + 0.32 + lH + P;
  card("Takeaways card", XR, y, CW, h, TINT);
  header(6, "Takeaways", XR + P, y + P);
  text("Takeaways list", items, XR + P, y + P + 0.83, IW, iH, { gap: 8 });
  text("Limitations", lim, XR + P, y + P + 0.83 + iH + 0.32, IW, lH, { fontSize: 18 });
  y += h;
}
const rightBottom = y;

// ---------- references (full width) ----------
const refs = [
  "[1] U.S. EIA (2026). Battery storage capacity averaged 70% growth over the last three years. Today in Energy, 7 August 2026.",
  "[2] IEA (2021). The Role of Critical Minerals in Clean Energy Transitions. Paris: IEA.",
  "[3] Collins, G. et al. (2024). Mineral Economics 37, 245–263.",
  "[4] Yao, B., Bernstein, A., Dvorkin, Y. (2026). IEEE Trans. Energy Mark. Policy Regul. 4, 320.",
  "[5] Brown, M. et al. (2025). Resources Policy 106, 105607.",
  "[6] Yukimoto, S. et al. (2019). J. Meteorol. Soc. Japan 97, 931–965.",
  "[7] O'Neill, B. C. et al. (2016). Geosci. Model Dev. 9, 3461–3482.",
  "[8] Cannon, A. J., Sobie, S. R., Murdock, T. Q. (2015). J. Climate 28, 6938–6959.",
  "[9] Draxl, C. et al. (2015). Applied Energy 151, 355–366.",
  "[10] Sengupta, M. et al. (2018). Renew. Sustain. Energy Rev. 89, 51–60.",
  "[11] Zorita, E., von Storch, H. (1999). J. Climate 12, 2474–2489.",
  "[12] Ho, J. et al. (2021). ReEDS Model Documentation, Version 2020. NREL/TP-6A20-78195.",
  "[13] PowerGenome. github.com/PowerGenome/PowerGenome",
  "[14] NREL (2024). 2024 Annual Technology Baseline. Golden, CO: NREL.",
  "[15] Van Roijen, E. et al. (2026). Sustainable Energy Fuels 10, 5231.",
  "[16] USGS (2025). Mineral Commodity Summaries 2025. Reston, VA: USGS.",
  "[17] Macdonald, R. et al. (2026). MacroEnergy.jl v0.1.0. github.com/macroenergy/MacroEnergy.jl",
  "[18] U.S. BEA (2026). GDP by state, table SAGDP1.",
  "[19] U.S. EIA (2025). Electric Power Annual, Table 2.8 (2024 data).",
  "[20] Yao, B. et al. (2025). npj Clean Energy 1, 9.",
];
{
  const per = Math.ceil(refs.length / 3), W3 = 24 - 2 * M - 0.5, cw = (W3 - 2 * 0.35) / 3;
  const cols = [refs.slice(0, per), refs.slice(per, 2 * per), refs.slice(2 * per)];
  const hc = Math.max(...cols.map(c => textH(c, REF, cw, 2)));
  const h = 0.2 + 0.4 + hc + 0.2, ry = 32 - 0.45 - h;
  card("References card", M, ry, 24 - 2 * M, h);
  text("References title", ["References"], M + 0.25, ry + 0.16, 6, 0.4, { fontSize: 19, bold: true });
  cols.forEach((c, i) => text(`References ${i + 1}`, c, M + 0.25 + i * (cw + 0.35), ry + 0.6, cw, hc, { fontSize: REF, gap: 2 }));
  const room = ry - GAP;
  console.log(`left ends ${leftBottom.toFixed(2)}, right ends ${rightBottom.toFixed(2)}, references start ${ry.toFixed(2)} (room to ${room.toFixed(2)})`);
  if (leftBottom > room || rightBottom > room) console.log("WARNING: columns overlap the references (estimate)");
}

(async () => {
  const out = path.join(__dirname, "poster_minerals_isone_24x32.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
