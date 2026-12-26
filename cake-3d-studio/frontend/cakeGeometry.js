import * as THREE from "three";

export const FROSTING_COLORS = [
  { name: "Chocolate truffle", value: "#3b1e14" },
  { name: "Red velvet", value: "#9e1b24" },
  { name: "Strawberry", value: "#f4a6b8" },
  { name: "Butterscotch", value: "#d99b43" },
  { name: "Vanilla cream", value: "#fff5e4" },
  { name: "Sky blue", value: "#7cc4fa" },
  { name: "Lavender", value: "#c4b5fd" },
];

export function inferFrostingColor(flavor = "", design = "") {
  const description = `${design} ${flavor}`.toLowerCase();
  const designColors = [
    [/\b(sky\s*blue|blue)\b/, "#7cc4fa"],
    [/\b(lavender|purple)\b/, "#c4b5fd"],
    [/\b(strawberry|pink)\b/, "#f4a6b8"],
    [/\b(red|velvet)\b/, "#9e1b24"],
    [/\b(butterscotch|gold)\b/, "#d99b43"],
    [/\b(chocolate|brown)\b/, "#3b1e14"],
    [/\b(vanilla|cream|white)\b/, "#fff5e4"],
  ];
  const designMatch = designColors.find(([pattern]) => pattern.test(designText(design)));
  if (designMatch) return designMatch[1];

  if (description.includes("chocolate truffle") || description.includes("chocolate")) return "#3b1e14";
  if (description.includes("red velvet")) return "#9e1b24";
  if (description.includes("strawberry")) return "#f4a6b8";
  if (description.includes("butterscotch")) return "#d99b43";
  if (description.includes("lavender")) return "#c4b5fd";
  if (description.includes("sky blue")) return "#7cc4fa";
  return "#fff5e4";
}

function designText(value) {
  return String(value || "").toLowerCase();
}

export function createCakeFootprint(shape, size) {
  const footprint = new THREE.Shape();
  if (shape === "square") {
    footprint.moveTo(-size, -size);
    footprint.lineTo(size, -size);
    footprint.lineTo(size, size);
    footprint.lineTo(-size, size);
    footprint.closePath();
    return footprint;
  }
  if (shape === "heart") {
    footprint.moveTo(0, -size * 0.9);
    footprint.bezierCurveTo(-size * 0.2, -size * 0.65, -size, -size * 0.1, -size, size * 0.5);
    footprint.bezierCurveTo(-size, size * 1.12, -size * 0.42, size * 1.35, 0, size * 0.88);
    footprint.bezierCurveTo(size * 0.42, size * 1.35, size, size * 1.12, size, size * 0.5);
    footprint.bezierCurveTo(size, -size * 0.1, size * 0.2, -size * 0.65, 0, -size * 0.9);
    return footprint;
  }
  footprint.absarc(0, 0, size, 0, Math.PI * 2, false);
  return footprint;
}

export function createCakeBodyGeometry(shape, size, height) {
  if (shape === "round") {
    const bevel = Math.min(0.07, height * 0.12, size * 0.08);
    const profile = [
      new THREE.Vector2(size - bevel, 0),
      new THREE.Vector2(size - bevel * 0.3, bevel * 0.12),
      new THREE.Vector2(size - bevel * 0.08, bevel * 0.36),
      new THREE.Vector2(size, bevel),
      new THREE.Vector2(size, height - bevel),
      new THREE.Vector2(size - bevel * 0.08, height - bevel * 0.36),
      new THREE.Vector2(size - bevel * 0.3, height - bevel * 0.12),
      new THREE.Vector2(size - bevel, height),
    ];
    const geometry = new THREE.LatheGeometry(profile, 96);
    geometry.translate(0, -height / 2, 0);
    return geometry;
  }
  const geometry = new THREE.ExtrudeGeometry(createCakeFootprint(shape, size), {
    depth: height,
    bevelEnabled: true,
    bevelSegments: 5,
    bevelSize: 0.05,
    bevelThickness: 0.05,
    curveSegments: 20,
  });
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

export function createCakeTopGeometry(shape, size) {
  const geometry = shape === "round"
    ? new THREE.CircleGeometry(size, 64)
    : new THREE.ShapeGeometry(createCakeFootprint(shape, size), 24);
  if (shape !== "round") {
    geometry.computeBoundingBox();
    const bounds = geometry.boundingBox;
    const width = bounds.max.x - bounds.min.x || 1;
    const height = bounds.max.y - bounds.min.y || 1;
    const positions = geometry.getAttribute("position");
    const uvs = new Float32Array(positions.count * 2);
    for (let index = 0; index < positions.count; index += 1) {
      uvs[index * 2] = (positions.getX(index) - bounds.min.x) / width;
      uvs[index * 2 + 1] = (positions.getY(index) - bounds.min.y) / height;
    }
    geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  }
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

export function cakePerimeterPoints(shape, size, segments = 36) {
  if (shape === "round") {
    return Array.from({ length: segments }, (_, index) => {
      const angle = (index / segments) * Math.PI * 2;
      return new THREE.Vector2(Math.cos(angle) * size, Math.sin(angle) * size);
    });
  }
  return createCakeFootprint(shape, size).getSpacedPoints(segments);
}
