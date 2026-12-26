import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import {
  cakePerimeterPoints,
  createCakeBodyGeometry,
  createCakeTopGeometry,
  FROSTING_COLORS,
  inferFrostingColor,
} from "./cakeGeometry.js";
import { estimateCakePrice, weightInKg } from "./priceEstimator.js";
import "./cake3d.css";

function makeInscriptionTexture(message, color) {
  const canvas = document.createElement("canvas");
  canvas.width = 1024;
  canvas.height = 1024;
  const context = canvas.getContext("2d");
  if (!context) return null;

  const frosting = new THREE.Color(color);
  const darkFrosting = frosting.getHSL({ h: 0, s: 0, l: 0 }).l < 0.45;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillStyle = darkFrosting ? "#fff5e4" : "#2d150b";
  context.strokeStyle = darkFrosting ? "#2d150b" : "#fff5e4";
  context.lineWidth = 4;
  context.lineJoin = "round";
  context.shadowColor = darkFrosting ? "rgba(20, 8, 2, 0.55)" : "rgba(255, 245, 228, 0.75)";
  context.shadowBlur = 6;

  const words = String(message || "").trim().split(/\s+/).filter(Boolean);
  if (words.length) {
    let lines = [];
    let line = "";
    context.font = "bold 96px Arial, sans-serif";
    for (const word of words) {
      const candidate = line ? `${line} ${word}` : word;
      if (line && context.measureText(candidate).width > 800) {
        lines.push(line);
        line = word;
      } else {
        line = candidate;
      }
    }
    if (line) lines.push(line);
    while (lines.length > 3) lines.pop();
    const fontSize = Math.min(96, 270 / Math.max(1, lines.length));
    const lineHeight = fontSize * 1.15;
    context.font = `bold ${fontSize}px Arial, sans-serif`;
    lines.forEach((text, index) => {
      const y = canvas.height / 2 + (index - (lines.length - 1) / 2) * lineHeight;
      context.strokeText(text, canvas.width / 2, y, 820);
      context.fillText(text, canvas.width / 2, y, 820);
    });
  }

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  texture.needsUpdate = true;
  return texture;
}

function disposeGroup(group) {
  if (!group) return;
  group.traverse((object) => {
    if (!object.isMesh) return;
    object.geometry.dispose();
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    materials.forEach((material) => {
      if (material.map) material.map.dispose();
      material.dispose();
    });
  });
}

function makeFrostingRoughnessTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.fillStyle = "#d0d0d0";
  context.fillRect(0, 0, canvas.width, canvas.height);
  for (let index = 0; index < 460; index += 1) {
    const seed = (index * 73 + 19) % 997;
    const shade = 165 + (seed % 70);
    context.fillStyle = `rgba(${shade}, ${shade}, ${shade}, 0.22)`;
    context.beginPath();
    context.arc((seed * 11) % 128, (seed * 37) % 128, 0.5 + (seed % 4) * 0.35, 0, Math.PI * 2);
    context.fill();
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(4, 2);
  texture.anisotropy = 4;
  return texture;
}

function cakeTopOffset(shape) {
  return shape === "round" ? 0 : 0.085;
}

function addTier(group, shape, color, size, height, baseY, message, cream) {
  const roughnessMap = makeFrostingRoughnessTexture();
  const bodyGeometry = createCakeBodyGeometry(shape, size, height);
  const bodyMaterial = new THREE.MeshPhysicalMaterial({
    color,
    roughness: cream === "Chocolate ganache" ? 0.38 : cream === "Whipped cream" ? 0.52 : cream === "Cream cheese frosting" ? 0.58 : 0.64,
    roughnessMap,
    metalness: cream === "Chocolate ganache" ? 0.02 : 0.01,
    clearcoat: cream === "Chocolate ganache" ? 0.48 : 0.08,
    clearcoatRoughness: cream === "Chocolate ganache" ? 0.2 : 0.55,
  });
  const body = new THREE.Mesh(bodyGeometry, bodyMaterial);
  body.castShadow = true;
  body.receiveShadow = true;
  body.position.y = shape === "round" ? baseY + height / 2 : baseY + 0.035;
  group.add(body);

  const topGeometry = createCakeTopGeometry(shape, size - 0.025);
  const top = new THREE.Mesh(
    topGeometry,
    new THREE.MeshPhysicalMaterial({
      color,
      roughness: cream === "Chocolate ganache" ? 0.29 : 0.46,
      roughnessMap,
      metalness: cream === "Chocolate ganache" ? 0.015 : 0,
      clearcoat: cream === "Chocolate ganache" ? 0.68 : 0.14,
      clearcoatRoughness: cream === "Chocolate ganache" ? 0.16 : 0.42,
    }),
  );
  const topOffset = cakeTopOffset(shape);
  top.position.y = baseY + height + topOffset + 0.012;
  top.castShadow = true;
  top.receiveShadow = true;
  group.add(top);

  if (message.trim()) {
    const inscriptionGeometry = createCakeTopGeometry(shape, size * 0.86);
    const texture = makeInscriptionTexture(message, color);
    if (texture) {
      const inscription = new THREE.Mesh(
        inscriptionGeometry,
        new THREE.MeshBasicMaterial({
          map: texture,
          transparent: true,
          depthWrite: false,
          toneMapped: false,
        }),
      );
      inscription.position.y = baseY + height + topOffset + 0.022;
      group.add(inscription);
    } else {
      inscriptionGeometry.dispose();
    }
  }

}

function addPipingRing(group, shape, size, y, material, radius = 0.035) {
  const points = cakePerimeterPoints(shape, size, shape === "round" ? 72 : 56)
    .map((point) => new THREE.Vector3(point.x, y, -point.y));
  const curve = new THREE.CatmullRomCurve3(points, true, "centripetal");
  const piping = new THREE.Mesh(new THREE.TubeGeometry(curve, points.length * 2, radius, 8, true), material);
  piping.castShadow = true;
  piping.receiveShadow = true;
  group.add(piping);
}

function addCreamPiping(group, shape, color, size, baseY, height, style) {
  const pipingMaterial = new THREE.MeshPhysicalMaterial({
    color,
    roughness: 0.42,
    clearcoat: 0.12,
    clearcoatRoughness: 0.42,
  });
  const topY = baseY + height + cakeTopOffset(shape) + 0.025;
  const edgeSize = size * 0.92;
  if (style === "Classic rope" || style === "Shell border") {
    addPipingRing(group, shape, edgeSize, topY, pipingMaterial, style === "Shell border" ? 0.027 : 0.037);
    addPipingRing(group, shape, size * 0.96, baseY + 0.055, pipingMaterial, 0.03);
  } else if (style === "Pearl border") {
    const pearls = new THREE.SphereGeometry(0.041, 16, 12);
    const pearlMaterial = new THREE.MeshPhysicalMaterial({
      color: "#fff3dc",
      roughness: 0.24,
      clearcoat: 0.5,
    });
    cakePerimeterPoints(shape, edgeSize, shape === "round" ? 40 : 32).forEach((point) => {
      const pearl = new THREE.Mesh(pearls, pearlMaterial);
      pearl.position.set(point.x, topY, -point.y);
      pearl.castShadow = true;
      group.add(pearl);
    });
    addPipingRing(group, shape, size * 0.96, baseY + 0.055, pipingMaterial, 0.026);
  }

  if (style === "Shell border") {
    const points = cakePerimeterPoints(shape, size * 0.9, shape === "round" ? 32 : 26);
    points.forEach((point, index) => {
      const next = points[(index + 1) % points.length];
      const angle = Math.atan2(-(next.y - point.y), next.x - point.x);
      const shell = new THREE.Mesh(new THREE.SphereGeometry(0.052, 14, 10), pipingMaterial);
      shell.scale.set(1.35, 0.8, 0.65);
      shell.position.set(point.x, topY + 0.015, -point.y);
      shell.rotation.y = -angle;
      shell.castShadow = true;
      group.add(shell);
    });
  }
}

function addFillingBand(group, shape, color, size, baseY) {
  if (baseY < 0.2) return;
  const geometry = createCakeBodyGeometry(shape, size * 0.995, 0.095);
  const band = new THREE.Mesh(
    geometry,
    new THREE.MeshStandardMaterial({ color, roughness: 0.74 }),
  );
  band.position.y = shape === "round" ? baseY - 0.02 : baseY - 0.04;
  band.castShadow = true;
  band.receiveShadow = true;
  group.add(band);
}

function addGanacheDrips(group, shape, size, baseY, height) {
  const ganache = new THREE.MeshPhysicalMaterial({
    color: "#35170f",
    roughness: 0.23,
    metalness: 0.02,
    clearcoat: 0.9,
    clearcoatRoughness: 0.12,
  });
  const topOffset = cakeTopOffset(shape);
  addPipingRing(group, shape, size * 0.985, baseY + height + topOffset - 0.025, ganache, 0.065);
  const points = cakePerimeterPoints(shape, size * 0.99, shape === "round" ? 26 : 20);
  points.forEach((point, index) => {
    if (index % 2 === 0 || index % 7 === 0) {
      const dripLength = 0.09 + ((index * 7) % 9) * 0.026;
      const radius = index % 3 === 0 ? 0.057 : 0.043;
      const drip = new THREE.Mesh(
        new THREE.CapsuleGeometry(radius, dripLength, 5, 10),
        ganache,
      );
      drip.position.set(point.x, baseY + height + topOffset - dripLength * 0.47, -point.y);
      drip.castShadow = true;
      group.add(drip);
    }
  });
}

function createStrawberryGeometry() {
  return new THREE.LatheGeometry([
    new THREE.Vector2(0, -0.13),
    new THREE.Vector2(0.055, -0.105),
    new THREE.Vector2(0.095, -0.055),
    new THREE.Vector2(0.112, 0.005),
    new THREE.Vector2(0.092, 0.065),
    new THREE.Vector2(0.052, 0.105),
    new THREE.Vector2(0, 0.12),
  ], 20);
}

function createChocolateShardGeometry() {
  const shape = new THREE.Shape();
  shape.moveTo(-0.09, -0.08);
  shape.lineTo(-0.045, 0.12);
  shape.lineTo(0.025, 0.045);
  shape.lineTo(0.11, 0.13);
  shape.lineTo(0.075, -0.075);
  shape.closePath();
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 0.025,
    bevelEnabled: true,
    bevelSegments: 2,
    bevelSize: 0.008,
    bevelThickness: 0.008,
  });
  geometry.translate(0, 0, -0.0125);
  return geometry;
}

function addToppings(group, toppings, shape, size, topY) {
  const perimeter = cakePerimeterPoints(shape, size * 0.58, 12);
  toppings.forEach((topping, toppingIndex) => {
    if (topping === "Sprinkles") {
      const colors = ["#e45b78", "#6eb8dd", "#d9a640", "#8b5ba5", "#fff6df"];
      for (let index = 0; index < 28; index += 1) {
        const angle = (index / 28) * Math.PI * 2;
        const radius = size * (0.12 + (index % 5) * 0.09);
        const sprinkle = new THREE.Mesh(
          new THREE.CapsuleGeometry(0.018, 0.09, 3, 6),
          new THREE.MeshStandardMaterial({ color: colors[index % colors.length], roughness: 0.48 }),
        );
        sprinkle.position.set(Math.cos(angle) * radius, topY + 0.055, Math.sin(angle) * radius);
        sprinkle.rotation.set(0.2 + index * 0.1, angle, 0.65);
        sprinkle.castShadow = true;
        group.add(sprinkle);
      }
    }
    if (topping === "Chocolate chips" || topping === "Chocolate pieces") {
      const chocolateMaterial = new THREE.MeshPhysicalMaterial({
        color: "#4a2117",
        roughness: topping === "Chocolate chips" ? 0.3 : 0.24,
        clearcoat: 0.42,
      });
      perimeter.slice(0, 8).forEach((point, index) => {
        const chip = new THREE.Mesh(
          topping === "Chocolate chips"
            ? new THREE.SphereGeometry(0.068, 12, 8)
            : createChocolateShardGeometry(),
          chocolateMaterial,
        );
        chip.position.set(point.x * 0.7, topY + 0.09, -point.y * 0.7);
        chip.scale.set(1, topping === "Chocolate chips" ? 0.42 : 1, 1);
        chip.rotation.set(index * 0.3, (index / 8) * Math.PI * 2 + toppingIndex, index * 0.18);
        chip.castShadow = true;
        group.add(chip);
      });
      if (topping === "Chocolate pieces") {
        for (let curlIndex = 0; curlIndex < 4; curlIndex += 1) {
          const angleOffset = (curlIndex / 4) * Math.PI * 2;
          const curlPoints = Array.from({ length: 28 }, (_, pointIndex) => {
            const progress = pointIndex / 27;
            const angle = progress * Math.PI * 4 + angleOffset;
            return new THREE.Vector3(
              Math.cos(angle) * 0.047,
              topY + 0.07 + progress * 0.11,
              Math.sin(angle) * 0.047,
            );
          });
          const curl = new THREE.Mesh(
            new THREE.TubeGeometry(new THREE.CatmullRomCurve3(curlPoints), 42, 0.012, 6, false),
            chocolateMaterial,
          );
          curl.position.set(0, 0, 0);
          curl.castShadow = true;
          group.add(curl);
        }
      }
    }
    if (["Fresh strawberries", "Cherries", "Blueberries"].includes(topping)) {
      const color = topping === "Fresh strawberries" ? "#d94b4b" : topping === "Cherries" ? "#a91422" : "#4c64a8";
      const fruitMaterial = new THREE.MeshPhysicalMaterial({
        color,
        roughness: topping === "Blueberries" ? 0.42 : 0.2,
        clearcoat: topping === "Blueberries" ? 0.15 : 0.62,
        clearcoatRoughness: 0.2,
      });
      const seedGeometry = new THREE.SphereGeometry(0.009, 8, 6);
      const seedMaterial = new THREE.MeshStandardMaterial({ color: "#f6d990", roughness: 0.62 });
      const leafMaterial = new THREE.MeshStandardMaterial({ color: "#527342", roughness: 0.62 });
      perimeter.slice(0, topping === "Fresh strawberries" ? 7 : 9).forEach((point, index) => {
        const fruit = new THREE.Mesh(
          topping === "Fresh strawberries" ? createStrawberryGeometry() : new THREE.SphereGeometry(0.09, 20, 16),
          fruitMaterial,
        );
        fruit.position.set(point.x * 0.72, topY + 0.13, -point.y * 0.72);
        fruit.rotation.y = index * 0.8;
        fruit.castShadow = true;
        group.add(fruit);
        if (topping === "Fresh strawberries") {
          for (let seedIndex = 0; seedIndex < 7; seedIndex += 1) {
            const angle = (seedIndex / 7) * Math.PI * 2;
            const seed = new THREE.Mesh(seedGeometry, seedMaterial);
            seed.position.set(
              fruit.position.x + Math.cos(angle) * 0.088,
              fruit.position.y + ((seedIndex % 3) - 1) * 0.047,
              fruit.position.z + Math.sin(angle) * 0.088,
            );
            group.add(seed);
          }
          for (let leafIndex = 0; leafIndex < 4; leafIndex += 1) {
            const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.043, 10, 8), leafMaterial);
            const angle = (leafIndex / 4) * Math.PI * 2;
            leaf.scale.set(1.7, 0.18, 0.68);
            leaf.position.set(
              fruit.position.x + Math.cos(angle) * 0.035,
              fruit.position.y + 0.12,
              fruit.position.z + Math.sin(angle) * 0.035,
            );
            leaf.rotation.y = angle;
            group.add(leaf);
          }
        } else if (topping === "Cherries") {
          const stem = new THREE.Mesh(
            new THREE.CylinderGeometry(0.007, 0.009, 0.13, 8),
            new THREE.MeshStandardMaterial({ color: "#4f6a3b", roughness: 0.65 }),
          );
          stem.position.set(fruit.position.x, topY + 0.245, fruit.position.z);
          stem.rotation.z = index % 2 ? 0.14 : -0.14;
          group.add(stem);
        }
      });
    }
  });
}

function addFlowers(group, decorations, shape, size, topY) {
  const flowerPositions = cakePerimeterPoints(shape, size * 0.66, 8);
  const hasFlowers = decorations.includes("Buttercream flowers") || decorations.includes("Roses");
  if (!hasFlowers) return;
  const rose = decorations.includes("Roses");
  const petalMaterial = new THREE.MeshPhysicalMaterial({
    color: rose ? "#e9a0aa" : "#fff5e4",
    roughness: 0.46,
    clearcoat: 0.08,
  });
  const centerMaterial = new THREE.MeshPhysicalMaterial({
    color: rose ? "#c86b78" : "#f1c97c",
    roughness: 0.34,
    clearcoat: 0.2,
  });
  const leafMaterial = new THREE.MeshStandardMaterial({ color: "#718451", roughness: 0.62 });
  flowerPositions.slice(0, 6).forEach((point, flowerIndex) => {
    const petals = rose ? 12 : 8;
    for (let petalIndex = 0; petalIndex < petals; petalIndex += 1) {
      const petal = new THREE.Mesh(
        new THREE.SphereGeometry(rose ? 0.092 : 0.105, 16, 10),
        petalMaterial,
      );
      const angle = (petalIndex / petals) * Math.PI * 2;
      const ring = petalIndex < petals / 2 ? 0.067 : 0.105;
      petal.scale.set(0.82, 0.34, 1.38);
      petal.position.set(
        point.x + Math.cos(angle) * ring,
        topY + 0.105 + (petalIndex % 2) * 0.018,
        -point.y + Math.sin(angle) * ring,
      );
      petal.rotation.y = angle + Math.PI / 2;
      petal.castShadow = true;
      group.add(petal);
    }
    const center = new THREE.Mesh(new THREE.SphereGeometry(0.052, 16, 12), centerMaterial);
    center.position.set(point.x, topY + 0.13, -point.y);
    center.castShadow = true;
    group.add(center);
    for (let leafIndex = 0; leafIndex < 2; leafIndex += 1) {
      const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.075, 12, 8), leafMaterial);
      leaf.scale.set(1.7, 0.22, 0.58);
      leaf.position.set(
        point.x + Math.cos(flowerIndex + leafIndex * Math.PI) * 0.15,
        topY + 0.055,
        -point.y + Math.sin(flowerIndex + leafIndex * Math.PI) * 0.15,
      );
      leaf.rotation.y = flowerIndex + leafIndex * Math.PI;
      group.add(leaf);
    }
  });
}

function createAccentShape(isStar) {
  const shape = new THREE.Shape();
  if (isStar) {
    for (let index = 0; index < 10; index += 1) {
      const angle = (index / 10) * Math.PI * 2 - Math.PI / 2;
      const radius = index % 2 === 0 ? 0.11 : 0.052;
      const x = Math.cos(angle) * radius;
      const y = Math.sin(angle) * radius;
      if (index === 0) shape.moveTo(x, y);
      else shape.lineTo(x, y);
    }
    shape.closePath();
  } else {
    shape.moveTo(0, -0.11);
    shape.bezierCurveTo(-0.02, -0.07, -0.13, -0.015, -0.105, 0.055);
    shape.bezierCurveTo(-0.08, 0.125, -0.015, 0.12, 0, 0.075);
    shape.bezierCurveTo(0.015, 0.12, 0.08, 0.125, 0.105, 0.055);
    shape.bezierCurveTo(0.13, -0.015, 0.02, -0.07, 0, -0.11);
    shape.closePath();
  }
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 0.035,
    bevelEnabled: true,
    bevelSegments: 2,
    bevelSize: 0.012,
    bevelThickness: 0.012,
  });
  geometry.translate(0, 0, -0.0175);
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

function addHeartsAndStars(group, decorations, shape, size, topY) {
  decorations.forEach((decoration, decorationIndex) => {
    if (!["Stars", "Hearts", "Kids' themed decorations", "Birthday decorations", "Wedding decorations"].includes(decoration)) return;
    const points = cakePerimeterPoints(shape, size * 0.48, 10);
    points.slice(0, 7).forEach((point, index) => {
      const star = decoration === "Stars" || decoration === "Kids' themed decorations";
      const geometry = createAccentShape(star);
      const accent = new THREE.Mesh(
        geometry,
        new THREE.MeshStandardMaterial({
          color: decoration === "Wedding decorations" ? "#e9d6b3" : decoration === "Birthday decorations" ? "#f1b75a" : "#e0a0b3",
          roughness: 0.38,
        }),
      );
      accent.position.set(point.x, topY + 0.08, -point.y);
      accent.scale.setScalar(index % 2 ? 0.82 : 1);
      accent.rotation.set(decorationIndex * 0.2, index * 0.9, index * 0.15);
      accent.castShadow = true;
      group.add(accent);
    });
  });
}

function addCandlesAndTopper(group, topper, topperText, shape, size, topY) {
  if (topper === "None") return;
  const candleMaterial = new THREE.MeshStandardMaterial({ color: "#f7e6c6", roughness: 0.42 });
  const flameMaterial = new THREE.MeshStandardMaterial({
    color: "#ffbd55",
    emissive: "#ef8b27",
    emissiveIntensity: 0.7,
  });
  if (topper.toLowerCase().includes("candle") || topper === "Number candles") {
    const count = topper === "Number candles" ? 2 : 5;
    for (let index = 0; index < count; index += 1) {
      const angle = (index / count) * Math.PI * 2;
      const radius = size * 0.42;
      const candle = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.04, 0.28, 12), candleMaterial);
      candle.position.set(Math.cos(angle) * radius, topY + 0.14, Math.sin(angle) * radius);
      candle.castShadow = true;
      group.add(candle);
      const stripePoints = Array.from({ length: 22 }, (_, pointIndex) => {
        const progress = pointIndex / 21;
        const twist = progress * Math.PI * 5;
        return new THREE.Vector3(
          candle.position.x + Math.cos(twist) * 0.039,
          topY + 0.015 + progress * 0.25,
          candle.position.z + Math.sin(twist) * 0.039,
        );
      });
      const stripe = new THREE.Mesh(
        new THREE.TubeGeometry(new THREE.CatmullRomCurve3(stripePoints), 32, 0.006, 5, false),
        new THREE.MeshStandardMaterial({ color: index % 2 ? "#cf7580" : "#c99b52", roughness: 0.42 }),
      );
      group.add(stripe);
      const flame = new THREE.Mesh(new THREE.LatheGeometry([
        new THREE.Vector2(0, 0),
        new THREE.Vector2(0.034, 0.045),
        new THREE.Vector2(0.048, 0.09),
        new THREE.Vector2(0.031, 0.14),
        new THREE.Vector2(0, 0.2),
      ], 16), flameMaterial);
      flame.scale.set(0.82, 0.75, 0.82);
      flame.position.set(candle.position.x, topY + 0.36, candle.position.z);
      flame.scale.set(0.82, 1.15, 0.82);
      group.add(flame);
    }
  }
  if (topper === "Paired hearts") {
    const gold = new THREE.MeshStandardMaterial({ color: "#d8aa62", roughness: 0.34, metalness: 0.18 });
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.2, 10), gold);
    stem.position.set(0, topY + 0.1, 0.08);
    group.add(stem);
    [-0.08, 0.08].forEach((x, index) => {
      const heart = new THREE.Mesh(createAccentShape(false), gold);
      heart.position.set(x, topY + 0.29 + (index ? 0.04 : 0), 0.08);
      heart.scale.setScalar(index ? 1.05 : 0.78);
      heart.rotation.z = index ? 0.15 : -0.15;
      heart.castShadow = true;
      group.add(heart);
    });
  }
  if (topper === "Unicorn horn") {
    const hornMaterial = new THREE.MeshStandardMaterial({ color: "#dfbd74", roughness: 0.28, metalness: 0.18 });
    const horn = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.42, 24), hornMaterial);
    horn.position.set(0, topY + 0.24, 0.04);
    horn.rotation.z = -0.12;
    horn.castShadow = true;
    group.add(horn);
    const spiral = Array.from({ length: 56 }, (_, index) => {
      const progress = index / 55;
      const angle = progress * Math.PI * 6;
      return new THREE.Vector3(
        Math.cos(angle) * (0.082 * (1 - progress * 0.82)),
        topY + 0.045 + progress * 0.36,
        0.04 + Math.sin(angle) * (0.082 * (1 - progress * 0.82)),
      );
    });
    group.add(new THREE.Mesh(
      new THREE.TubeGeometry(new THREE.CatmullRomCurve3(spiral), 90, 0.009, 6, false),
      new THREE.MeshStandardMaterial({ color: "#f3d9e7", roughness: 0.3 }),
    ));
  }
  if (topper === "Rocket") {
    const bodyMaterial = new THREE.MeshPhysicalMaterial({ color: "#d65c54", roughness: 0.3, clearcoat: 0.3 });
    const rocketBody = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.07, 0.31, 16), bodyMaterial);
    rocketBody.position.set(0, topY + 0.23, 0.06);
    rocketBody.rotation.z = -0.16;
    rocketBody.castShadow = true;
    group.add(rocketBody);
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.056, 0.12, 16), new THREE.MeshStandardMaterial({ color: "#e5bd68", metalness: 0.16, roughness: 0.3 }));
    nose.position.set(0.025, topY + 0.44, 0.06);
    nose.rotation.z = -0.16;
    group.add(nose);
    const window = new THREE.Mesh(new THREE.SphereGeometry(0.025, 16, 12), new THREE.MeshStandardMaterial({ color: "#8bc9df", metalness: 0.14, roughness: 0.18 }));
    window.position.set(0, topY + 0.24, 0.12);
    group.add(window);
    const exhaust = new THREE.Mesh(new THREE.ConeGeometry(0.035, 0.12, 12), new THREE.MeshStandardMaterial({ color: "#f2a04b", emissive: "#c96330", emissiveIntensity: 0.45 }));
    exhaust.position.set(-0.035, topY + 0.025, 0.06);
    exhaust.rotation.z = Math.PI;
    group.add(exhaust);
  }
  if (["Happy Birthday topper", "Name topper", "Custom text topper", "Anniversary plaque"].includes(topper)) {
    const gold = new THREE.MeshStandardMaterial({ color: "#b89a67", roughness: 0.36, metalness: 0.2 });
    const plaqueWidth = size * 0.56;
    const plaqueHeight = 0.24;
    const plate = new THREE.Mesh(
      new THREE.BoxGeometry(plaqueWidth, plaqueHeight, 0.035),
      gold,
    );
    plate.position.set(0, topY + 0.3, 0.09);
    plate.castShadow = true;
    group.add(plate);
    [-plaqueWidth * 0.32, plaqueWidth * 0.32].forEach((x) => {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.009, 0.009, 0.2, 8), gold);
      post.position.set(x, topY + 0.13, 0.09);
      group.add(post);
    });
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 128;
    const context = canvas.getContext("2d");
    if (context) {
      context.clearRect(0, 0, canvas.width, canvas.height);
      context.fillStyle = "#fffaf0";
      context.textAlign = "center";
      context.textBaseline = "middle";
      context.font = "bold 42px Georgia";
      const text = topperText || (topper === "Anniversary plaque" ? "WITH LOVE" : "CELEBRATE");
      context.fillText(String(text).slice(0, 24), 256, 64, 470);
      const texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      const label = new THREE.Mesh(
        new THREE.PlaneGeometry(plaqueWidth * 0.9, plaqueHeight * 0.72),
        new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false }),
      );
      label.position.set(0, topY + 0.3, 0.11);
      group.add(label);
    }
  }
}

function buildCake(scene, shape, color, message, layerCount, cream, filling, toppings, decorations, topper, topperText, pipingStyle) {
  const group = new THREE.Group();
  const plate = new THREE.Mesh(
    new THREE.CylinderGeometry(1.82, 1.9, 0.13, 96),
    new THREE.MeshPhysicalMaterial({ color: "#eee1cf", roughness: 0.48, clearcoat: 0.18, clearcoatRoughness: 0.5 }),
  );
  plate.position.y = 0.06;
  plate.receiveShadow = true;
  group.add(plate);
  const platterRim = new THREE.Mesh(
    new THREE.TorusGeometry(1.78, 0.018, 8, 96),
    new THREE.MeshStandardMaterial({ color: "#c5a96c", roughness: 0.32, metalness: 0.28 }),
  );
  platterRim.rotation.x = -Math.PI / 2;
  platterRim.position.y = 0.125;
  platterRim.castShadow = true;
  group.add(platterRim);

  const frostingColor = cream === "Chocolate ganache" ? "#35170f" : color;
  const fillingColors = {
    Chocolate: "#5a301e",
    Strawberry: "#d96d7b",
    Vanilla: "#f4dca8",
    Butterscotch: "#c78a3a",
    "Fruit filling": "#9e3f50",
  };
  const tierConfigs = layerCount === 1
    ? [{ size: 1.13, height: 1.02, baseY: 0.13 }]
    : layerCount === 2
      ? [{ size: 1.12, height: 0.62, baseY: 0.13 }, { size: 0.76, height: 0.54, baseY: 0.75 }]
      : [{ size: 1.12, height: 0.52, baseY: 0.13 }, { size: 0.82, height: 0.48, baseY: 0.65 }, { size: 0.54, height: 0.43, baseY: 1.13 }];

  tierConfigs.forEach((tier, index) => {
    addTier(group, shape, frostingColor, tier.size, tier.height, tier.baseY, index === tierConfigs.length - 1 ? message : "", cream);
    addCreamPiping(group, shape, frostingColor, tier.size, tier.baseY, tier.height, pipingStyle);
    if (filling !== "None" && index < tierConfigs.length - 1) {
      addFillingBand(group, shape, fillingColors[filling] || "#f4dca8", tier.size, tier.baseY + tier.height);
    }
  });

  const topTier = tierConfigs[tierConfigs.length - 1];
  const topY = topTier.baseY + topTier.height + cakeTopOffset(shape);
  if (cream === "Chocolate ganache") {
    addGanacheDrips(group, shape, topTier.size, topTier.baseY, topTier.height);
  }
  addToppings(group, toppings, shape, topTier.size, topY);
  const flowerDecorations = ["Floral arrangement", "Seasonal flowers"].includes(topper)
    ? [...decorations, "Buttercream flowers"]
    : decorations;
  addFlowers(group, flowerDecorations, shape, topTier.size, topY);
  addHeartsAndStars(group, decorations, shape, topTier.size, topY);
  addCandlesAndTopper(group, topper, topperText, shape, topTier.size, topY);

  scene.add(group);
  return group;
}

const Cake3DStudio = forwardRef(function Cake3DStudio(
  { order, template = null, activeLibraryOption = "Layers", initialCustomization = null, onCustomizationChange },
  ref,
) {
  const canvasHostRef = useRef(null);
  const rendererRef = useRef(null);
  const sceneRef = useRef(null);
  const cameraRef = useRef(null);
  const cakeGroupRef = useRef(null);
  const [shape, setShape] = useState(() => initialCustomization?.cake_shape || template?.defaultCakeShape || "round");
  const [manualColor, setManualColor] = useState(() => initialCustomization?.cake_color || template?.defaultFrostingColor || "");
  const [layerCount, setLayerCount] = useState(
    () => initialCustomization?.cake_layers ?? (template?.defaultWeight === "2 kg" ? 2 : 1),
  );
  const [cream, setCream] = useState(
    () => initialCustomization?.cake_cream || template?.studioDefaults?.cream || "Buttercream",
  );
  const [filling, setFilling] = useState(
    () => initialCustomization?.cake_filling || template?.studioDefaults?.filling || "None",
  );
  const [toppings, setToppings] = useState(
    () => initialCustomization?.cake_toppings || template?.studioDefaults?.toppings || [],
  );
  const [decorations, setDecorations] = useState(
    () => initialCustomization?.cake_decorations || template?.studioDefaults?.decorations || [],
  );
  const [topper, setTopper] = useState(
    () => initialCustomization?.cake_topper || template?.studioDefaults?.topper || "None",
  );
  const [topperText, setTopperText] = useState(() => initialCustomization?.cake_topper_text || "");
  const [pipingStyle, setPipingStyle] = useState(
    () => initialCustomization?.cake_piping_style || template?.studioDefaults?.pipingStyle || "Classic rope",
  );
  const [weightOverride, setWeightOverride] = useState(() => initialCustomization?.cake_weight || "");
  const [flavorOverride, setFlavorOverride] = useState(() => initialCustomization?.cake_flavour || "");
  const [renderError, setRenderError] = useState("");

  const flavor = flavorOverride || template?.defaultFlavour || order?.cake_flavour || "";
  const design = order?.cake_design || "";
  const weight = weightOverride || template?.defaultWeight || order?.cake_weight || "1 kg";
  const message = initialCustomization?.cake_inscription || order?.cake_message || "";
  const inferredColor = inferFrostingColor(flavor, design);
  const color = manualColor || inferredColor;
  const candleSelection = topper.toLowerCase().includes("candle") ? topper : "None";
  const price = useMemo(
    () => estimateCakePrice({ flavor, weight, design, shape }),
    [flavor, weight, design, shape],
  );

  useImperativeHandle(ref, () => ({
    getSnapshot() {
      const renderer = rendererRef.current;
      const scene = sceneRef.current;
      const camera = cameraRef.current;
      if (!renderer || !scene || !camera) return null;
      renderer.render(scene, camera);
      return renderer.domElement.toDataURL("image/png");
    },
  }), []);

  useEffect(() => {
    const host = canvasHostRef.current;
    if (!host) return undefined;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        preserveDrawingBuffer: true,
      });
    } catch {
      setRenderError("3D preview is unavailable in this browser. You can still confirm your order.");
      return undefined;
    }

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#fbf8f2");
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100);
    camera.position.set(3.2, 3.15, 4.8);

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    renderer.domElement.className = "cake3d-canvas";
    renderer.domElement.setAttribute("aria-label", "Rotatable 3D cake preview");
    host.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.055;
    controls.enablePan = false;
    controls.minDistance = 3.2;
    controls.maxDistance = 8;
    controls.minPolarAngle = 0.55;
    controls.maxPolarAngle = Math.PI / 2.05;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.55;
    controls.target.set(0, 0.95, 0);

    scene.add(new THREE.HemisphereLight("#fff9ee", "#b8a18e", 2.1));
    const keyLight = new THREE.DirectionalLight("#fff2db", 3.6);
    keyLight.position.set(3.5, 6, 4);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.left = -3;
    keyLight.shadow.camera.right = 3;
    keyLight.shadow.camera.top = 4;
    keyLight.shadow.camera.bottom = -3;
    keyLight.shadow.bias = -0.00015;
    scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight("#e4e9ff", 1.25);
    fillLight.position.set(-4, 3, -2);
    scene.add(fillLight);
    const rimLight = new THREE.DirectionalLight("#ffe0c0", 1.05);
    rimLight.position.set(-2, 4, 4);
    scene.add(rimLight);

    const ground = new THREE.Mesh(
      new THREE.CircleGeometry(5, 64),
      new THREE.MeshStandardMaterial({ color: "#f7f0e5", roughness: 0.88 }),
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.018;
    ground.receiveShadow = true;
    scene.add(ground);

    const resize = () => {
      const width = Math.max(host.clientWidth, 1);
      const height = Math.max(host.clientHeight, 1);
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    resize();

    renderer.setAnimationLoop(() => {
      controls.update();
      renderer.render(scene, camera);
    });

    rendererRef.current = renderer;
    sceneRef.current = scene;
    cameraRef.current = camera;
    setRenderError("");

    return () => {
      observer.disconnect();
      renderer.setAnimationLoop(null);
      controls.dispose();
      disposeGroup(cakeGroupRef.current);
      cakeGroupRef.current = null;
      renderer.dispose();
      renderer.domElement.remove();
      rendererRef.current = null;
      sceneRef.current = null;
      cameraRef.current = null;
    };
  }, []);

  const hasInitialCustomization = initialCustomization !== null;
  useEffect(() => {
    if (!template || hasInitialCustomization) return;
    setShape(template.defaultCakeShape);
    setManualColor(template.defaultFrostingColor);
    setLayerCount(weightInKg(template.defaultWeight) >= 2 ? 2 : 1);
    const defaults = template.studioDefaults || {};
    setCream(defaults.cream || "Buttercream");
    setFilling(defaults.filling || "None");
    setToppings(defaults.toppings || []);
    setDecorations(defaults.decorations || []);
    setTopper(defaults.topper || "None");
    setTopperText(defaults.topperText || "");
    setPipingStyle(defaults.pipingStyle || "Classic rope");
  }, [template?.id, hasInitialCustomization]);

  useEffect(() => {
    if (!sceneRef.current) return undefined;
    disposeGroup(cakeGroupRef.current);
    if (cakeGroupRef.current) sceneRef.current.remove(cakeGroupRef.current);
    cakeGroupRef.current = buildCake(
      sceneRef.current,
      shape,
      color,
      message,
      layerCount,
      cream,
      filling,
      toppings,
      decorations,
      topper,
      topperText,
      pipingStyle,
    );
    return undefined;
  }, [shape, color, message, layerCount, cream, filling, toppings, decorations, topper, topperText, pipingStyle]);

  useEffect(() => {
    onCustomizationChange?.({
      cake_shape: shape,
      cake_color: color,
      cake_weight: weight,
      cake_flavour: flavor,
      cake_layers: layerCount,
      cake_cream: cream,
      cake_filling: filling,
      cake_toppings: toppings,
      cake_decorations: decorations,
      cake_candles: candleSelection,
      cake_topper: topper,
      cake_topper_text: topperText,
      cake_inscription: message,
      cake_piping_style: pipingStyle,
      cake_id: template?.recommendationCakeId || order?.cake_id || null,
      cake_template_id: template?.id || null,
      cake_template_name: template?.cakeName || null,
      cake_decoration_settings: template?.defaultDecorationSettings || null,
      estimated_price: price.total_price,
      price_breakdown: price,
    });
  }, [shape, color, flavor, weight, layerCount, cream, filling, toppings, decorations, topper, topperText, message, pipingStyle, template, price, onCustomizationChange]);

  return (
    <section className="cake3d-studio" aria-labelledby="cake3d-title">
      <header className="cake3d-heading">
        <div>
          <p className="cake3d-eyebrow">MAKE IT YOURS</p>
          <h2 id="cake3d-title">3D cake studio</h2>
          <p>{template?.recommendationCakeName || template?.cakeName || order?.cake_type || "Your cake"}{flavor ? ` · ${flavor}` : ""}{weight ? ` · ${weight}` : ""}</p>
        </div>
        <span className="cake3d-tier-toggle">{layerCount} {layerCount === 1 ? "layer" : "layers"}</span>
      </header>

      <div className="cake3d-layout">
        <div className="cake3d-stage">
          <div className="cake3d-canvas-host" ref={canvasHostRef} />
          {renderError && <p className="cake3d-render-error" role="status">{renderError}</p>}
          <span className="cake3d-orbit-hint">Drag to rotate · Scroll to zoom</span>
        </div>

        <aside className="cake3d-controls">
          {activeLibraryOption === "Layers" && (
            <>
              <div className="cake3d-control-group">
                <h3>Cake shape</h3>
                <div className="cake3d-shapes">
                  {["round", "square", "heart"].map((item) => (
                    <button className={shape === item ? "selected" : ""} key={item} onClick={() => setShape(item)} type="button" aria-pressed={shape === item}>
                      <span className={`shape-icon shape-${item}`} aria-hidden="true" />
                      {item.charAt(0).toUpperCase() + item.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="cake3d-control-group">
                <h3>Weight</h3>
                <div className="cake3d-choice-row">
                  {["0.5 kg", "1 kg", "1.5 kg", "2 kg", "3 kg"].map((item) => (
                    <button className={weight === item ? "selected" : ""} key={item} onClick={() => setWeightOverride(item)} type="button" aria-pressed={weight === item}>{item}</button>
                  ))}
                </div>
              </div>
              <div className="cake3d-control-group">
                <h3>Layers</h3>
                <div className="cake3d-choice-row">
                  {[1, 2, 3].map((count) => (
                    <button className={layerCount === count ? "selected" : ""} key={count} onClick={() => setLayerCount(count)} type="button" aria-pressed={layerCount === count}>{count} {count === 1 ? "layer" : "layers"}</button>
                  ))}
                </div>
              </div>
            </>
          )}

          {activeLibraryOption === "Cream & frosting" && (
            <>
              <div className="cake3d-control-group">
                <h3>Flavour</h3>
                <div className="cake3d-choice-list">
                  {["Chocolate", "Red Velvet", "Strawberry", "Butterscotch", "Vanilla", "Black Forest", "Pineapple"].map((item) => (
                    <button className={flavor === item ? "selected" : ""} key={item} onClick={() => setFlavorOverride(item)} type="button" aria-pressed={flavor === item}>{item}</button>
                  ))}
                </div>
              </div>
              <div className="cake3d-control-group">
                <h3>Cream &amp; frosting</h3>
                <div className="cake3d-choice-list">
                  {["Buttercream", "Whipped cream", "Chocolate ganache", "Cream cheese frosting"].map((item) => (
                    <button className={cream === item ? "selected" : ""} key={item} onClick={() => setCream(item)} type="button" aria-pressed={cream === item}>{item}</button>
                  ))}
                </div>
              </div>
              <div className="cake3d-control-group">
                <h3>Border piping</h3>
                <div className="cake3d-choice-list">
                  {["Classic rope", "Shell border", "Pearl border", "Smooth edge"].map((item) => (
                    <button className={pipingStyle === item ? "selected" : ""} key={item} onClick={() => setPipingStyle(item)} type="button" aria-pressed={pipingStyle === item}>{item}</button>
                  ))}
                </div>
              </div>
              <div className="cake3d-control-group">
                <h3>Frosting colour</h3>
                <div className="cake3d-colors">
                  {FROSTING_COLORS.map((item) => (
                    <button className={color === item.value ? "selected" : ""} key={item.value} onClick={() => setManualColor(item.value)} style={{ "--swatch-color": item.value }} title={item.name} type="button" aria-label={item.name} aria-pressed={color === item.value} />
                  ))}
                  <button className={`cake3d-auto-color ${manualColor ? "" : "selected"}`} onClick={() => setManualColor("")} type="button" aria-pressed={!manualColor}>Auto</button>
                </div>
                <p className="cake3d-color-note">{FROSTING_COLORS.find((item) => item.value === color)?.name || "Custom colour"} · {color}</p>
              </div>
            </>
          )}

          {activeLibraryOption === "Fillings" && (
            <div className="cake3d-control-group">
              <h3>Visible filling</h3>
              <div className="cake3d-choice-list">
                {["None", "Chocolate", "Strawberry", "Vanilla", "Butterscotch", "Fruit filling"].map((item) => (
                  <button className={filling === item ? "selected" : ""} key={item} onClick={() => setFilling(item)} type="button" aria-pressed={filling === item}>{item}</button>
                ))}
              </div>
              {layerCount === 1 && <p className="cake3d-unavailable-note">Visible filling appears between tiers. Choose 2 or 3 layers.</p>}
            </div>
          )}

          {activeLibraryOption === "Toppings" && (
            <div className="cake3d-control-group">
              <h3>Toppings</h3>
              <div className="cake3d-choice-list cake3d-choice-grid">
                {["Chocolate chips", "Sprinkles", "Fresh strawberries", "Cherries", "Blueberries", "Chocolate pieces"].map((item) => {
                  const selected = toppings.includes(item);
                  return (
                    <button className={selected ? "selected" : ""} key={item} onClick={() => setToppings((current) => selected ? current.filter((value) => value !== item) : [...current, item])} type="button" aria-pressed={selected}>{item}</button>
                  );
                })}
              </div>
            </div>
          )}

          {activeLibraryOption === "Decorations" && (
            <div className="cake3d-control-group">
              <h3>Decorations</h3>
              <div className="cake3d-choice-list cake3d-choice-grid">
                {["Buttercream flowers", "Roses", "Stars", "Hearts", "Birthday decorations", "Wedding decorations", "Kids' themed decorations"].map((item) => {
                  const selected = decorations.includes(item);
                  return (
                    <button className={selected ? "selected" : ""} key={item} onClick={() => setDecorations((current) => selected ? current.filter((value) => value !== item) : [...current, item])} type="button" aria-pressed={selected}>{item}</button>
                  );
                })}
              </div>
            </div>
          )}

          {activeLibraryOption === "Candles & toppers" && (
            <div className="cake3d-control-group">
              <h3>Candles &amp; toppers</h3>
              <div className="cake3d-choice-list">
                {["None", "Birthday candles", "Number candles", "Celebration candles", "Happy Birthday topper", "Name topper", "Custom text topper", "Floral arrangement", "Paired hearts", "Anniversary plaque", "Unicorn horn", "Rocket", "Seasonal flowers"].map((item) => (
                  <button className={topper === item ? "selected" : ""} key={item} onClick={() => setTopper(item)} type="button" aria-pressed={topper === item}>{item}</button>
                ))}
              </div>
              {["Name topper", "Custom text topper"].includes(topper) && (
                <label className="cake3d-text-input">
                  <span>Topper text</span>
                  <input value={topperText} onChange={(event) => setTopperText(event.target.value)} maxLength={24} placeholder="Enter topper text" />
                </label>
              )}
            </div>
          )}

          <div className="cake3d-design-note">
            <span>Inscription</span>
            <strong>{message || "Add a cake message in your order"}</strong>
          </div>
          {template && (
            <div className="cake3d-design-note">
              <span>{hasInitialCustomization ? "Selected customization" : `${template.category} template decorations`}</span>
              <strong>
                {hasInitialCustomization
                  ? [
                    `Cream: ${cream}`,
                    `Frosting: ${color}`,
                    `Filling: ${filling}`,
                    `Toppings: ${toppings.length ? toppings.join(", ") : "None"}`,
                    `Decorations: ${decorations.length ? decorations.join(", ") : "None"}`,
                    `Topper: ${topper}${topperText ? ` (${topperText})` : ""}`,
                  ].join(" · ")
                  : Object.values(template.defaultDecorationSettings).join(" · ")}
              </strong>
            </div>
          )}
        </aside>
      </div>

      <div className="cake3d-price-bar" aria-live="polite">
        <div className="cake3d-price-lines">
          <span>Base cake <strong>₹{price.base_price.toLocaleString("en-IN")}</strong></span>
          <span>Shape <strong>+₹{price.shape_addon.toLocaleString("en-IN")}</strong></span>
          <span>Custom design <strong>+₹{price.custom_design_addon.toLocaleString("en-IN")}</strong></span>
        </div>
        <div className="cake3d-price-total">
          <span>Estimated total</span>
          <strong>₹{price.total_price.toLocaleString("en-IN")}</strong>
          <small>Final price confirmed by the bakery</small>
        </div>
      </div>
    </section>
  );
});

export default Cake3DStudio;
