import { useMemo, useState } from "react";
import { CAKE_TEMPLATE_CATEGORIES, CAKE_TEMPLATES } from "./cakeTemplates.js";

function formatPrice(basePrice) {
  if (basePrice == null) return "Price to be confirmed";
  return `Base price ₹${Number(basePrice).toLocaleString("en-IN")}`;
}

export default function CakeTemplateGallery({ onCustomize, onBack, onOpenAssistant }) {
  const [category, setCategory] = useState("All");
  const templates = useMemo(
    () => category === "All"
      ? CAKE_TEMPLATES
      : CAKE_TEMPLATES.filter((template) => template.category === category),
    [category],
  );

  return (
    <section className="template-gallery" aria-labelledby="template-gallery-title">
      <nav className="atelier-breadcrumb" aria-label="Design navigation">
        <button type="button" onClick={onBack}>Atelier home</button>
        <span aria-hidden="true">/</span>
        <strong>Choose a design</strong>
      </nav>
      <div className="template-gallery-heading">
        <div>
          <p className="eyebrow">THE SIGNATURE COLLECTION</p>
          <h2 id="template-gallery-title">Choose a Cake Design</h2>
          <p>Begin with an atelier design, then shape every detail in our 3D cake studio.</p>
        </div>
        <button className="atelier-text-button" type="button" onClick={onOpenAssistant}>Talk to AI assistant</button>
      </div>

      <div className="template-category-filters" role="group" aria-label="Filter cake designs by category">
        {CAKE_TEMPLATE_CATEGORIES.map((item) => (
          <button
            aria-pressed={category === item}
            className={category === item ? "selected" : ""}
            key={item}
            onClick={() => setCategory(item)}
            type="button"
          >
            {item}
          </button>
        ))}
      </div>

      <div className="template-cards" aria-live="polite">
        {templates.map((template) => (
          <article className="template-card" key={template.id}>
            <img
              alt={`${template.cakeName} cake design`}
              className="template-preview"
              height="220"
              loading="eager"
              src={template.previewImage}
              width="320"
            />
            <div className="template-card-content">
              <p className="eyebrow">{template.category}</p>
              <h3>{template.cakeName}</h3>
              <p className="template-description">
                {template.defaultFlavour} · {template.defaultWeight} · {template.defaultCakeShape}
              </p>
              <p className="template-description template-card-description">{template.description}</p>
              <p className="template-price">{formatPrice(template.basePrice)}</p>
              <button
                className="button button-primary template-customize"
                onClick={() => onCustomize(template)}
                type="button"
              >
                Customize
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
