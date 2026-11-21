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

function addTier(group, shape, color, size, height, baseY, message, topTier) {
  const bodyGeometry = createCakeBodyGeometry(shape, size, height);
  const bodyMaterial = new THREE.MeshStandardMaterial({
    color,
    roughness: 0.64,
    metalness: 0.01,
  });
  const body = new THREE.Mesh(bodyGeometry, bodyMaterial);
  body.castShadow = true;
  body.receiveShadow = true;
  body.position.y = shape === "round" ? baseY + height / 2 : baseY + 0.035;
  group.add(body);

  const topGeometry = createCakeTopGeometry(shape, size);
  const texture = makeInscriptionTexture(message, color);
  if (texture) {
    const top = new THREE.Mesh(
      topGeometry,
      new THREE.MeshBasicMaterial({
        map: texture,
        transparent: true,
        depthWrite: false,
        toneMapped: false,
      }),
    );
    top.material.needsUpdate = true;
    top.position.y = baseY + height + 0.04;
    group.add(top);
  } else {
    topGeometry.dispose();
  }

  const pearls = new THREE.SphereGeometry(0.045, 10, 8);
  const pearlMaterial = new THREE.MeshStandardMaterial({ color: "#fff5e4", roughness: 0.36 });
  const points = cakePerimeterPoints(shape, size * 0.94, topTier ? 26 : 34);
  points.forEach((point) => {
    const pearl = new THREE.Mesh(pearls, pearlMaterial);
    pearl.position.set(point.x, baseY + height + 0.035, -point.y);
    pearl.castShadow = true;
    group.add(pearl);
  });

  if (topTier) {
    const candleMaterial = new THREE.MeshStandardMaterial({ color: "#f7e6c6", roughness: 0.42 });
    const flameMaterial = new THREE.MeshStandardMaterial({
      color: "#ffbd55",
      emissive: "#ef8b27",
      emissiveIntensity: 0.7,
    });
    const candleTop = baseY + height + 0.045;
    [
      [-size * 0.44, -size * 0.48],
      [0, -size * 0.62],
      [size * 0.44, -size * 0.48],
    ].forEach(([x, z], index) => {
      const candle = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.04, 0.28, 12), candleMaterial);
      candle.position.set(x, candleTop + 0.14, z);
      candle.castShadow = true;
      group.add(candle);
      const flame = new THREE.Mesh(new THREE.ConeGeometry(0.055, 0.15, 12), flameMaterial);
      flame.position.set(x, candleTop + 0.36, z);
      flame.rotation.z = index === 1 ? 0 : (index - 1) * 0.08;
      group.add(flame);
    });
  }
}

function buildCake(scene, shape, color, message, twoTier) {
  const group = new THREE.Group();
  const plate = new THREE.Mesh(
    new THREE.CylinderGeometry(1.48, 1.48, 0.12, 64),
    new THREE.MeshStandardMaterial({ color: "#f4e9db", roughness: 0.43 }),
  );
  plate.position.y = 0.06;
  plate.receiveShadow = true;
  group.add(plate);

  if (twoTier) {
    addTier(group, shape, color, 1.14, 0.7, 0.12, "", false);
    addTier(group, shape, color, 0.76, 0.54, 0.82, message, true);
  } else {
    addTier(group, shape, color, 1.13, 1.04, 0.12, message, true);
  }

  scene.add(group);
  return group;
}

const Cake3DStudio = forwardRef(function Cake3DStudio(
  { order, onCustomizationChange },
  ref,
) {
  const canvasHostRef = useRef(null);
  const rendererRef = useRef(null);
  const sceneRef = useRef(null);
  const cameraRef = useRef(null);
  const cakeGroupRef = useRef(null);
  const [shape, setShape] = useState("round");
  const [manualColor, setManualColor] = useState("");
  const [twoTier, setTwoTier] = useState(false);
  const [renderError, setRenderError] = useState("");

  const flavor = order?.cake_flavour || "";
  const design = order?.cake_design || "";
  const weight = order?.cake_weight || "1 kg";
  const message = order?.cake_message || "";
  const inferredColor = inferFrostingColor(flavor, design);
  const color = manualColor || inferredColor;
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
    const keyLight = new THREE.DirectionalLight("#fff5e4", 3.1);
    keyLight.position.set(3.5, 6, 4);
    keyLight.castShadow = true;
    scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight("#d9e8ff", 1.15);
    fillLight.position.set(-4, 3, -2);
    scene.add(fillLight);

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

  useEffect(() => {
    setTwoTier(weightInKg(weight) >= 2);
  }, [weight]);

  useEffect(() => {
    if (!sceneRef.current) return undefined;
    disposeGroup(cakeGroupRef.current);
    if (cakeGroupRef.current) sceneRef.current.remove(cakeGroupRef.current);
    cakeGroupRef.current = buildCake(sceneRef.current, shape, color, message, twoTier);
    return undefined;
  }, [shape, color, message, twoTier]);

  useEffect(() => {
    onCustomizationChange?.({
      cake_shape: shape,
      cake_color: color,
      estimated_price: price.total_price,
      price_breakdown: price,
    });
  }, [shape, color, price, onCustomizationChange]);

  return (
    <section className="cake3d-studio" aria-labelledby="cake3d-title">
      <header className="cake3d-heading">
        <div>
          <p className="cake3d-eyebrow">MAKE IT YOURS</p>
          <h2 id="cake3d-title">3D cake studio</h2>
          <p>{order?.cake_type || "Your cake"}{flavor ? ` · ${flavor}` : ""}{weight ? ` · ${weight}` : ""}</p>
        </div>
        <label className="cake3d-tier-toggle">
          <input type="checkbox" checked={twoTier} onChange={(event) => setTwoTier(event.target.checked)} />
          <span>Two tiers</span>
        </label>
      </header>

      <div className="cake3d-layout">
        <div className="cake3d-stage">
          <div className="cake3d-canvas-host" ref={canvasHostRef} />
          {renderError && <p className="cake3d-render-error" role="status">{renderError}</p>}
          <span className="cake3d-orbit-hint">Drag to rotate · Scroll to zoom</span>
        </div>

        <aside className="cake3d-controls">
          <div className="cake3d-control-group">
            <h3>Cake shape</h3>
            <div className="cake3d-shapes">
              {["round", "square", "heart"].map((item) => (
                <button
                  className={shape === item ? "selected" : ""}
                  key={item}
                  onClick={() => setShape(item)}
                  type="button"
                  aria-pressed={shape === item}
                >
                  <span className={`shape-icon shape-${item}`} aria-hidden="true" />
                  {item.charAt(0).toUpperCase() + item.slice(1)}
                </button>
              ))}
            </div>
          </div>

          <div className="cake3d-control-group">
            <h3>Frosting color</h3>
            <div className="cake3d-colors">
              {FROSTING_COLORS.map((item) => (
                <button
                  className={color === item.value ? "selected" : ""}
                  key={item.value}
                  onClick={() => setManualColor(item.value)}
                  style={{ "--swatch-color": item.value }}
                  title={item.name}
                  type="button"
                  aria-label={item.name}
                  aria-pressed={color === item.value}
                />
              ))}
              <button
                className={`cake3d-auto-color ${manualColor ? "" : "selected"}`}
                onClick={() => setManualColor("")}
                type="button"
                aria-pressed={!manualColor}
              >
                Auto
              </button>
            </div>
            <p className="cake3d-color-note">{FROSTING_COLORS.find((item) => item.value === color)?.name || "Custom color"} · {color}</p>
          </div>

          <div className="cake3d-design-note">
            <span>Inscription</span>
            <strong>{message || "Add a cake message in your order"}</strong>
          </div>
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
