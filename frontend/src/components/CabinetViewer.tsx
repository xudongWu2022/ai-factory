"use client";

import React, { useMemo } from "react";
import { Canvas } from "@react-three/fiber";
import { OrbitControls, Edges } from "@react-three/drei";
import * as THREE from "three";
import { useLanguage } from "@/lib/i18n";

// Suppress THREE.Clock deprecation warning from react-three-fiber internals
if (typeof console !== 'undefined') {
  const originalWarn = console.warn;
  console.warn = (...args) => {
    if (args[0] && typeof args[0] === 'string' && args[0].includes('THREE.Clock')) return;
    originalWarn(...args);
  };
}

interface Part {
  part_id: string;
  Height: number;
  Width: number;
  cut_length: number;
  cut_width?: number;
  component: string;
  cab_id: string;
  cab_type: string;
  rotated?: boolean;
  is_pre_cut?: boolean;
  is_cnc?: boolean;
}

interface Cabinet {
  cab_id: string;
  cab_type: string;
  color?: string;
  parts: Part[];
  dimensions: { width: number; height: number; depth: number };
}

interface Board3DData {
  part: Part;
  position: [number, number, number];
  args: [number, number, number];
}

const THICKNESS = 18; // 18mm standard board thickness
const MIN_TOE_KICK_HEIGHT = 20; // Ignore tiny measurement noise when inferring base cabinet toe-kick

const highlightedMaterial = new THREE.MeshStandardMaterial({
  color: "#3b82f6", // Apple blue
  roughness: 0.2,
  metalness: 0.1,
  transparent: true,
  opacity: 0.9,
  emissive: "#1e3a8a",
  emissiveIntensity: 0.4,
});

const preCutHighlightedMaterial = new THREE.MeshStandardMaterial({
  color: "#ef4444",
  roughness: 0.24,
  metalness: 0.08,
  transparent: true,
  opacity: 0.95,
  emissive: "#7f1d1d",
  emissiveIntensity: 0.35,
});

function Board3D({ 
  position, 
  args, 
  material,
  isPreCut,
  isHovered, 
  onHover 
}: { 
  position: [number, number, number]; 
  args: [number, number, number];
  material: THREE.MeshStandardMaterial;
  isPreCut: boolean;
  isHovered: boolean;
  onHover: (hovered: boolean) => void;
}) {
  return (
    <mesh 
      position={position} 
      castShadow 
      receiveShadow
      onPointerOver={(e) => { e.stopPropagation(); onHover(true); }}
      onPointerOut={(e) => { e.stopPropagation(); onHover(false); }}
      material={isHovered ? (isPreCut ? preCutHighlightedMaterial : highlightedMaterial) : material}
    >
      <boxGeometry args={args} />
      <Edges scale={1.001} threshold={15} color={isHovered ? (isPreCut ? "#fecaca" : "#60a5fa") : (isPreCut ? "#991b1b" : "#a87747")} />
    </mesh>
  );
}

export function Cabinet3DScene({ cabinet, hoveredPartId, setHoveredPartId, boxColorHex }: { 
  cabinet: Cabinet;
  hoveredPartId: string | null;
  setHoveredPartId: (id: string | null) => void;
  boxColorHex?: string;
}) {
  const { width: cabW, height: cabH, depth: cabD } = cabinet.dimensions;
  const material = useMemo(() => new THREE.MeshStandardMaterial({
    color: boxColorHex || "#d4a373",
    roughness: 0.3,
    metalness: 0.1,
    transparent: true,
    opacity: 0.85,
  }), [boxColorHex]);
  const preCutMaterial = useMemo(() => new THREE.MeshStandardMaterial({
    color: "#dc2626",
    roughness: 0.28,
    metalness: 0.08,
    transparent: true,
    opacity: 0.9,
  }), []);

  // We map the parts to 3D positions based on heuristics
  const boards3D = useMemo(() => {
    const boards: Board3DData[] = [];
    
    // Group parts by component type to manage indices
    const grouped: Record<string, Part[]> = {
      side: [], top: [], bottom: [], back: [], shelf: [], stretcher: [], other: []
    };
    
    cabinet.parts.forEach(p => {
      const c = (p.component || "").toLowerCase();
      if (c.includes("side") || c.includes("侧板")) grouped.side.push(p);
      else if (c.includes("top") || c.includes("顶板")) grouped.top.push(p);
      else if (c.includes("bottom") || c.includes("底板")) grouped.bottom.push(p);
      else if (c.includes("back") || c.includes("背板")) grouped.back.push(p);
      else if (c.includes("shelf") || c.includes("层板")) grouped.shelf.push(p);
      else if (c.includes("stretcher") || c.includes("拉条")) grouped.stretcher.push(p);
      else grouped.other.push(p);
    });

    // We scale down the model so it fits nicely in the camera view
    // A standard cabinet is ~720x600x560. Let's scale by 0.01 (7.2 units)
    const SCALE = 0.01;
    const sW = cabW * SCALE;
    const sH = cabH * SCALE;
    const sD = cabD * SCALE;
    const sT = THICKNESS * SCALE;

    // Helper to add board
    const addBoard = (part: Part, px: number, py: number, pz: number, dx: number, dy: number, dz: number) => {
      boards.push({
        part,
        position: [px, py - sH/2, pz] as [number, number, number], // Offset so origin is centered vertically
        args: [dx, dy, dz] as [number, number, number]
      });
    };

    // Get cabinet-assembly dimensions. Cutting rotation should not change the
    // physical panel orientation in the cabinet model.
    const getDims = (p: Part) => {
      const h = Number(p.Height ?? p.cut_length ?? 0);
      const w = Number(p.Width ?? p.cut_width ?? 0);
      return { h, w };
    };

    const isBaseCabinet = (cabinet.cab_type || "").toLowerCase().includes("base");
    const tallestSide = Math.max(0, ...grouped.side.map((p) => getDims(p).h));
    const tallestBack = Math.max(0, ...grouped.back.map((p) => getDims(p).h));
    const toeKickHeight = isBaseCabinet && tallestSide > 0 && tallestBack > 0
      ? Math.max(0, tallestSide - tallestBack)
      : 0;
    const sToe = toeKickHeight > MIN_TOE_KICK_HEIGHT ? toeKickHeight * SCALE : 0;

    // Z offset: panels (top/bottom/shelf) sit in front of the back panel
    // Back panel occupies the rear sT of depth, so inner panels shift forward by sT/2
    const zShift = sT / 2;

    // Top
    grouped.top.forEach((p) => {
      const { h, w } = getDims(p);
      addBoard(p, 0, sH - sT/2, zShift, h * SCALE, sT, w * SCALE);
    });

    // Bottom
    grouped.bottom.forEach((p) => {
      const { h, w } = getDims(p);
      const y = isBaseCabinet ? sToe + sT / 2 : sT / 2;
      addBoard(p, 0, y, zShift, h * SCALE, sT, w * SCALE);
    });

    // Sides (Left and Right): Height=柜高(Y), Width=柜深(Z)
    grouped.side.forEach((p, i) => {
      const { h, w } = getDims(p);
      const isLeft = i % 2 === 0;
      const xPos = isLeft ? -sW/2 + sT/2 : sW/2 - sT/2;
      const sideHeight = h * SCALE;
      if (isBaseCabinet && sToe > 0 && sideHeight > sToe + sT) {
        const upperHeight = sideHeight - sToe;
        addBoard(p, xPos, sToe + upperHeight / 2, 0, sT, upperHeight, w * SCALE);
        addBoard(p, xPos, sToe / 2, 0, sT, sToe, w * SCALE);
      } else {
        addBoard(p, xPos, sH/2, 0, sT, sideHeight, w * SCALE);
      }
    });

    // Back: Height=柜高方向(Y), Width=柜宽方向(X)
    grouped.back.forEach((p) => {
      const { h, w } = getDims(p);
      const backHeight = h * SCALE;
      const y = isBaseCabinet && sToe > 0 ? sH - backHeight / 2 : sH / 2;
      addBoard(p, 0, y, -sD/2 + sT/2, w * SCALE, backHeight, sT);
    });

    // Shelves
    const numShelves = grouped.shelf.length;
    grouped.shelf.forEach((p, i) => {
      const { h, w } = getDims(p);
      const shelfBottom = isBaseCabinet ? sToe : 0;
      const spacing = (sH - shelfBottom) / (numShelves + 1);
      addBoard(p, 0, shelfBottom + spacing * (i + 1), zShift, h * SCALE, sT, w * SCALE);
    });

    // Stretchers (拉条): Height=柜宽-36(X), Width=100.6mm拉条深度(Z)
    // Front stretcher at the front edge, back stretcher just in front of back panel
    grouped.stretcher.forEach((p, i) => {
      const { h, w } = getDims(p);
      const pDepth = w * SCALE; // 拉条深度 100.6mm
      const isFront = i % 2 === 0;
      const zPos = isFront ? sD/2 - pDepth/2 : -sD/2 + sT + pDepth/2;
      addBoard(p, 0, sH - sT/2, zPos, h * SCALE, sT, pDepth);
    });

    // Other (fallback for unrecognized parts)
    grouped.other.forEach((p) => {
      const { h, w } = getDims(p);
      addBoard(p, 0, sH - sT*2, 0, h * SCALE, sT, w * SCALE);
    });

    return boards;
  }, [cabinet, cabW, cabH, cabD]);

  return (
    <>
      <ambientLight intensity={0.8} />
      <directionalLight position={[10, 20, 15]} intensity={1.2} castShadow />
      <directionalLight position={[-10, 10, -10]} intensity={0.6} />
      <hemisphereLight args={['#ffffff', '#444444', 0.5]} />
      
      <group>
        {boards3D.map((b, idx) => (
          <Board3D 
            key={`${b.part.part_id}-${idx}`} 
            position={b.position}
            args={b.args}
            material={b.part.is_pre_cut || b.part.is_cnc ? preCutMaterial : material}
            isPreCut={Boolean(b.part.is_pre_cut || b.part.is_cnc)}
            isHovered={hoveredPartId === b.part.part_id}
            onHover={(h) => setHoveredPartId(h ? b.part.part_id : null)}
          />
        ))}
      </group>

      <OrbitControls makeDefault minPolarAngle={0} maxPolarAngle={Math.PI / 2 + 0.1} autoRotate={!hoveredPartId} autoRotateSpeed={1} />
    </>
  );
}

export default function CabinetCanvas({ cabinet, hoveredPartId, setHoveredPartId, boxColorHex }: { 
  cabinet: Cabinet;
  hoveredPartId: string | null;
  setHoveredPartId: (id: string | null) => void;
  boxColorHex?: string;
}) {
  const { t } = useLanguage();
  return (
    <div className="w-full h-full relative cursor-grab active:cursor-grabbing bg-[#f8fafc] rounded-2xl overflow-hidden border border-black/5 shadow-inner">
      <Canvas camera={{ position: [12, 10, 15], fov: 45 }}>
        <Cabinet3DScene cabinet={cabinet} hoveredPartId={hoveredPartId} setHoveredPartId={setHoveredPartId} boxColorHex={boxColorHex} />
      </Canvas>
      <div className="absolute top-4 left-4 pointer-events-none">
        <div className="flex items-center gap-2 px-3 py-1.5 bg-white/80 backdrop-blur rounded-lg border border-black/5 shadow-sm text-[12px] font-medium text-apple-gray">
          <span>{t("cabinet.dragRotate")}</span>
          <span className="w-1 h-1 rounded-full bg-apple-gray/30" />
          <span>{t("cabinet.scrollZoom")}</span>
        </div>
      </div>
    </div>
  );
}
