/**
 * What the page says about river flow. The figures come from the GloFAS model, and checked against the official
 * Toktogul inflow the model put 8 of 29 growing seasons in the wrong dry/wet class (docs/KNOWN_ISSUES.md HY-01).
 * So the page shows the modelled numbers with this sentence, and never calls a season or a month dry or wet.
 */
export const FLOW_CAVEAT =
  "This is a model's estimate, not a measurement. It can differ from the official Toktogul inflow, including on whether a season was above or below average.";

/** Written into every row of a river-flow download, which loses the page's notes. Same text as the API's exports. */
export const FLOW_BASIS = "modelled (GloFAS), not measured; can differ from official inflow";
