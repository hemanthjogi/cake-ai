import assert from "node:assert/strict";
import test from "node:test";
import { buildCakeCustomizationPayload, formatCakeCustomizationMessage } from "./cakeCustomization.js";

const selection = {
  cake_template_id: "birthday-choco-confetti",
  cake_template_name: "Chocolate Confetti",
  cake_shape: "round",
  cake_layers: 2,
  cake_weight: "1 kg",
  cake_flavour: "Chocolate",
  cake_cream: "Chocolate ganache",
  cake_color: "#3b1e14",
  cake_filling: "Strawberry",
  cake_toppings: ["Cherries"],
  cake_decorations: ["Roses"],
  cake_candles: "None",
  cake_topper: "Custom text topper",
  cake_topper_text: "Happy Birthday",
  cake_inscription: "",
  cake_piping_style: "Shell border",
};

test("designer context includes every selected cake detail", () => {
  const message = formatCakeCustomizationMessage(selection);

  for (const detail of [
    "Chocolate Confetti (birthday-choco-confetti)",
    "Shape: round",
    "Layers: 2",
    "Weight: 1 kg",
    "Flavour: Chocolate",
    "Cream/frosting: Chocolate ganache",
    "Frosting colour: #3b1e14",
    "Filling: Strawberry",
    "Toppings: Cherries",
    "Decorations: Roses",
    "Candles: None",
    "Topper: Custom text topper",
    "Topper text: Happy Birthday",
  ]) {
    assert.ok(message.includes(detail), `Expected context to contain "${detail}"`);
  }
});

test("confirmation payload preserves the selected customization", () => {
  assert.deepEqual(buildCakeCustomizationPayload(selection, null), {
    cake_template_id: "birthday-choco-confetti",
    cake_template_name: "Chocolate Confetti",
    cake_shape: "round",
    cake_layers: 2,
    cake_weight: "1 kg",
    cake_flavour: "Chocolate",
    cake_cream: "Chocolate ganache",
    cake_color: "#3b1e14",
    cake_filling: "Strawberry",
    cake_toppings: ["Cherries"],
    cake_decorations: ["Roses"],
    cake_candles: "None",
    cake_topper: "Custom text topper",
    cake_topper_text: "Happy Birthday",
    cake_inscription: "",
    cake_piping_style: "Shell border",
  });
});
