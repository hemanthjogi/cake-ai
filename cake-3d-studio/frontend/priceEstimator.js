const FLAVOR_RATES_PER_KG = [
  [/chocolate\s*truffle/i, 800],
  [/red\s*velvet/i, 850],
  [/strawberry/i, 750],
  [/butterscotch/i, 700],
  [/chocolate/i, 700],
  [/(vanilla|cream)/i, 600],
];

export function weightInKg(value) {
  const match = String(value || "").match(/(\d+(?:\.\d+)?)\s*(kg|kgs|g|gram|grams)?/i);
  if (!match) return 1;
  const amount = Number(match[1]);
  return /^g|gram/i.test(match[2] || "") ? amount / 1000 : amount;
}

export function estimateCakePrice({ flavor = "", weight = "", design = "", shape = "round" }) {
  const rate = FLAVOR_RATES_PER_KG.find(([pattern]) => pattern.test(flavor))?.[1] || 650;
  const basePrice = Math.round(rate * weightInKg(weight));
  const shapeAddon = shape === "square" || shape === "heart" ? 100 : 0;
  const customDesignAddon = /\b(drip|fondant|custom|theme)\b/i.test(design) ? 150 : 0;
  return {
    base_price: basePrice,
    shape_addon: shapeAddon,
    custom_design_addon: customDesignAddon,
    total_price: basePrice + shapeAddon + customDesignAddon,
  };
}
