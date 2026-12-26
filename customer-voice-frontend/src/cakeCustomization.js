const valueOrNone = (value) => value || "None";
const listOrNone = (value) => (Array.isArray(value) && value.length ? value.join(", ") : "None");

export function formatCakeCustomizationMessage(customization) {
  return [
    "I selected this cake configuration in the 3D designer. Please keep these choices for my order while you collect the remaining details:",
    `Template: ${customization.cake_template_name || "Custom cake"}${customization.cake_template_id ? ` (${customization.cake_template_id})` : ""}`,
    `Shape: ${valueOrNone(customization.cake_shape)}`,
    `Layers: ${customization.cake_layers ?? "Not selected"}`,
    `Weight: ${valueOrNone(customization.cake_weight)}`,
    `Flavour: ${valueOrNone(customization.cake_flavour)}`,
    `Cream/frosting: ${valueOrNone(customization.cake_cream)}`,
    `Frosting colour: ${valueOrNone(customization.cake_color)}`,
    `Filling: ${valueOrNone(customization.cake_filling)}`,
    `Toppings: ${listOrNone(customization.cake_toppings)}`,
    `Decorations: ${listOrNone(customization.cake_decorations)}`,
    `Candles: ${valueOrNone(customization.cake_candles)}`,
    `Topper: ${valueOrNone(customization.cake_topper)}`,
    `Topper text: ${valueOrNone(customization.cake_topper_text)}`,
    `Inscription: ${valueOrNone(customization.cake_inscription)}`,
  ].join("\n");
}

export function buildCakeCustomizationPayload(customization, order) {
  const candleSelection = customization.cake_candles || "None";
  return {
    cake_template_id: customization.cake_template_id,
    cake_template_name: customization.cake_template_name,
    cake_shape: customization.cake_shape,
    cake_layers: customization.cake_layers,
    cake_weight: customization.cake_weight,
    cake_flavour: customization.cake_flavour,
    cake_cream: customization.cake_cream,
    cake_color: customization.cake_color,
    cake_filling: customization.cake_filling,
    cake_toppings: customization.cake_toppings,
    cake_decorations: customization.cake_decorations,
    cake_candles: candleSelection,
    cake_topper: candleSelection === "None" ? customization.cake_topper : "None",
    cake_topper_text: customization.cake_topper_text,
    cake_inscription: customization.cake_inscription || order?.cake_message || "",
    cake_piping_style: customization.cake_piping_style,
  };
}
