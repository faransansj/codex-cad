"use client";

import { OrbitControls, Stage } from "@react-three/drei";
import { Canvas, useLoader, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Plane, Vector3 } from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

type StlPart = {
  name: string;
  url: string;
  color?: string;
};

type Axis = "X" | "Y" | "Z";
type CameraView = "home" | "front" | "back" | "left" | "right" | "top" | "bottom" | "iso";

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
  part: StlPart;
  opacity: number;
  transparent: boolean;
  clippingPlanes: Plane[];
  offsetY: number;
}) {
  const url = part.url;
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
  cameraView,
  exploded,
  explosionDistance,
}: {
  parts: StlPart[];
  opacity: number;
  transparent: boolean;
  sectionEnabled: boolean;
  sectionAxis: Axis;
  sectionPosition: number;
  resetSignal: number;
  cameraView: CameraView;
  exploded: boolean;
  explosionDistance: number;
}) {
  const controlsRef = useRef<any>(null);
  const { camera } = useThree();
  const clippingPlanes = useMemo(
    () => (sectionEnabled ? [planeFor(sectionAxis, sectionPosition)] : []),
    [sectionAxis, sectionEnabled, sectionPosition],
  );

  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.reset();
    }
  }, [resetSignal]);

  useEffect(() => {
    const positions: Record<CameraView, [number, number, number]> = {
      home: [90, 90, 70],
      iso: [90, 90, 70],
      front: [0, 0, 120],
      back: [0, 0, -120],
      left: [-120, 0, 0],
      right: [120, 0, 0],
      top: [0, 120, 0],
      bottom: [0, -120, 0],
    };
    camera.position.set(...positions[cameraView]);
    camera.up.set(0, 1, 0);
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    if (controlsRef.current) {
      controlsRef.current.target.set(0, 0, 0);
      controlsRef.current.update();
    }
  }, [camera, cameraView]);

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
              key={part.name}
              part={part}
              opacity={opacity}
              transparent={transparent}
              clippingPlanes={clippingPlanes}
              offsetY={exploded && part.name === "lid" ? explosionDistance : 0}
            />
          ))}
        </Stage>
      </Suspense>
      <OrbitControls ref={controlsRef} makeDefault enablePan enableZoom enableRotate />
    </>
  );
}

export default function StlViewer({ url, parts }: { url?: string; parts?: StlPart[] }) {
  const modelParts = parts ?? (url ? [{ name: "full_model", url }] : []);
  const hasBase = modelParts.some((part) => part.name === "base");
  const hasLid = modelParts.some((part) => part.name === "lid");
  const hasFullModel = modelParts.some((part) => part.name === "full_model");
  const [partMode, setPartMode] = useState(hasFullModel ? "full_model" : "all");
  const [transparent, setTransparent] = useState(false);
  const [opacity, setOpacity] = useState(0.45);
  const [sectionEnabled, setSectionEnabled] = useState(false);
  const [sectionAxis, setSectionAxis] = useState<Axis>("Z");
  const [sectionPosition, setSectionPosition] = useState(0);
  const [resetSignal, setResetSignal] = useState(0);
  const [cameraView, setCameraView] = useState<CameraView>("home");
  const [exploded, setExploded] = useState(false);
  const [explosionDistance, setExplosionDistance] = useState(24);
  const displayedParts = useMemo(() => {
    if (partMode === "base") return modelParts.filter((part) => part.name === "base");
    if (partMode === "lid") return modelParts.filter((part) => part.name === "lid");
    if (partMode === "base_lid") return modelParts.filter((part) => part.name === "base" || part.name === "lid");
    if (partMode === "full_model") {
      const full = modelParts.filter((part) => part.name === "full_model");
      return full.length ? full : modelParts;
    }
    return modelParts;
  }, [modelParts, partMode]);
  const canInspectParts = hasBase && hasLid;

  return (
    <div className="viewer-shell">
      <div className="viewer-controls">
        {canInspectParts && (
          <label>
            Model
            <select value={partMode} onChange={(event) => setPartMode(event.target.value)}>
              {hasFullModel && <option value="full_model">Full model</option>}
              <option value="base">Base only</option>
              <option value="lid">Lid only</option>
              <option value="base_lid">Base + lid</option>
            </select>
          </label>
        )}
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
        {canInspectParts && displayedParts.length > 1 && (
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
      <div className="viewer">
        <div className="view-cube" aria-label="Camera orientation">
          <button onClick={() => setCameraView("top")}>Top</button>
          <div>
            <button onClick={() => setCameraView("left")}>L</button>
            <button onClick={() => setCameraView("front")}>Front</button>
            <button onClick={() => setCameraView("right")}>R</button>
          </div>
          <div>
            <button onClick={() => setCameraView("back")}>Back</button>
            <button onClick={() => setCameraView("bottom")}>Bottom</button>
          </div>
          <button title="Isometric" onClick={() => setCameraView("iso")}>Iso</button>
          <button
            title="Reset camera"
            onClick={() => {
              setCameraView("home");
              setResetSignal((value) => value + 1);
            }}
          >
            Home
          </button>
        </div>
        <Canvas camera={{ position: [90, 90, 70], fov: 45 }} gl={{ localClippingEnabled: true }}>
          <Scene
            parts={displayedParts}
            opacity={opacity}
            transparent={transparent}
            sectionEnabled={sectionEnabled}
            sectionAxis={sectionAxis}
            sectionPosition={sectionPosition}
            resetSignal={resetSignal}
            cameraView={cameraView}
            exploded={exploded}
            explosionDistance={explosionDistance}
          />
        </Canvas>
      </div>
    </div>
  );
}
