"use client";

import { OrbitControls, Stage } from "@react-three/drei";
import { Canvas, useLoader } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Plane, Vector3 } from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

type StlPart = {
  id?: string;
  name?: string;
  label?: string;
  url?: string;
  stlUrl?: string;
  stepUrl?: string;
  kind?: "full" | "part";
  color?: string;
};

type Axis = "X" | "Y" | "Z";
type ViewerMode = {
  id: string;
  label: string;
  parts: NormalizedPart[];
};
type NormalizedPart = {
  id: string;
  label: string;
  stlUrl: string;
  stepUrl?: string;
  kind: "full" | "part";
  color?: string;
};

function planeFor(axis: Axis, positionMm: number) {
  const normal =
    axis === "X" ? new Vector3(1, 0, 0) : axis === "Y" ? new Vector3(0, 1, 0) : new Vector3(0, 0, 1);
  return new Plane(normal, -positionMm);
}

function MeshPart({
  part,
  opacity,
  transparent,
  clippingPlanes,
  offsetY,
}: {
  part: NormalizedPart;
  opacity: number;
  transparent: boolean;
  clippingPlanes: Plane[];
  offsetY: number;
}) {
  const url = part.stlUrl;
  const geometry = useLoader(STLLoader, url);
  geometry.computeVertexNormals();
  return (
    <mesh geometry={geometry} rotation={[-Math.PI / 2, 0, 0]} position={[0, offsetY, 0]}>
      <meshStandardMaterial
        color={part.color ?? "#c7d2fe"}
        metalness={0.05}
        roughness={0.55}
        transparent={transparent || opacity < 1}
        opacity={transparent ? opacity : 1}
        clippingPlanes={clippingPlanes}
        clipShadows
        side={2}
      />
    </mesh>
  );
}

function Scene({
  parts,
  opacity,
  transparent,
  sectionEnabled,
  sectionAxis,
  sectionPosition,
  resetSignal,
  exploded,
  explosionDistance,
}: {
  parts: NormalizedPart[];
  opacity: number;
  transparent: boolean;
  sectionEnabled: boolean;
  sectionAxis: Axis;
  sectionPosition: number;
  resetSignal: number;
  exploded: boolean;
  explosionDistance: number;
}) {
  const controlsRef = useRef<any>(null);
  const clippingPlanes = useMemo(
    () => (sectionEnabled ? [planeFor(sectionAxis, sectionPosition)] : []),
    [sectionAxis, sectionEnabled, sectionPosition],
  );

  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.reset();
    }
  }, [resetSignal]);

  return (
    <>
      <color attach="background" args={["#eef2f7"]} />
      <gridHelper args={[160, 16]} />
      <axesHelper args={[60]} />
      <ambientLight intensity={0.5} />
      <Suspense fallback={null}>
        <Stage adjustCamera intensity={0.7} environment="city">
          {parts.map((part) => (
            <MeshPart
              key={part.id}
              part={part}
              opacity={opacity}
              transparent={transparent}
              clippingPlanes={clippingPlanes}
              offsetY={exploded && part.id === "lid" ? explosionDistance : 0}
            />
          ))}
        </Stage>
      </Suspense>
      <OrbitControls ref={controlsRef} makeDefault enablePan enableZoom enableRotate />
    </>
  );
}

function normalizeParts(url?: string, parts?: StlPart[]): NormalizedPart[] {
  if (parts?.length) {
    const normalized: Array<NormalizedPart | null> = parts.map((part) => {
        const id = part.id ?? part.name;
        const stlUrl = part.stlUrl ?? part.url;
        if (!id || !stlUrl) return null;
        const normalizedPart: NormalizedPart = {
          id,
          label: part.label ?? labelForPart(id),
          stlUrl,
          kind: part.kind ?? (id === "full_model" || id === "model" ? "full" : "part"),
          color: part.color,
        };
        if (part.stepUrl) normalizedPart.stepUrl = part.stepUrl;
        return normalizedPart;
      });
    return normalized.filter((part): part is NormalizedPart => part !== null);
  }

  return url
    ? [
        {
          id: "model",
          label: "Full Model",
          stlUrl: url,
          kind: "full",
          color: "#c7d2fe",
        },
      ]
    : [];
}

function labelForPart(id: string) {
  if (id === "full_model" || id === "model") return "Full Model";
  if (id === "base") return "Base";
  if (id === "lid") return "Lid";
  return id.replace(/_/g, " ");
}

function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

export default function StlViewer({ url, parts }: { url?: string; parts?: StlPart[] }) {
  const modelParts = useMemo(() => normalizeParts(url, parts), [parts, url]);
  const [webglReady, setWebglReady] = useState<boolean | null>(null);
  const hasBase = modelParts.some((part) => part.id === "base");
  const hasLid = modelParts.some((part) => part.id === "lid");
  const fullModel = modelParts.find((part) => part.id === "full_model" || part.id === "model");
  const modes = useMemo<ViewerMode[]>(() => {
    const available: ViewerMode[] = [];
    if (fullModel) available.push({ id: fullModel.id, label: fullModel.label, parts: [fullModel] });
    for (const part of modelParts.filter((item) => item.kind === "part")) {
      available.push({ id: part.id, label: `${part.label} only`, parts: [part] });
    }
    const base = modelParts.find((part) => part.id === "base");
    const lid = modelParts.find((part) => part.id === "lid");
    if (base && lid) available.push({ id: "base_lid", label: "Base + lid", parts: [base, lid] });
    return available.length ? available : [{ id: "all", label: "All available parts", parts: modelParts }];
  }, [fullModel, modelParts]);
  const [partMode, setPartMode] = useState(modes[0]?.id ?? "all");
  const [transparent, setTransparent] = useState(false);
  const [opacity, setOpacity] = useState(0.45);
  const [sectionEnabled, setSectionEnabled] = useState(false);
  const [sectionAxis, setSectionAxis] = useState<Axis>("Z");
  const [sectionPosition, setSectionPosition] = useState(0);
  const [resetSignal, setResetSignal] = useState(0);
  const [exploded, setExploded] = useState(false);
  const [explosionDistance, setExplosionDistance] = useState(24);
  useEffect(() => {
    setWebglReady(webglAvailable());
  }, []);

  useEffect(() => {
    if (!modes.some((mode) => mode.id === partMode)) {
      setPartMode(modes[0]?.id ?? "all");
    }
  }, [modes, partMode]);

  const selectedMode = modes.find((mode) => mode.id === partMode) ?? modes[0];
  const displayedParts = selectedMode?.parts ?? [];
  const selectedDownloadPart = displayedParts.length === 1 ? displayedParts[0] : fullModel ?? displayedParts[0];
  const canExplode = hasBase && hasLid && partMode === "base_lid";

  if (!modelParts.length) {
    return <div className="viewer-fallback">No STL file is available for this run.</div>;
  }

  if (webglReady === false) {
    return (
      <div className="viewer-fallback">
        WebGL is not available in this browser/session. Use STL downloads or render previews instead.
      </div>
    );
  }

  return (
    <div className="viewer-shell">
      <div className="viewer-controls">
        {modes.length > 1 && (
          <label>
            Model
            <select value={partMode} onChange={(event) => setPartMode(event.target.value)}>
              {modes.map((mode) => (
                <option key={mode.id} value={mode.id}>
                  {mode.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="viewer-mode-summary">
          <span>Selected</span>
          <strong>{selectedMode?.label ?? "3D model"}</strong>
        </div>
        <label className="inline-control">
          <input type="checkbox" checked={transparent} onChange={(event) => setTransparent(event.target.checked)} />
          Transparent
        </label>
        <label>
          Opacity
          <input
            type="range"
            min="0.1"
            max="1"
            step="0.05"
            value={opacity}
            onChange={(event) => {
              setOpacity(Number(event.target.value));
              setTransparent(true);
            }}
          />
        </label>
        <label className="inline-control">
          <input
            type="checkbox"
            checked={sectionEnabled}
            onChange={(event) => setSectionEnabled(event.target.checked)}
          />
          Section
        </label>
        <label>
          Axis
          <select value={sectionAxis} onChange={(event) => setSectionAxis(event.target.value as Axis)}>
            <option>X</option>
            <option>Y</option>
            <option>Z</option>
          </select>
        </label>
        <label>
          Position
          <input
            type="range"
            min="-100"
            max="100"
            step="1"
            value={sectionPosition}
            onChange={(event) => setSectionPosition(Number(event.target.value))}
          />
        </label>
        <button type="button" className="secondary-button" onClick={() => setResetSignal((value) => value + 1)}>
          Reset camera
        </button>
        {canExplode && (
          <>
            <label className="inline-control">
              <input type="checkbox" checked={exploded} onChange={(event) => setExploded(event.target.checked)} />
              Exploded
            </label>
            <label>
              Explosion
              <input
                type="range"
                min="0"
                max="80"
                step="1"
                value={explosionDistance}
                onChange={(event) => setExplosionDistance(Number(event.target.value))}
              />
            </label>
          </>
        )}
      </div>
      <div className="nav">
        {selectedDownloadPart?.stlUrl && (
          <a className="button secondary-button" href={selectedDownloadPart.stlUrl}>
            Download selected STL
          </a>
        )}
        {selectedDownloadPart?.stepUrl && (
          <a className="button secondary-button" href={selectedDownloadPart.stepUrl}>
            Download selected STEP
          </a>
        )}
        <a className="button secondary-button" href="#render-previews">
          Open render preview section
        </a>
      </div>
      <div className="viewer">
        {webglReady === null ? (
          <div className="viewer-fallback">Checking WebGL...</div>
        ) : (
          <Canvas camera={{ position: [90, 90, 70], fov: 45 }} gl={{ localClippingEnabled: true }}>
            <Scene
              parts={displayedParts}
              opacity={opacity}
              transparent={transparent}
              sectionEnabled={sectionEnabled}
              sectionAxis={sectionAxis}
              sectionPosition={sectionPosition}
              resetSignal={resetSignal}
              exploded={exploded}
              explosionDistance={explosionDistance}
            />
          </Canvas>
        )}
      </div>
    </div>
  );
}
