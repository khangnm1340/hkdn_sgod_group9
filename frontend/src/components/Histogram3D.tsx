import { RotateCcw } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { Histogram3DDataset } from '../api/tasks';

export type Chart3DType = 'histogram' | 'scatter';

export interface SelectedHistogramCell {
  id: string;
  xIndex: number;
  zIndex: number;
  xLabel: string;
  zLabel: string;
  value: number;
  valueDisplay?: string;
  percent?: number;
  sampleName?: string;
  color: string;
}

interface TooltipState {
  key: string;
  x: number;
  y: number;
  cell: SelectedHistogramCell;
}

interface Histogram3DProps {
  dataset: Histogram3DDataset;
  chartType: Chart3DType;
  selectedCell: SelectedHistogramCell | null;
  onSelectCell: (cell: SelectedHistogramCell | null) => void;
}

interface InteractiveUserData {
  id: string;
  kind: Chart3DType;
  xIndex: number;
  zIndex: number;
  xLabel: string;
  zLabel: string;
  value: number;
  valueDisplay?: string;
  percent?: number;
  sampleName?: string;
  color: string;
  targetHeight: number;
}

const DEFAULT_CAMERA_POS = new THREE.Vector3(10.8, 8.6, 11.4);
const DEFAULT_TARGET = new THREE.Vector3(0, 1.5, 0);

function createAxisLabelSprite(
  text: string,
  disposableTextures: THREE.Texture[],
  disposableMaterials: THREE.Material[],
  scale = 1.15,
): THREE.Sprite {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.font = '600 26px ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace';
    ctx.fillStyle = '#94a3b8';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, canvas.width / 2, canvas.height / 2);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  disposableTextures.push(texture);

  const mat = new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false });
  disposableMaterials.push(mat);

  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(scale * 1.6, scale * 0.4, 1);
  return sprite;
}

export function Histogram3D({
  dataset,
  chartType,
  selectedCell,
  onSelectCell,
}: Histogram3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const resetViewRef = useRef<(() => void) | null>(null);
  const onSelectRef = useRef(onSelectCell);
  const selectedIdRef = useRef<string | null>(selectedCell?.id ?? null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);
  const viewKey = `${dataset.mode}:${chartType}`;

  useEffect(() => {
    onSelectRef.current = onSelectCell;
  }, [onSelectCell]);

  useEffect(() => {
    selectedIdRef.current = selectedCell?.id ?? null;
  }, [selectedCell]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      container.innerHTML =
        '<div class="histogram3d__fallback" role="alert">WebGL is not available in this browser environment.</div>';
      return;
    }

    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 380);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100);
    camera.position.copy(DEFAULT_CAMERA_POS);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(DEFAULT_TARGET);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;
    controls.maxPolarAngle = Math.PI / 2 - 0.05;
    controls.minDistance = 6.5;
    controls.maxDistance = 26;
    controls.update();

    resetViewRef.current = () => {
      camera.position.copy(DEFAULT_CAMERA_POS);
      controls.target.copy(DEFAULT_TARGET);
      controls.update();
    };

    // Studio lighting
    const ambient = new THREE.AmbientLight('#dbeafe', 0.85);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight('#fff7ed', 1.35);
    keyLight.position.set(10, 18, 9);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 2;
    keyLight.shadow.camera.far = 42;
    const shadowBound = 10;
    keyLight.shadow.camera.left = -shadowBound;
    keyLight.shadow.camera.right = shadowBound;
    keyLight.shadow.camera.top = shadowBound;
    keyLight.shadow.camera.bottom = -shadowBound;
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight('#38bdf8', 0.65);
    rimLight.position.set(-10, 9, -8);
    scene.add(rimLight);

    const fillLight = new THREE.DirectionalLight('#f59e0b', 0.25);
    fillLight.position.set(8, 4, -10);
    scene.add(fillLight);

    // Dimensions
    const numZ = dataset.zLabels.length;
    const numX = dataset.xLabels.length;
    const spacingX = 1.62;
    const spacingZ = 1.72;
    const barWidth = 1.04;
    const barDepth = 1.04;
    const maxBarHeight = 5.4;

    const gridWidth = numX * spacingX + 1.5;
    const gridDepth = numZ * spacingZ + 1.5;
    const halfW = gridWidth / 2;
    const halfD = gridDepth / 2;

    const disposableGeometries: THREE.BufferGeometry[] = [];
    const disposableMaterials: THREE.Material[] = [];
    const disposableTextures: THREE.Texture[] = [];

    // Translucent dark-glass technical platform
    const baseGeo = new THREE.BoxGeometry(gridWidth, 0.16, gridDepth);
    const baseMat = new THREE.MeshStandardMaterial({
      color: '#11223a',
      roughness: 0.75,
      metalness: 0.2,
      transparent: true,
      opacity: 0.86,
    });
    disposableGeometries.push(baseGeo);
    disposableMaterials.push(baseMat);
    const baseMesh = new THREE.Mesh(baseGeo, baseMat);
    baseMesh.position.y = -0.08;
    baseMesh.receiveShadow = true;
    scene.add(baseMesh);

    const baseEdgeGeo = new THREE.EdgesGeometry(baseGeo);
    const baseEdgeMat = new THREE.LineBasicMaterial({
      color: '#476b99',
      transparent: true,
      opacity: 0.7,
    });
    disposableGeometries.push(baseEdgeGeo);
    disposableMaterials.push(baseEdgeMat);
    const baseEdge = new THREE.LineSegments(baseEdgeGeo, baseEdgeMat);
    baseEdge.position.y = -0.08;
    scene.add(baseEdge);

    // Technical grid lines matching platform rectangle
    const gridLinePoints: THREE.Vector3[] = [];
    const cols = numX * 2;
    const rows = numZ * 2;
    for (let i = 1; i < cols; i += 1) {
      const x = -halfW + (i / cols) * gridWidth;
      gridLinePoints.push(new THREE.Vector3(x, 0.01, -halfD), new THREE.Vector3(x, 0.01, halfD));
    }
    for (let j = 1; j < rows; j += 1) {
      const z = -halfD + (j / rows) * gridDepth;
      gridLinePoints.push(new THREE.Vector3(-halfW, 0.01, z), new THREE.Vector3(halfW, 0.01, z));
    }
    const gridGeo = new THREE.BufferGeometry().setFromPoints(gridLinePoints);
    const gridMat = new THREE.LineBasicMaterial({
      color: '#3b587d',
      transparent: true,
      opacity: 0.48,
    });
    disposableGeometries.push(gridGeo);
    disposableMaterials.push(gridMat);
    scene.add(new THREE.LineSegments(gridGeo, gridMat));

    const flatValues = dataset.values.flat();
    const maxValue = Math.max(1, ...flatValues);
    const total = Math.max(1, dataset.totalAnnotations);

    // Y-axis vertical guide + tick marks on left-back corner
    const yAxisX = -halfW - 0.12;
    const yAxisZ = -halfD - 0.12;
    const yAxisPts = [
      new THREE.Vector3(yAxisX, 0, yAxisZ),
      new THREE.Vector3(yAxisX, maxBarHeight + 0.3, yAxisZ),
    ];
    const ySteps = chartType === 'scatter' ? 5 : 4;
    for (let s = chartType === 'scatter' ? 0 : 1; s <= ySteps; s += 1) {
      const y = (s / ySteps) * maxBarHeight;
      yAxisPts.push(new THREE.Vector3(yAxisX - 0.16, y, yAxisZ), new THREE.Vector3(yAxisX, y, yAxisZ));
      const tickLabel =
        chartType === 'scatter'
          ? String(Math.round((s / ySteps) * 100))
          : String(Math.round((s / ySteps) * maxValue));
      const tickSprite = createAxisLabelSprite(
        tickLabel,
        disposableTextures,
        disposableMaterials,
        0.72,
      );
      tickSprite.position.set(yAxisX - 0.55, y, yAxisZ);
      scene.add(tickSprite);
    }
    const yAxisGeo = new THREE.BufferGeometry().setFromPoints(yAxisPts);
    const yAxisMat = new THREE.LineBasicMaterial({
      color: '#64748b',
      transparent: true,
      opacity: 0.75,
    });
    disposableGeometries.push(yAxisGeo);
    disposableMaterials.push(yAxisMat);
    scene.add(new THREE.LineSegments(yAxisGeo, yAxisMat));

    const startX = -((numX - 1) * spacingX) / 2;
    const startZ = -((numZ - 1) * spacingZ) / 2;

    // Axis labels along platform edges
    for (let x = 0; x < numX; x += 1) {
      const label = createAxisLabelSprite(
        dataset.xLabels[x] ?? `X${x + 1}`,
        disposableTextures,
        disposableMaterials,
        0.82,
      );
      label.position.set(startX + x * spacingX, 0.05, halfD + 0.65);
      scene.add(label);
    }

    for (let z = 0; z < numZ; z += 1) {
      const label = createAxisLabelSprite(
        dataset.zLabels[z] ?? `Z${z + 1}`,
        disposableTextures,
        disposableMaterials,
        0.85,
      );
      label.position.set(halfW + 0.9, 0.05, startZ + z * spacingZ);
      scene.add(label);
    }

    const interactiveMeshes: THREE.Mesh[] = [];
    const outlineMeshes = new Map<string, THREE.Object3D>();

    if (chartType === 'histogram') {
      const unitBoxGeo = new THREE.BoxGeometry(barWidth, 1, barDepth);
      unitBoxGeo.translate(0, 0.5, 0);
      const edgeGeo = new THREE.EdgesGeometry(unitBoxGeo);
      disposableGeometries.push(unitBoxGeo, edgeGeo);

      for (let z = 0; z < numZ; z += 1) {
        const colorHex = dataset.zColors[z] ?? '#38bdf8';
        for (let x = 0; x < numX; x += 1) {
          const value = dataset.values[z]?.[x] ?? 0;
          const targetHeight = value > 0 ? Math.max(0.22, (value / maxValue) * maxBarHeight) : 0.04;
          const mat = new THREE.MeshStandardMaterial({
            color: colorHex,
            roughness: 0.32,
            metalness: 0.12,
            transparent: value === 0,
            opacity: value === 0 ? 0.2 : 1,
            emissive: new THREE.Color('#000000'),
            emissiveIntensity: 0,
          });
          disposableMaterials.push(mat);

          const mesh = new THREE.Mesh(unitBoxGeo, mat);
          mesh.position.set(startX + x * spacingX, 0, startZ + z * spacingZ);
          mesh.scale.set(1, 0.001, 1);
          mesh.castShadow = true;
          mesh.receiveShadow = true;

          const id = `bar:${z}:${x}`;
          const userData: InteractiveUserData = {
            id,
            kind: 'histogram',
            xIndex: x,
            zIndex: z,
            xLabel: dataset.xLabels[x] ?? `X${x + 1}`,
            zLabel: dataset.zLabels[z] ?? `Z${z + 1}`,
            value,
            percent: Math.round((value / total) * 1000) / 10,
            color: colorHex,
            targetHeight,
          };
          mesh.userData = userData;
          scene.add(mesh);
          interactiveMeshes.push(mesh);

          const outlineMat = new THREE.LineBasicMaterial({
            color: '#ffffff',
            transparent: true,
            opacity: 0.92,
          });
          disposableMaterials.push(outlineMat);
          const outline = new THREE.LineSegments(edgeGeo, outlineMat);
          outline.visible = false;
          mesh.add(outline);
          outlineMeshes.set(id, outline);
        }
      }
    } else {
      // Back grid walls (left-back and right-back) to give 3D depth without drop-wires
      const wallLinePts: THREE.Vector3[] = [];
      const wallYSteps = 5;
      for (let s = 1; s <= wallYSteps; s += 1) {
        const y = (s / wallYSteps) * maxBarHeight;
        wallLinePts.push(
          new THREE.Vector3(-halfW, y, -halfD),
          new THREE.Vector3(halfW, y, -halfD),
          new THREE.Vector3(-halfW, y, -halfD),
          new THREE.Vector3(-halfW, y, halfD),
        );
      }
      for (let i = 0; i <= cols; i += 2) {
        const x = -halfW + (i / cols) * gridWidth;
        wallLinePts.push(
          new THREE.Vector3(x, 0, -halfD),
          new THREE.Vector3(x, maxBarHeight, -halfD),
        );
      }
      for (let j = 0; j <= rows; j += 2) {
        const z = -halfD + (j / rows) * gridDepth;
        wallLinePts.push(
          new THREE.Vector3(-halfW, 0, z),
          new THREE.Vector3(-halfW, maxBarHeight, z),
        );
      }
      const wallGeo = new THREE.BufferGeometry().setFromPoints(wallLinePts);
      const wallMat = new THREE.LineBasicMaterial({
        color: '#3b587d',
        transparent: true,
        opacity: 0.26,
      });
      disposableGeometries.push(wallGeo);
      disposableMaterials.push(wallMat);
      scene.add(new THREE.LineSegments(wallGeo, wallMat));

      // Translucent red threshold plane at 60% confidence
      const thresholdY = 0.6 * maxBarHeight;
      const planeGeo = new THREE.PlaneGeometry(gridWidth, gridDepth);
      planeGeo.rotateX(-Math.PI / 2);
      const planeMat = new THREE.MeshBasicMaterial({
        color: '#ef4444',
        transparent: true,
        opacity: 0.16,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      disposableGeometries.push(planeGeo);
      disposableMaterials.push(planeMat);
      const thresholdPlane = new THREE.Mesh(planeGeo, planeMat);
      thresholdPlane.position.y = thresholdY;
      scene.add(thresholdPlane);

      const planeBorderPts = [
        new THREE.Vector3(-halfW, thresholdY, -halfD),
        new THREE.Vector3(halfW, thresholdY, -halfD),
        new THREE.Vector3(halfW, thresholdY, halfD),
        new THREE.Vector3(-halfW, thresholdY, halfD),
        new THREE.Vector3(-halfW, thresholdY, -halfD),
      ];
      const planeBorderGeo = new THREE.BufferGeometry().setFromPoints(planeBorderPts);
      const planeBorderMat = new THREE.LineBasicMaterial({
        color: '#f87171',
        transparent: true,
        opacity: 0.45,
      });
      disposableGeometries.push(planeBorderGeo);
      disposableMaterials.push(planeBorderMat);
      scene.add(new THREE.Line(planeBorderGeo, planeBorderMat));

      // Floating 3D cubes (no vertical stems/wires)
      const cubeGeo = new THREE.BoxGeometry(0.26, 0.26, 0.26);
      const tempHaloBox = new THREE.BoxGeometry(0.34, 0.34, 0.34);
      const cubeEdgeGeo = new THREE.EdgesGeometry(tempHaloBox);
      tempHaloBox.dispose();
      disposableGeometries.push(cubeGeo, cubeEdgeGeo);

      const usableW = gridWidth - 1.4;
      const usableD = gridDepth - 1.4;

      for (const pt of dataset.scatterPoints) {
        const px = -usableW / 2 + pt.x * usableW;
        const py = Math.max(0.18, pt.y * maxBarHeight);
        const pz = -usableD / 2 + pt.z * usableD;

        const mat = new THREE.MeshStandardMaterial({
          color: pt.color,
          roughness: 0.3,
          metalness: 0.14,
          emissive: new THREE.Color(pt.color),
          emissiveIntensity: 0.18,
        });
        disposableMaterials.push(mat);

        const mesh = new THREE.Mesh(cubeGeo, mat);
        mesh.position.set(px, py, pz);
        mesh.scale.setScalar(0.001);
        mesh.castShadow = true;

        const userData: InteractiveUserData = {
          id: pt.id,
          kind: 'scatter',
          xIndex: Math.min(numX - 1, Math.floor(pt.x * numX)),
          zIndex: pt.zIndex,
          xLabel: pt.xDisplay,
          zLabel: pt.zLabel,
          value: Math.round(pt.y * 100),
          valueDisplay: pt.yDisplay,
          sampleName: pt.sampleName,
          color: pt.color,
          targetHeight: 1,
        };
        mesh.userData = userData;
        scene.add(mesh);
        interactiveMeshes.push(mesh);

        const outlineMat = new THREE.LineBasicMaterial({
          color: '#ffffff',
          transparent: true,
          opacity: 0.92,
        });
        disposableMaterials.push(outlineMat);
        const outline = new THREE.LineSegments(cubeEdgeGeo, outlineMat);
        outline.visible = false;
        mesh.add(outline);
        outlineMeshes.set(pt.id, outline);
      }
    }

    // Raycasting for hover + click
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let hoveredMesh: THREE.Mesh | null = null;
    let pointerDownPos: { x: number; y: number } | null = null;

    const getIntersectedMesh = (clientX: number, clientY: number): THREE.Mesh | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(interactiveMeshes, false);
      return hits.length > 0 ? (hits[0].object as THREE.Mesh) : null;
    };

    const toSelectedCell = (data: InteractiveUserData): SelectedHistogramCell => ({
      id: data.id,
      xIndex: data.xIndex,
      zIndex: data.zIndex,
      xLabel: data.xLabel,
      zLabel: data.zLabel,
      value: data.value,
      valueDisplay: data.valueDisplay,
      percent: data.percent,
      sampleName: data.sampleName,
      color: data.color,
    });

    const handlePointerMove = (event: PointerEvent) => {
      const hit = getIntersectedMesh(event.clientX, event.clientY);
      hoveredMesh = hit;
      renderer.domElement.style.cursor = hit ? 'pointer' : 'grab';

      if (hit) {
        const rect = container.getBoundingClientRect();
        const data = hit.userData as InteractiveUserData;
        setTooltip({
          key: `${dataset.mode}:${chartType}`,
          x: event.clientX - rect.left,
          y: event.clientY - rect.top,
          cell: toSelectedCell(data),
        });
      } else {
        setTooltip(null);
      }
    };

    const handlePointerDown = (event: PointerEvent) => {
      pointerDownPos = { x: event.clientX, y: event.clientY };
    };

    const handlePointerUp = (event: PointerEvent) => {
      if (!pointerDownPos) return;
      const dist = Math.hypot(
        event.clientX - pointerDownPos.x,
        event.clientY - pointerDownPos.y,
      );
      pointerDownPos = null;
      if (dist > 6) return;

      const hit = getIntersectedMesh(event.clientX, event.clientY);
      if (hit) {
        onSelectRef.current(toSelectedCell(hit.userData as InteractiveUserData));
      } else {
        onSelectRef.current(null);
      }
    };

    const handlePointerLeave = () => {
      hoveredMesh = null;
      setTooltip(null);
    };

    renderer.domElement.addEventListener('pointermove', handlePointerMove);
    renderer.domElement.addEventListener('pointerdown', handlePointerDown);
    renderer.domElement.addEventListener('pointerup', handlePointerUp);
    renderer.domElement.addEventListener('pointerleave', handlePointerLeave);

    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const nextW = Math.max(entry.contentRect.width, 320);
      const nextH = Math.max(entry.contentRect.height, 380);
      camera.aspect = nextW / nextH;
      camera.updateProjectionMatrix();
      renderer.setSize(nextW, nextH);
    });
    resizeObserver.observe(container);

    const startedAt = performance.now();
    const animDurationMs = 450;
    let rafId = 0;

    const animate = (now: number) => {
      rafId = window.requestAnimationFrame(animate);
      const t = Math.min(1, (now - startedAt) / animDurationMs);
      const eased = 1 - Math.pow(1 - t, 3);

      for (const mesh of interactiveMeshes) {
        const data = mesh.userData as InteractiveUserData;
        const isHovered = mesh === hoveredMesh;
        const isSelected = selectedIdRef.current === data.id;

        if (data.kind === 'histogram') {
          mesh.scale.y = Math.max(0.001, data.targetHeight * eased);
        } else {
          const boost = isHovered ? 1.45 : isSelected ? 1.3 : 1;
          mesh.scale.setScalar(Math.max(0.001, eased * boost));
        }

        const mat = mesh.material as THREE.MeshStandardMaterial;
        if (isHovered || isSelected) {
          mat.emissive.set(data.color);
          mat.emissiveIntensity = isHovered ? 0.55 : 0.35;
        } else {
          mat.emissive.set(data.kind === 'scatter' ? data.color : '#000000');
          mat.emissiveIntensity = data.kind === 'scatter' ? 0.16 : 0;
        }

        const outline = outlineMeshes.get(data.id);
        if (outline) {
          outline.visible = isSelected || isHovered;
        }
      }

      controls.update();
      renderer.render(scene, camera);
    };

    rafId = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener('pointermove', handlePointerMove);
      renderer.domElement.removeEventListener('pointerdown', handlePointerDown);
      renderer.domElement.removeEventListener('pointerup', handlePointerUp);
      renderer.domElement.removeEventListener('pointerleave', handlePointerLeave);
      controls.dispose();
      for (const tex of disposableTextures) tex.dispose();
      for (const geo of disposableGeometries) geo.dispose();
      for (const mat of disposableMaterials) mat.dispose();
      renderer.dispose();
      resetViewRef.current = null;
    };
  }, [dataset, chartType]);

  return (
    <div className="histogram3d">
      <div className="histogram3d__stage">
        <div ref={containerRef} className="histogram3d__canvas" />

        <button
          type="button"
          className="histogram3d__reset-btn"
          onClick={() => resetViewRef.current?.()}
          title="Reset camera angle"
        >
          <RotateCcw size={14} aria-hidden="true" />
          Reset View
        </button>

        {tooltip && tooltip.key === viewKey ? (
          <div
            className="histogram3d__tooltip"
            style={{
              left: `${Math.min(tooltip.x + 14, 520)}px`,
              top: `${Math.max(tooltip.y - 12, 12)}px`,
            }}
          >
            <div className="histogram3d__tooltip-header">
              <span
                className="histogram3d__swatch"
                style={{ backgroundColor: tooltip.cell.color }}
              />
              <strong>{tooltip.cell.zLabel}</strong>
            </div>
            {tooltip.cell.sampleName ? (
              <div className="histogram3d__tooltip-row">
                <span>Sample:</span>
                <strong>{tooltip.cell.sampleName}</strong>
              </div>
            ) : null}
            <div className="histogram3d__tooltip-row">
              <span>{dataset.xAxisTitle}:</span>
              <strong>{tooltip.cell.xLabel}</strong>
            </div>
            <div className="histogram3d__tooltip-row">
              <span>{chartType === 'scatter' ? dataset.scatterAxes.yTitle : dataset.yAxisTitle}:</span>
              <strong>
                {tooltip.cell.valueDisplay ??
                  `${tooltip.cell.value} (${tooltip.cell.percent ?? 0}%)`}
              </strong>
            </div>
          </div>
        ) : null}
      </div>

      <div className="histogram3d__footer">
        <div className="histogram3d__legend" aria-label={dataset.zAxisTitle}>
          <span className="histogram3d__legend-label">{dataset.zAxisTitle}:</span>
          {dataset.zLabels.map((label, idx) => (
            <span key={label} className="histogram3d__legend-item">
              <span
                className="histogram3d__swatch"
                style={{ backgroundColor: dataset.zColors[idx] }}
              />
              {label}
            </span>
          ))}
        </div>
        <span className="histogram3d__hint">
          Drag to orbit · Scroll to zoom · Click {chartType === 'scatter' ? 'point' : 'bar'} to inspect
        </span>
      </div>
    </div>
  );
}
