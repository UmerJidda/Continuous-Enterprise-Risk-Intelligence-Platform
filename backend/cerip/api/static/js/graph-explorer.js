/**
 * CERIP Graph Explorer v0.7.1 RC2
 *
 * Stack: React 18 + ReactFlow 11 + htm/react (no build step).
 *
 * Architecture (ADR-021, ADR-022):
 *   GraphExplorerApp   ← ReactFlowProvider wrapper
 *     InnerApp         ← all state; uses useReactFlow for fitView/setCenter
 *       LeftPanel      ← summary widget + grouped filters + rel filters + search
 *       GraphCanvas    ← ReactFlow canvas
 *         InfraNode    ← generic resource node: SVG icon + display name
 *         ProjectNode  ← pill/hero node for the project root
 *         VPCNode      ← hexagon SVG node
 *         RegionGroupNode ← cluster card (ADR-021 Amendment B v0.7.1.3)
 *       Toolbar        ← mode toggle + reset + expand/collapse + toggles
 *       RightPanel     ← identity + grouped rels + infra context + placeholders
 *
 * Rendering budget (ADR-021): ~20 initial nodes.
 * Subnets are grouped into RegionGroup presentation clusters (ADR-021 Amendment B).
 * Layout: Radial Topology — Project → VPCs → RegionClusters → Compute/LB/GKE.
 * Full project graph cached in allNodesRef/allEdgesRef.
 * Progressive expansion via double-click (ADR-022).
 * Focus mode: unrelated nodes fade when one is selected.
 * Topology / Expanded mode toggle in toolbar.
 */

import { createElement, useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { createRoot } from 'react-dom/client';
import ReactFlow, {
  ReactFlowProvider,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useReactFlow,
  Handle,
  Position,
  MarkerType,
  BackgroundVariant,
} from 'reactflow';
import { html } from 'htm/react';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const NODE_CONFIG = {
  Project:           { accent: '#4f8ef7', bg: 'rgba(79,142,247,0.15)',   label: 'Project' },
  ComputeInstance:   { accent: '#34d399', bg: 'rgba(52,211,153,0.12)',   label: 'Compute' },
  StorageBucket:     { accent: '#60a5fa', bg: 'rgba(96,165,250,0.12)',   label: 'Bucket' },
  CloudSQLInstance:  { accent: '#f59e0b', bg: 'rgba(245,158,11,0.12)',   label: 'SQL' },
  VPCNetwork:        { accent: '#8b5cf6', bg: 'rgba(139,92,246,0.12)',   label: 'VPC' },
  Subnet:            { accent: '#a78bfa', bg: 'rgba(167,139,250,0.12)',  label: 'Subnet' },
  FirewallRule:      { accent: '#ef4444', bg: 'rgba(239,68,68,0.12)',    label: 'FW' },
  StaticIPAddress:   { accent: '#06b6d4', bg: 'rgba(6,182,212,0.12)',    label: 'IP' },
  ServiceAccount:    { accent: '#f97316', bg: 'rgba(249,115,22,0.12)',   label: 'SA' },
  LoadBalancer:      { accent: '#ec4899', bg: 'rgba(236,72,153,0.12)',   label: 'LB' },
  GKECluster:        { accent: '#10b981', bg: 'rgba(16,185,129,0.12)',   label: 'GKE' },
  RegionGroup:       { accent: '#64748b', bg: 'rgba(100,116,139,0.08)',  label: 'Region' },
  Unknown:           { accent: '#6b7280', bg: 'rgba(107,114,128,0.12)',  label: 'Unknown' },
};

const EDGE_COLORS = {
  HOSTED_IN_PROJECT:    '#475569',
  PART_OF_NETWORK:      '#8b5cf6',
  CONNECTED_TO_SUBNET:  '#4f8ef7',
  USES_SERVICE_ACCOUNT: '#f97316',
  USES_STATIC_IP:       '#06b6d4',
  HAS_FIREWALL_RULE:    '#ef4444',
  LOAD_BALANCES:        '#10b981',
};

// Short readable labels for edges (used at zoom >= LABEL_ZOOM_THRESHOLD)
const REL_LABELS = {
  HOSTED_IN_PROJECT:    'Project',
  CONNECTED_TO_SUBNET:  'Subnet',
  PART_OF_NETWORK:      'VPC',
  USES_SERVICE_ACCOUNT: 'Uses SA',
  HAS_FIREWALL_RULE:    'FW',
  USES_STATIC_IP:       'IP',
  LOAD_BALANCES:        'LB',
};

const LABEL_ZOOM_THRESHOLD = 1.0;

const ICONS = {
  Project: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  ComputeInstance: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>`,
  StorageBucket: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5"/><line x1="10" y1="12" x2="14" y2="12"/></svg>`,
  CloudSQLInstance: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>`,
  VPCNetwork: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`,
  Subnet: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="18" rx="2"/><line x1="2" y1="9" x2="22" y2="9"/><line x1="2" y1="15" x2="22" y2="15"/><line x1="9" y1="3" x2="9" y2="21"/></svg>`,
  FirewallRule: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`,
  StaticIPAddress: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>`,
  ServiceAccount: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
  LoadBalancer: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"/><path d="M5 12H2a10 10 0 0 0 20 0h-3"/></svg>`,
  GKECluster: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polygon points="12 8 15 13 9 13"/><line x1="12" y1="2" x2="12" y2="8"/><line x1="12" y1="16" x2="12" y2="22"/><line x1="2" y1="12" x2="8" y2="12"/><line x1="16" y1="12" x2="22" y2="12"/></svg>`,
  RegionGroup: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="18" rx="2"/><line x1="2" y1="9" x2="22" y2="9"/></svg>`,
  Unknown: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
};

const FILTER_GROUPS = [
  { label: 'Network',        types: ['VPCNetwork', 'Subnet', 'FirewallRule', 'StaticIPAddress'] },
  { label: 'Compute',        types: ['ComputeInstance', 'GKECluster', 'LoadBalancer'] },
  { label: 'Storage & Data', types: ['StorageBucket', 'CloudSQLInstance'] },
  { label: 'Identity',       types: ['ServiceAccount'] },
];

const REL_FILTER_ITEMS = [
  { key: 'HOSTED_IN_PROJECT',    label: 'Hosted in Project',    color: EDGE_COLORS.HOSTED_IN_PROJECT },
  { key: 'CONNECTED_TO_SUBNET',  label: 'Connected to Subnet',  color: EDGE_COLORS.CONNECTED_TO_SUBNET },
  { key: 'PART_OF_NETWORK',      label: 'Part of Network',      color: EDGE_COLORS.PART_OF_NETWORK },
  { key: 'USES_SERVICE_ACCOUNT', label: 'Uses Service Account', color: EDGE_COLORS.USES_SERVICE_ACCOUNT },
  { key: 'HAS_FIREWALL_RULE',    label: 'Has Firewall Rule',    color: EDGE_COLORS.HAS_FIREWALL_RULE },
  { key: 'LOAD_BALANCES',        label: 'Load Balances',        color: EDGE_COLORS.LOAD_BALANCES },
];

// ADR-021: always visible in Topology mode (before region group substitution)
const ALWAYS_VISIBLE_TYPES = new Set(['Project', 'VPCNetwork', 'Subnet', 'LoadBalancer', 'GKECluster']);

// ---------------------------------------------------------------------------
// Utility functions
// ---------------------------------------------------------------------------

function nodeCfg(label) {
  return NODE_CONFIG[label] || NODE_CONFIG.Unknown;
}

function buildNode(n) {
  const c = nodeCfg(n.label);
  let type = 'infraNode';
  if (n.label === 'Project') type = 'projectNode';
  else if (n.label === 'VPCNetwork') type = 'vpcNode';
  return {
    id: n.asset_uuid,
    type,
    position: { x: 0, y: 0 },
    data: { ...n, _cfg: c, dimmed: false },
    style: {},
  };
}

function buildEdge(r, showLabels, zoom) {
  const relType = r.relationship_type || (r.data && r.data.relationship_type) || 'UNKNOWN';
  const GRAY = '#475569';
  const showLabel = showLabels && (!zoom || zoom >= LABEL_ZOOM_THRESHOLD);
  return {
    id: `${r.source_uuid}__${relType}__${r.target_uuid}`,
    source: r.source_uuid,
    target: r.target_uuid,
    label: showLabel ? (REL_LABELS[relType] || relType.replace(/_/g, ' ')) : '',
    labelStyle: { fill: '#94a3b8', fontSize: 9 },
    labelBgStyle: { fill: '#1a1a22', fillOpacity: 0.9 },
    style: { stroke: GRAY, strokeWidth: 1.5, opacity: 0.5, strokeLinecap: 'round' },
    markerEnd: { type: MarkerType.ArrowClosed, color: GRAY, width: 10, height: 10 },
    type: 'smoothstep',
    animated: false,
    data: { relationship_type: relType },
  };
}

// Build RegionGroup presentation cluster nodes from subnet flow-nodes.
// ADR-021 Amendment B v0.7.1.3: clusters show VM/LB/GKE counts derived from allFlowNodes.
// v0.7.1.4.1: Only generate clusters for active regions (at least one asset, region !== 'global').
const ACTIVE_REGION_TYPES = new Set([
  'ComputeInstance', 'GKECluster', 'CloudSQLInstance',
  'LoadBalancer', 'Subnet', 'StaticIPAddress',
]);

function buildRegionGroups(subnetFlowNodes, allFlowNodes) {
  // Build region → subnet child IDs (excluding 'global')
  const byRegion = new Map();
  subnetFlowNodes.forEach(n => {
    const region = n.data.region;
    if (!region || region === 'global') return;
    if (!byRegion.has(region)) byRegion.set(region, []);
    byRegion.get(region).push(n.id);
  });

  // Count active assets per region (VM/LB/GKE/SQL/IP) — also tracks non-subnet activity
  const regionCounts = new Map();
  (allFlowNodes || []).forEach(n => {
    const region = n.data.region;
    if (!region || region === 'global') return;
    if (!ACTIVE_REGION_TYPES.has(n.data.label)) return;
    if (!regionCounts.has(region)) regionCounts.set(region, { vm: 0, lb: 0, gke: 0, total: 0 });
    const rc = regionCounts.get(region);
    rc.total++;
    if (n.data.label === 'ComputeInstance') rc.vm++;
    else if (n.data.label === 'LoadBalancer')  rc.lb++;
    else if (n.data.label === 'GKECluster')    rc.gke++;
  });

  // Only create a cluster if the region has subnets OR at least one active asset
  const activeRegions = new Set([...byRegion.keys(), ...regionCounts.keys()]);

  return Array.from(activeRegions).map(region => {
    const childIds = byRegion.get(region) || [];
    const rc       = regionCounts.get(region) || { vm: 0, lb: 0, gke: 0, total: 0 };
    return {
      id: `pnode:region:${region}`,
      type: 'regionGroup',
      position: { x: 0, y: 0 },
      draggable: true,
      selectable: true,
      data: {
        label: 'RegionGroup',
        display_name: region,
        asset_uuid: `pnode:region:${region}`,
        region,
        count: childIds.length,
        childIds,
        vmCount: rc.vm,
        lbCount: rc.lb,
        gkeCount: rc.gke,
        _cfg: NODE_CONFIG.RegionGroup,
        dimmed: false,
      },
    };
  });
}

// ADR-021: Apply rendering budget client-side, then substitute RegionGroups for Subnets.
// fullNodeList is the complete node list used to compute per-region resource counts.
function applyRenderingBudget(allNodes, allEdges, fullNodeList) {
  fullNodeList = fullNodeList || allNodes;
  const visibleUuids = new Set(
    allNodes.filter(n => ALWAYS_VISIBLE_TYPES.has(n.data.label)).map(n => n.id)
  );
  // First-layer Compute: instances connected to a visible Subnet
  const subnetUuids = new Set(allNodes.filter(n => n.data.label === 'Subnet').map(n => n.id));
  allEdges.forEach(e => {
    if (e.data && e.data.relationship_type === 'CONNECTED_TO_SUBNET' && subnetUuids.has(e.target)) {
      visibleUuids.add(e.source);
    }
  });

  const budgetNodes = allNodes.filter(n => visibleUuids.has(n.id));
  const budgetEdges = allEdges.filter(e => visibleUuids.has(e.source) && visibleUuids.has(e.target));

  // Replace Subnet nodes with RegionGroup presentation clusters
  const subnetFlowNodes = budgetNodes.filter(n => n.data.label === 'Subnet');
  const otherNodes = budgetNodes.filter(n => n.data.label !== 'Subnet');
  const regionGroups = buildRegionGroups(subnetFlowNodes, fullNodeList);

  const subnetIdToRgId = new Map();
  subnetFlowNodes.forEach(sn => {
    const region = sn.data.region || 'global';
    subnetIdToRgId.set(sn.id, `pnode:region:${region}`);
  });

  // Remap edges: subnet UUID → region group pnode ID
  const remappedEdges = budgetEdges.map(e => {
    const src = subnetIdToRgId.get(e.source) || e.source;
    const tgt = subnetIdToRgId.get(e.target) || e.target;
    const relType = e.data && e.data.relationship_type ? e.data.relationship_type : 'UNKNOWN';
    return {
      ...e,
      id: `${src}__${relType}__${tgt}`,
      source: src,
      target: tgt,
    };
  }).filter(e => e.source !== e.target);

  // Deduplicate by source+rel+target key
  const seenKeys = new Set();
  const dedupedEdges = remappedEdges.filter(e => {
    const key = `${e.source}→${e.target}→${(e.data && e.data.relationship_type) || ''}`;
    if (seenKeys.has(key)) return false;
    seenKeys.add(key);
    return true;
  });

  return {
    budgetNodes: [...otherNodes, ...regionGroups],
    budgetEdges: dedupedEdges,
  };
}

// Expanded mode: 50–80 nodes. Topology budget + actual subnets (region groups dissolved)
// + 1-hop identity neighbors (SA, IP, FW) reachable from visible topology nodes.
function buildExpandedNodes(allNodes, allEdges) {
  const { budgetNodes, budgetEdges } = applyRenderingBudget(allNodes, allEdges, allNodes);

  // Remove region groups; re-insert the actual subnet nodes they represent
  const rgIds = new Set(budgetNodes.filter(n => n.type === 'regionGroup').map(n => n.id));
  const rgChildIds = new Set();
  budgetNodes.forEach(n => {
    if (n.type === 'regionGroup') {
      (n.data.childIds || []).forEach(id => rgChildIds.add(id));
    }
  });

  const baseNodes = budgetNodes.filter(n => !rgIds.has(n.id));
  const subnetNodes = allNodes.filter(n => rgChildIds.has(n.id));
  const expandedNodes = [...baseNodes, ...subnetNodes];
  const expandedIds   = new Set(expandedNodes.map(n => n.id));

  // Add 1-hop identity neighbors (SA, IP, FW) of currently visible nodes
  const identityTypes = new Set(['ServiceAccount', 'StaticIPAddress', 'FirewallRule']);
  allEdges.forEach(e => {
    if (expandedIds.has(e.source) && !expandedIds.has(e.target)) {
      const tNode = allNodes.find(n => n.id === e.target);
      if (tNode && identityTypes.has(tNode.data.label)) {
        expandedNodes.push(tNode);
        expandedIds.add(tNode.id);
      }
    } else if (expandedIds.has(e.target) && !expandedIds.has(e.source)) {
      const sNode = allNodes.find(n => n.id === e.source);
      if (sNode && identityTypes.has(sNode.data.label)) {
        expandedNodes.push(sNode);
        expandedIds.add(sNode.id);
      }
    }
  });

  const expandedEdges = allEdges.filter(e =>
    expandedIds.has(e.source) && expandedIds.has(e.target)
  );
  return { expandedNodes, expandedEdges };
}

// Radial topology layout — Project → VPCs → RegionClusters → Compute/LB/GKE.
// ADR-021 Amendment B: compact viewport-fitting layout; no horizontal runway.
function applyRadialLayout(nodes, edges) {
  if (!nodes.length) return nodes;

  const NODE_W = 160, NODE_H = 64;
  const pos = new Map();

  const project      = nodes.find(n => n.type === 'projectNode');
  const vpcs         = nodes.filter(n => n.type === 'vpcNode');
  const regionGroups = nodes.filter(n => n.type === 'regionGroup');
  const COMPUTE_LABELS = new Set(['ComputeInstance', 'LoadBalancer', 'GKECluster', 'CloudSQLInstance', 'StorageBucket']);
  const subnetNodes  = nodes.filter(n => n.data.label === 'Subnet');
  const computeNodes = nodes.filter(n => COMPUTE_LABELS.has(n.data.label));
  const handledIds   = new Set([
    project && project.id,
    ...vpcs.map(v => v.id),
    ...regionGroups.map(r => r.id),
    ...subnetNodes.map(s => s.id),
    ...computeNodes.map(c => c.id),
  ].filter(Boolean));
  const overflow = nodes.filter(n => !handledIds.has(n.id));

  // Layer 0: Project — top center
  if (project) pos.set(project.id, { x: 0, y: 0 });

  // Layer 1: VPCs — horizontal row, separation capped so graph fits a laptop viewport
  const vpcSep = vpcs.length <= 1 ? 0 : Math.min(340, 1100 / (vpcs.length - 1));
  const VPC_Y  = 220;
  vpcs.forEach((vpc, i) => {
    pos.set(vpc.id, {
      x: (i - (vpcs.length - 1) / 2) * vpcSep - NODE_W / 2,
      y: VPC_Y,
    });
  });

  // Layer 2: Region clusters — downward semicircle below each VPC
  // Angles 20°–160° put nodes below in screen coords (sin positive = down).
  const RG_RADIUS = 200;
  const RG_A0 = (20 * Math.PI) / 180;
  const RG_A1 = (160 * Math.PI) / 180;

  const vpcToRGs = new Map(vpcs.map(v => [v.id, []]));
  regionGroups.forEach(rg => {
    let parentVpcId = null;
    for (const e of edges) {
      const otherId = e.source === rg.id ? e.target : (e.target === rg.id ? e.source : null);
      if (otherId && vpcToRGs.has(otherId)) { parentVpcId = otherId; break; }
    }
    if (!parentVpcId && vpcs.length > 0) parentVpcId = vpcs[0].id;
    if (parentVpcId) vpcToRGs.get(parentVpcId).push(rg);
  });

  vpcs.forEach(vpc => {
    const vp  = pos.get(vpc.id) ?? { x: 0, y: VPC_Y };
    const vCx = vp.x + NODE_W / 2;
    const rgs = vpcToRGs.get(vpc.id) ?? [];
    const n   = rgs.length;

    // Sort by total asset weight descending so the busiest region lands at center
    const sorted = [...rgs].sort((a, b) => {
      const w = r => (r.data.count || 0) + (r.data.vmCount || 0) + (r.data.lbCount || 0) + (r.data.gkeCount || 0);
      return w(b) - w(a);
    });
    // Center-out interleaving: rank 0 → middle slot, rank 1 → left, rank 2 → right, …
    const ordered = new Array(n);
    const mid = Math.floor(n / 2);
    sorted.forEach((rg, rank) => {
      const offset = Math.ceil(rank / 2);
      const dir    = rank % 2 === 1 ? -1 : 1;
      const slot   = rank === 0 ? mid : mid + dir * offset;
      ordered[Math.max(0, Math.min(n - 1, slot))] = rg;
    });

    ordered.forEach((rg, i) => {
      if (!rg) return;
      const t = n === 1 ? 0.5 : i / (n - 1);
      const a = RG_A0 + t * (RG_A1 - RG_A0);
      pos.set(rg.id, {
        x: vCx + RG_RADIUS * Math.cos(a) - NODE_W / 2,
        y: vp.y + RG_RADIUS * Math.sin(a),
      });
    });
  });

  // Layer 2b: Subnet nodes (expanded mode only — topology uses region group presentation nodes)
  // Groups subnets by parent VPC via PART_OF_NETWORK edges and fans them below their VPC.
  // Wraps into rows of 8 to prevent excessive horizontal spread.
  if (subnetNodes.length > 0 && regionGroups.length === 0) {
    const vpcIds = new Set(vpcs.map(v => v.id));
    const subnetToVpc = new Map();
    edges.forEach(e => {
      if ((e.data && e.data.relationship_type) === 'PART_OF_NETWORK') {
        if (subnetNodes.find(s => s.id === e.source) && vpcIds.has(e.target)) {
          subnetToVpc.set(e.source, e.target);
        }
      }
    });
    const vpcSubnetMap = new Map(vpcs.map(v => [v.id, []]));
    subnetNodes.forEach(sn => {
      const vid = subnetToVpc.get(sn.id);
      if (vid && vpcSubnetMap.has(vid)) {
        vpcSubnetMap.get(vid).push(sn);
      } else if (vpcs.length > 0) {
        vpcSubnetMap.get(vpcs[0].id).push(sn);
      }
    });
    const ROW_MAX = 8;
    vpcs.forEach(vpc => {
      const vp = pos.get(vpc.id) ?? { x: 0, y: VPC_Y };
      const vCx = vp.x + NODE_W / 2;
      const snodes = vpcSubnetMap.get(vpc.id) ?? [];
      snodes.forEach((sn, idx) => {
        const row = Math.floor(idx / ROW_MAX);
        const posInRow = idx % ROW_MAX;
        const rowCount = Math.min(ROW_MAX, snodes.length - row * ROW_MAX);
        const radius = RG_RADIUS + row * 140;
        const t = rowCount === 1 ? 0.5 : posInRow / (rowCount - 1);
        const a = RG_A0 + t * (RG_A1 - RG_A0);
        pos.set(sn.id, {
          x: vCx + radius * Math.cos(a) - NODE_W / 2,
          y: vp.y + radius * Math.sin(a),
        });
      });
    });
  }

  // Layer 3: Compute/LB/GKE — tight fan below each Region Cluster
  const COMP_RADIUS = 170;
  const COMP_A0 = (30 * Math.PI) / 180;
  const COMP_A1 = (150 * Math.PI) / 180;

  // Group compute nodes by their region (matches region group display_name)
  const rgToComp = new Map(regionGroups.map(rg => [rg.id, []]));
  const unownedComp = [];
  computeNodes.forEach(cn => {
    const region = cn.data.region || 'global';
    const rgId   = `pnode:region:${region}`;
    if (rgToComp.has(rgId)) {
      rgToComp.get(rgId).push(cn);
    } else {
      unownedComp.push(cn);
    }
  });

  regionGroups.forEach(rg => {
    const rp = pos.get(rg.id);
    if (!rp) return;
    const rCx = rp.x + NODE_W / 2;
    const cnodes = rgToComp.get(rg.id) ?? [];
    const count  = cnodes.length;
    cnodes.forEach((cn, i) => {
      const t = count === 1 ? 0.5 : i / (count - 1);
      const a = COMP_A0 + t * (COMP_A1 - COMP_A0);
      pos.set(cn.id, {
        x: rCx + COMP_RADIUS * Math.cos(a) - NODE_W / 2,
        y: rp.y + NODE_H / 2 + COMP_RADIUS * Math.sin(a),
      });
    });
  });

  // Unowned compute: horizontal row below everything
  const maxY = pos.size > 0 ? Math.max(...[...pos.values()].map(p => p.y)) : 0;
  unownedComp.forEach((cn, i) => {
    pos.set(cn.id, {
      x: (i - (unownedComp.length - 1) / 2) * 200,
      y: maxY + 140,
    });
  });

  // Overflow: anything not handled
  const overflowY = pos.size > 0 ? Math.max(...[...pos.values()].map(p => p.y)) + 140 : 0;
  overflow.forEach((n, i) => {
    pos.set(n.id, {
      x: (i - (overflow.length - 1) / 2) * 200,
      y: overflowY,
    });
  });

  return nodes.map(n => ({
    ...n,
    position: pos.get(n.id) ?? { x: 0, y: 0 },
  }));
}

async function apiGet(path) {
  const res = await fetch(`/api/v1/graph${path}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// ---------------------------------------------------------------------------
// Custom node components
// ---------------------------------------------------------------------------

// Generic resource node (Compute, Storage, SQL, Firewall, SA, Static IP…)
function InfraNode({ data, selected }) {
  const c = data._cfg || nodeCfg(data.label);
  const icon = ICONS[data.label] || ICONS.Unknown;
  return html`
    <div class=${'infra-node' + (selected ? ' selected' : '') + (data._expanded ? ' expanded' : '')}
         style=${{ borderColor: c.accent + '40', '--node-accent': c.accent,
                   opacity: data.dimmed ? 0.12 : 1, transition: 'opacity 0.2s ease' }}>
      <${Handle} type="target" position=${Position.Top}    style=${{ opacity: 0, width: 8, height: 8 }} />
      <${Handle} type="source" position=${Position.Bottom} style=${{ opacity: 0, width: 8, height: 8 }} />
      <${Handle} type="target" position=${Position.Left}   style=${{ opacity: 0, width: 6, height: 6 }} />
      <${Handle} type="source" position=${Position.Right}  style=${{ opacity: 0, width: 6, height: 6 }} />
      <div class="infra-node-header" style=${{ background: c.bg }}>
        <div class="infra-node-icon" style=${{ color: c.accent }}>
          <span dangerouslySetInnerHTML=${{ __html: icon }} />
        </div>
        <span class="infra-node-label-text" style=${{ color: c.accent }}>${c.label}</span>
      </div>
      <div class="infra-node-body">
        <div class="infra-node-name">${data.display_name || data.asset_uuid.slice(0, 22)}</div>
        <div class="infra-node-region">${data.region || ''}</div>
      </div>
    </div>
  `;
}

// Project pill — large, visually dominant, always at top
function ProjectNode({ data, selected }) {
  return html`
    <div class=${'project-hero-node' + (selected ? ' selected' : '')}
         style=${{ opacity: data.dimmed ? 0.12 : 1, transition: 'opacity 0.2s ease' }}>
      <${Handle} type="source" position=${Position.Bottom} style=${{ opacity: 0, width: 8, height: 8 }} />
      <div class="project-node-icon">
        <span dangerouslySetInnerHTML=${{ __html: ICONS.Project }} />
      </div>
      <div>
        <div class="project-node-label">
          <span>Project</span>
          <span class="project-provider-badge">GCP</span>
        </div>
        <div class="project-node-name">${data.display_name || data.asset_uuid}</div>
      </div>
    </div>
  `;
}

// VPC hexagon
function VPCNode({ data, selected }) {
  const accent = selected ? '#a855f7' : '#7c3aed';
  const fill = selected ? 'rgba(139,92,246,0.25)' : 'rgba(139,92,246,0.10)';
  return html`
    <div class="vpc-hex-node" style=${{ opacity: data.dimmed ? 0.12 : 1, transition: 'opacity 0.2s ease' }}>
      <${Handle} type="target" position=${Position.Top}    style=${{ opacity: 0, width: 8, height: 8 }} />
      <${Handle} type="source" position=${Position.Bottom} style=${{ opacity: 0, width: 8, height: 8 }} />
      <svg width="130" height="110" viewBox="0 0 130 110">
        <polygon points="65,6 122,36 122,76 65,104 8,76 8,36"
                 fill=${fill} stroke=${accent} stroke-width="1.5" />
      </svg>
      <div style=${{ position: 'absolute', top: '50%', left: '50%',
                     transform: 'translate(-50%,-50%)', textAlign: 'center',
                     width: 100, pointerEvents: 'none' }}>
        <div style=${{ color: accent, fontSize: 9, fontWeight: 700,
                       textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 2 }}>VPC</div>
        <div style=${{ color: 'var(--text-primary)', fontSize: 11, fontWeight: 500,
                       overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          ${data.display_name || data.asset_uuid}
        </div>
      </div>
    </div>
  `;
}

// RegionGroupNode — cluster card aggregating subnets + showing VM/LB/GKE counts (ADR-021 Amendment B)
function RegionGroupNode({ data, selected }) {
  return html`
    <div class=${'region-cluster-card' + (selected ? ' selected' : '')}
         style=${{ opacity: data.dimmed ? 0.12 : 1, transition: 'opacity 0.2s ease' }}>
      <${Handle} type="target" position=${Position.Top}    style=${{ opacity: 0, width: 8, height: 8 }} />
      <${Handle} type="source" position=${Position.Bottom} style=${{ opacity: 0, width: 8, height: 8 }} />
      <div class="region-cluster-header">
        <span style=${{ color: '#64748b', display: 'flex' }}
              dangerouslySetInnerHTML=${{ __html: ICONS.RegionGroup }} />
        <div class="region-cluster-name">${data.display_name || data.region}</div>
      </div>
      <div class="region-cluster-counts">
        ${data.vmCount > 0  ? html`<span class="rc-count">${data.vmCount} VM</span>`  : null}
        ${data.lbCount > 0  ? html`<span class="rc-count">${data.lbCount} LB</span>`  : null}
        ${data.gkeCount > 0 ? html`<span class="rc-count">${data.gkeCount} GKE</span>` : null}
        <span class="rc-count">${data.count} subnet${data.count !== 1 ? 's' : ''}</span>
      </div>
      <div class="rc-expand-hint">dbl-click to expand</div>
    </div>
  `;
}

const nodeTypes = {
  infraNode: InfraNode,
  projectNode: ProjectNode,
  vpcNode: VPCNode,
  regionGroup: RegionGroupNode,
};

// ---------------------------------------------------------------------------
// SummaryWidget
// ---------------------------------------------------------------------------

function SummaryWidget({ summary }) {
  if (!summary) return null;
  return html`
    <div class="graph-summary-widget">
      ${[[summary.assets, 'Assets'], [summary.relationships, 'Rels'],
         [summary.resource_types, 'Types'], [summary.projects, 'Projects']].map(([val, lbl]) => html`
        <div key=${lbl} class="graph-summary-stat">
          <div class="graph-summary-value">${val ?? '—'}</div>
          <div class="graph-summary-label">${lbl}</div>
        </div>
      `)}
    </div>
  `;
}

// ---------------------------------------------------------------------------
// LeftPanel
// ---------------------------------------------------------------------------

function LeftPanel({
  summary, projects, activeProject, onSelectProject,
  hiddenTypes, onToggleType, hiddenRels, onToggleRel,
  onSearchResult, nodes,
}) {
  const [searchVal, setSearchVal] = useState('');
  const [searchResults, setSearchResults] = useState(null);
  const [searching, setSearching] = useState(false);
  const debounceRef = useRef(null);

  function handleSearch(val) {
    setSearchVal(val);
    clearTimeout(debounceRef.current);
    if (!val.trim()) { setSearchResults(null); return; }
    debounceRef.current = setTimeout(async () => {
      setSearching(true);
      try {
        const data = await apiGet(`/search?q=${encodeURIComponent(val)}&limit=15`);
        setSearchResults(Array.isArray(data) ? data : []);
      } catch (_) { setSearchResults([]); }
      finally { setSearching(false); }
    }, 250);
  }

  const typeCounts = useMemo(() => {
    const counts = {};
    nodes.forEach(n => { counts[n.data.label] = (counts[n.data.label] || 0) + 1; });
    return counts;
  }, [nodes]);

  return html`
    <div class="graph-left-panel">
      <${SummaryWidget} summary=${summary} />

      <div class="graph-search-wrap">
        <input class="graph-search-input" placeholder="Search nodes…"
               value=${searchVal} onInput=${e => handleSearch(e.target.value)} />
        ${searching && html`<div class="graph-search-hint">Searching…</div>`}
      </div>

      ${searchResults !== null ? html`
        <div class="graph-panel-body">
          ${searchResults.length === 0 ? html`
            <div class="graph-empty-hint">No results</div>
          ` : searchResults.map(n => {
            const c = nodeCfg(n.label);
            return html`
              <div key=${n.asset_uuid} class="search-result-item"
                   onClick=${() => { onSearchResult(n); setSearchResults(null); setSearchVal(''); }}>
                <span class="search-result-icon" style=${{ color: c.accent, background: c.bg }}
                      dangerouslySetInnerHTML=${{ __html: ICONS[n.label] || ICONS.Unknown }} />
                <div class="search-result-text">
                  <div class="search-result-name">${n.display_name}</div>
                  <div class="search-result-meta">${c.label} · ${n.region || 'global'}</div>
                </div>
              </div>
            `;
          })}
        </div>
      ` : html`
        ${FILTER_GROUPS.map(group => html`
          <div key=${group.label} class="graph-filter-group">
            <div class="graph-filter-group-label">${group.label}</div>
            ${group.types.map(type => {
              const c = nodeCfg(type);
              const count = typeCounts[type] || 0;
              const hidden = hiddenTypes.has(type);
              return html`
                <label key=${type} class=${'graph-filter-row' + (hidden ? ' dimmed' : '')}>
                  <input type="checkbox" checked=${!hidden}
                         onChange=${() => onToggleType(type)}
                         style=${{ accentColor: c.accent }} />
                  <span class="graph-filter-dot" style=${{ background: c.accent }}></span>
                  <span class="graph-filter-name">${c.label}</span>
                  <span class="graph-filter-count">${count}</span>
                </label>
              `;
            })}
          </div>
        `)}

        <div class="graph-filter-group">
          <div class="graph-filter-group-label">Relationships</div>
          ${REL_FILTER_ITEMS.map(rel => {
            const hidden = hiddenRels.has(rel.key);
            return html`
              <label key=${rel.key} class=${'graph-filter-row' + (hidden ? ' dimmed' : '')}>
                <input type="checkbox" checked=${!hidden}
                       onChange=${() => onToggleRel(rel.key)}
                       style=${{ accentColor: rel.color }} />
                <span class="graph-filter-dot" style=${{ background: rel.color }}></span>
                <span class="graph-filter-name">${rel.label}</span>
              </label>
            `;
          })}
        </div>

        <div class="graph-panel-header">
          <div class="graph-panel-title">Projects</div>
        </div>
        <div class="graph-panel-body">
          ${projects.length === 0 ? html`
            <div class="graph-empty-hint">No projects in graph yet.<br/>Run a discovery to populate.</div>
          ` : projects.map(p => html`
            <div key=${p.asset_uuid}
                 class=${'project-item' + (activeProject === p.project_id ? ' active' : '')}
                 onClick=${() => onSelectProject(p)}>
              <div class="project-item-icon">
                <span dangerouslySetInnerHTML=${{ __html: ICONS.Project }} />
              </div>
              <span class="project-item-name">${p.project_id}</span>
              <span class="project-item-count">${p.node_count}</span>
            </div>
          `)}
        </div>
      `}
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Toolbar
// ---------------------------------------------------------------------------

function Toolbar({
  mode, onSwitchMode,
  selectedNode, isExpanded, showLabels, showMinimap,
  onFitView, onResetLayout, onExpandSelected, onCollapseSelected,
  onCollapseAll, onExpandAll, onToggleLabels, onToggleMinimap,
}) {
  return html`
    <div class="graph-toolbar">
      <!-- Topology / Expanded mode toggle -->
      <div class="mode-toggle">
        <button class=${'mode-btn' + (mode === 'topology' ? ' active' : '')}
                onClick=${() => onSwitchMode('topology')}>Topology</button>
        <button class=${'mode-btn' + (mode === 'expanded' ? ' active' : '')}
                onClick=${() => onSwitchMode('expanded')}>Expanded</button>
      </div>
      <div class="graph-toolbar-sep"></div>

      <button class="graph-toolbar-btn" onClick=${onFitView} title="Fit view">Fit</button>
      <button class="graph-toolbar-btn" onClick=${onResetLayout} title="Re-run layout">Reset</button>
      <div class="graph-toolbar-sep"></div>

      ${selectedNode && html`
        <button class="graph-toolbar-btn graph-toolbar-btn--action" onClick=${onExpandSelected}
                title="Expand selected node">Expand</button>
      `}
      ${selectedNode && isExpanded && html`
        <button class="graph-toolbar-btn graph-toolbar-btn--action" onClick=${onCollapseSelected}
                title="Collapse this expansion">Collapse</button>
      `}
      <button class="graph-toolbar-btn" onClick=${onCollapseAll} title="Collapse all">
        Collapse All
      </button>
      <button class="graph-toolbar-btn graph-toolbar-btn--danger" onClick=${onExpandAll}
              title="Expand all visible nodes (may be slow)">Expand All</button>
      <div class="graph-toolbar-sep"></div>
      <button class=${'graph-toolbar-btn' + (showLabels ? ' active' : '')} onClick=${onToggleLabels}>
        Labels
      </button>
      <button class=${'graph-toolbar-btn' + (showMinimap ? ' active' : '')} onClick=${onToggleMinimap}>
        Map
      </button>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// RightPanel
// ---------------------------------------------------------------------------

function RightPanel({ selectedNode, neighborData, onNavigate }) {
  if (!selectedNode) {
    return html`
      <div class="graph-right-panel inspector-hidden">
        <div class="node-detail-empty">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style=${{ opacity: 0.3 }}>
            <circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="3"/>
          </svg>
          <div>Click a node to inspect it</div>
        </div>
      </div>
    `;
  }

  // Region group nodes have a simplified detail view
  if (selectedNode.label === 'RegionGroup') {
    return html`
      <div class="graph-right-panel inspector-active">
        <div class="node-detail-header" style=${{ borderLeft: '3px solid #64748b' }}>
          <div class="node-detail-icon-row">
            <div class="node-detail-big-icon" style=${{ background: 'rgba(100,116,139,0.1)', color: '#64748b' }}>
              <span dangerouslySetInnerHTML=${{ __html: ICONS.RegionGroup }} />
            </div>
            <div style=${{ minWidth: 0 }}>
              <div class="node-detail-title">${selectedNode.display_name}</div>
              <div class="node-detail-subtitle">Region · ${selectedNode.count} subnets</div>
            </div>
          </div>
        </div>
        <div class="node-detail-body">
          <div class="node-detail-section">
            <div class="node-detail-section-title">Presentation Node</div>
            <p style=${{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.6 }}>
              This is a UI-only group node aggregating ${selectedNode.count} subnets in region <strong>${selectedNode.region}</strong>.
              Double-click to expand individual subnets.
            </p>
          </div>
        </div>
      </div>
    `;
  }

  const c = nodeCfg(selectedNode.label);
  const icon = ICONS[selectedNode.label] || ICONS.Unknown;

  const relsByType = {};
  const neighborMap = {};
  if (neighborData) {
    (neighborData.neighbors || []).forEach(n => { neighborMap[n.asset_uuid] = n; });
    (neighborData.relationships || []).forEach(r => {
      const key = r.relationship_type;
      if (!relsByType[key]) relsByType[key] = [];
      const isOut = r.source_uuid === selectedNode.asset_uuid;
      const otherUuid = isOut ? r.target_uuid : r.source_uuid;
      relsByType[key].push({ ...r, otherUuid, direction: isOut ? '→' : '←' });
    });
  }

  return html`
    <div class="graph-right-panel inspector-active">
      <div class="node-detail-header" style=${{ borderLeft: `3px solid ${c.accent}` }}>
        <div class="node-detail-icon-row">
          <div class="node-detail-big-icon" style=${{ background: c.bg, color: c.accent }}>
            <span dangerouslySetInnerHTML=${{ __html: icon }} />
          </div>
          <div style=${{ minWidth: 0 }}>
            <div class="node-detail-title">${selectedNode.display_name}</div>
            <div class="node-detail-subtitle">${c.label}${selectedNode.region ? ' · ' + selectedNode.region : ''}</div>
          </div>
        </div>
      </div>

      <div class="node-detail-body">
        <div class="node-detail-section">
          <div class="node-detail-section-title">Identity</div>
          <div class="node-detail-kv">
            ${[
              ['UUID',     selectedNode.asset_uuid.slice(0, 26) + '…'],
              ['Type',     selectedNode.resource_type],
              ['Provider', (selectedNode.provider || '').toUpperCase()],
              ['Project',  selectedNode.project_id],
              ['Region',   selectedNode.region || 'global'],
            ].map(([key, val]) => html`
              <div key=${key} class="node-detail-kv-row">
                <span class="node-detail-key">${key}</span>
                <span class="node-detail-val"
                      style=${{ fontFamily: key === 'UUID' ? 'monospace' : 'inherit',
                                 fontSize: key === 'UUID' ? 10 : 'inherit' }}>${val}</span>
              </div>
            `)}
          </div>
        </div>

        <div class="node-detail-section">
          <div class="node-detail-section-title">Infrastructure Context</div>
          <div class="node-detail-kv">
            ${(() => {
              if (!neighborData) return html`<div class="node-detail-loading" style=${{ fontSize: 11, color: 'var(--text-dim)' }}>Loading…</div>`;
              const rows = [];
              const vpc = (neighborData.neighbors || []).find(n => n.label === 'VPCNetwork');
              if (vpc) rows.push(['VPC', vpc.display_name]);
              const subnet = (neighborData.neighbors || []).find(n => n.label === 'Subnet');
              if (subnet) rows.push(['Subnet', subnet.display_name]);
              const fwCount = (neighborData.relationships || []).filter(r => r.relationship_type === 'HAS_FIREWALL_RULE').length;
              if (fwCount > 0) rows.push(['Firewalls', fwCount]);
              const saCount = (neighborData.relationships || []).filter(r => r.relationship_type === 'USES_SERVICE_ACCOUNT').length;
              if (saCount > 0) rows.push(['Service Accts', saCount]);
              const totalN = (neighborData.neighbors || []).length;
              const totalR = (neighborData.relationships || []).length;
              if (totalN > 0) rows.push(['Neighbors', totalN + ' nodes · ' + totalR + ' edges']);
              if (rows.length === 0) return html`<div style=${{ fontSize: 11, color: 'var(--text-muted)' }}>No context available</div>`;
              return rows.map(([key, val]) => html`
                <div key=${key} class="node-detail-kv-row">
                  <span class="node-detail-key">${key}</span>
                  <span class="node-detail-val">${val}</span>
                </div>
              `);
            })()}
          </div>
        </div>

        ${Object.keys(relsByType).length > 0 && html`
          <div class="node-detail-section">
            <div class="node-detail-section-title">Relationships</div>
            ${Object.entries(relsByType).map(([relType, rels]) => {
              const edgeColor = EDGE_COLORS[relType] || '#6b7280';
              return html`
                <div key=${relType} class="node-detail-rel-group">
                  <div class="node-detail-rel-group-header">
                    <span class="node-detail-rel-dot" style=${{ background: edgeColor }}></span>
                    <span class="node-detail-rel-type-label">${relType.replace(/_/g, ' ')}</span>
                    <span class="node-detail-rel-count">${rels.length}</span>
                  </div>
                  ${rels.map((r, i) => {
                    const nbr = neighborMap[r.otherUuid];
                    const nCfg = nbr ? nodeCfg(nbr.label) : nodeCfg('Unknown');
                    return html`
                      <div key=${i} class="node-detail-rel-item"
                           onClick=${() => nbr && onNavigate(nbr)}>
                        <span class="node-detail-rel-dir">${r.direction}</span>
                        ${nbr ? html`
                          <span class="node-detail-rel-icon" style=${{ color: nCfg.accent }}
                                dangerouslySetInnerHTML=${{ __html: ICONS[nbr.label] || ICONS.Unknown }} />
                          <span class="node-detail-rel-target">${nbr.display_name}</span>
                        ` : html`
                          <span class="node-detail-rel-target"
                                style=${{ fontFamily: 'monospace', fontSize: 10 }}>
                            ${r.otherUuid.slice(0, 20)}…
                          </span>
                        `}
                      </div>
                    `;
                  })}
                </div>
              `;
            })}
          </div>
        `}

        ${[['Threat Modeling', 'Phase 3'], ['Attack Paths', 'Phase 4'], ['Risk Score', 'Phase 5']].map(([name, phase]) => html`
          <div key=${name} class="node-detail-placeholder">
            <div class="node-detail-placeholder-title">${name}</div>
            <div class="node-detail-placeholder-badge">${phase}</div>
          </div>
        `)}
      </div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// GraphSkeleton — pulse placeholder shown while loading a project graph
// ---------------------------------------------------------------------------

function GraphSkeleton() {
  return html`
    <div class="graph-skeleton-wrap">
      <div class="graph-skeleton-center">
        <div class="graph-skeleton-pill"></div>
      </div>
      <div class="graph-skeleton-row">
        <div class="graph-skeleton-hex"></div>
        <div class="graph-skeleton-hex" style=${{ animationDelay: '0.15s' }}></div>
      </div>
      <div class="graph-skeleton-row">
        <div class="graph-skeleton-card"></div>
        <div class="graph-skeleton-card" style=${{ animationDelay: '0.1s' }}></div>
        <div class="graph-skeleton-card" style=${{ animationDelay: '0.2s' }}></div>
      </div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// EmptyState
// ---------------------------------------------------------------------------

function EmptyState() {
  return html`
    <div class="graph-empty-state">
      <div style=${{ fontSize: 48, opacity: 0.12, marginBottom: 16 }}>⬡</div>
      <div class="graph-empty-title">No infrastructure graph yet</div>
      <div class="graph-empty-body">
        Run a discovery scan to build the infrastructure graph for your project.
      </div>
      <a href="/discovery-runs"
         style=${{ display: 'inline-block', marginTop: 8, padding: '8px 20px',
                   background: 'linear-gradient(175deg, #78adfa, #4f8ef7, #3070ee)',
                   borderRadius: 6, color: '#fff', fontSize: 12, fontWeight: 600, textDecoration: 'none' }}>
        Go to Discovery
      </a>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// InnerApp — all state; inside ReactFlowProvider for useReactFlow
// ---------------------------------------------------------------------------

function InnerApp() {
  const { fitView, setCenter, getNode } = useReactFlow();

  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [projects, setProjects]       = useState([]);
  const [activeProject, setActiveProject] = useState(null);
  const [summary, setSummary]         = useState(null);
  const [loading, setLoading]         = useState(false);
  const [selectedNode, setSelectedNode] = useState(null);
  const [neighborData, setNeighborData] = useState(null);
  const [showLabels, setShowLabels]   = useState(false);
  const [showMinimap, setShowMinimap] = useState(true);
  const [hiddenTypes, setHiddenTypes] = useState(new Set());
  const [hiddenRels, setHiddenRels]   = useState(new Set());
  const [pulsingId, setPulsingId]     = useState(null);
  const [hoveredNode, setHoveredNode] = useState(null); // temporary hover focus
  const [mode, setMode]               = useState('topology'); // 'topology' | 'expanded'

  // Refs — mutations don't cause rerenders
  const allNodesRef    = useRef([]);          // all flow-nodes for this project (full, unfiltered)
  const allEdgesRef    = useRef([]);          // all flow-edges for this project
  const fetchedUuids   = useRef(new Set());   // UUIDs we've called /neighbors/ for
  const expansionMap   = useRef(new Map());   // nodeId → Set<introduced_nodeId>
  const regionGroupsRef = useRef(new Map());  // pnode:id → rgFlowNode (for re-insertion on collapse)
  const budgetStateRef = useRef({ nodes: [], edges: [] }); // saved budget state for collapseAll
  const zoomRef        = useRef(1);           // current viewport zoom (for label visibility threshold)
  const lastPaneClickTs = useRef(0);          // timestamp of last pane click (double-click-to-fit)

  // Load summary and projects on mount
  useEffect(() => {
    apiGet('/summary').then(setSummary).catch(() => {});
    apiGet('/projects')
      .then(data => {
        setProjects(data || []);
        if (data && data.length === 1) loadProject(data[0]);
      })
      .catch(() => {});
  }, []);

  // Sync edge labels when toggle or zoom threshold changes
  useEffect(() => {
    setEdges(prev => prev.map(e => {
      const relType = e.data && e.data.relationship_type ? e.data.relationship_type : '';
      const showLabel = showLabels && zoomRef.current >= LABEL_ZOOM_THRESHOLD;
      return {
        ...e,
        label: showLabel ? (REL_LABELS[relType] || relType.replace(/_/g, ' ')) : '',
      };
    }));
  }, [showLabels]);

  async function loadProject(p) {
    setActiveProject(p.project_id);
    setMode('topology');
    setLoading(true);
    setSelectedNode(null);
    setNeighborData(null);
    fetchedUuids.current.clear();
    expansionMap.current.clear();
    regionGroupsRef.current.clear();
    try {
      const data = await apiGet(`/project/${encodeURIComponent(p.project_id)}`);
      const rawNodes = (data.nodes || []).map(buildNode);
      const rawEdges = (data.relationships || []).map(r => buildEdge(r, showLabels));

      // Cache full set for expansions and mode switching
      allNodesRef.current = rawNodes;
      allEdgesRef.current = rawEdges;

      const { budgetNodes, budgetEdges } = applyRenderingBudget(rawNodes, rawEdges, rawNodes);
      const laid = applyRadialLayout(budgetNodes, budgetEdges);
      budgetStateRef.current = { nodes: laid, edges: budgetEdges };

      setNodes(laid);
      setEdges(budgetEdges);
      setTimeout(() => fitView({ duration: 400, padding: 0.12 }), 100);
    } catch (_) {
    } finally {
      setLoading(false);
    }
  }

  // Switch between Topology and Expanded modes
  const switchMode = useCallback((newMode) => {
    if (newMode === mode) return;
    setMode(newMode);
    setSelectedNode(null);
    setNeighborData(null);
    expansionMap.current.clear();
    regionGroupsRef.current.clear();

    if (newMode === 'expanded') {
      const { expandedNodes, expandedEdges } = buildExpandedNodes(allNodesRef.current, allEdgesRef.current);
      const laid = applyRadialLayout(expandedNodes, expandedEdges);
      setNodes(laid);
      setEdges(expandedEdges);
      setTimeout(() => fitView({ duration: 400, padding: 0.12 }), 100);
    } else {
      const { budgetNodes, budgetEdges } = applyRenderingBudget(allNodesRef.current, allEdgesRef.current, allNodesRef.current);
      const laid = applyRadialLayout(budgetNodes, budgetEdges);
      budgetStateRef.current = { nodes: laid, edges: budgetEdges };
      setNodes(laid);
      setEdges(budgetEdges);
      setTimeout(() => fitView({ duration: 400, padding: 0.12 }), 100);
    }
  }, [mode, fitView]);

  // Reset layout: re-run radial layout on currently visible nodes
  const handleResetLayout = useCallback(() => {
    setNodes(prev => applyRadialLayout(prev, edges));
    setTimeout(() => fitView({ duration: 400, padding: 0.12 }), 50);
  }, [edges, fitView]);

  // Expand a RegionGroup presentation node
  const expandRegionGroup = useCallback((rgNode) => {
    const pnodeId = rgNode.id;
    if (expansionMap.current.has(pnodeId)) return; // already expanded

    const childIds = new Set(rgNode.data.childIds);
    const childFlowNodes = allNodesRef.current.filter(n => childIds.has(n.id));
    if (!childFlowNodes.length) return;

    const { x, y } = rgNode.position;
    const count = childFlowNodes.length;
    const NODE_W = 160, NODE_H = 64;
    const RING_R = 110;
    const positioned = childFlowNodes.map((n, i) => {
      const angle = (2 * Math.PI * i / count) - Math.PI / 2;
      return {
        ...n,
        position: {
          x: x + NODE_W / 2 + Math.cos(angle) * RING_R - NODE_W / 2,
          y: y + NODE_H / 2 + Math.sin(angle) * RING_R - NODE_H / 2,
        },
      };
    });

    // Find edges from allEdgesRef connecting these subnets to visible nodes
    const currentIds = new Set(nodes.map(n => n.id).filter(id => id !== pnodeId));
    const subnetEdges = allEdgesRef.current.filter(e => {
      const srcChild = childIds.has(e.source);
      const tgtChild = childIds.has(e.target);
      if (!srcChild && !tgtChild) return false;
      const otherEnd = srcChild ? e.target : e.source;
      return currentIds.has(otherEnd) || childIds.has(otherEnd);
    });

    setNodes(prev => {
      const withoutRg = prev.filter(n => n.id !== pnodeId);
      const existingIds = new Set(withoutRg.map(n => n.id));
      const toAdd = positioned.filter(n => !existingIds.has(n.id));
      return [...withoutRg, ...toAdd];
    });

    setEdges(prev => {
      const withoutPnode = prev.filter(e => e.source !== pnodeId && e.target !== pnodeId);
      const existingEdgeIds = new Set(withoutPnode.map(e => e.id));
      const toAdd = subnetEdges
        .filter(e => !existingEdgeIds.has(e.id))
        .map(e => ({ ...e, label: showLabels ? (e.data && e.data.relationship_type ? e.data.relationship_type.replace(/_/g, ' ') : '') : '' }));
      return [...withoutPnode, ...toAdd];
    });

    expansionMap.current.set(pnodeId, new Set(childFlowNodes.map(n => n.id)));
    regionGroupsRef.current.set(pnodeId, rgNode);
  }, [nodes, edges, showLabels]);

  // Expand a regular node's neighborhood
  const expandNode = useCallback(async (nodeId, nodePosition) => {
    if (fetchedUuids.current.has(nodeId)) return;
    fetchedUuids.current.add(nodeId);

    try {
      const data = await apiGet(`/neighbors/${encodeURIComponent(nodeId)}`);
      const allNeighbors = data.neighbors || [];
      const allRels      = data.relationships || [];

      const existingIds = new Set(nodes.map(n => n.id));
      const newNeighbors = allNeighbors.filter(n => !existingIds.has(n.asset_uuid));
      if (!newNeighbors.length && !allRels.length) return;

      const cx = nodePosition ? nodePosition.x : 0;
      const cy = nodePosition ? nodePosition.y : 0;

      const RING_RADII = {
        FirewallRule: 80, Subnet: 110,
        ComputeInstance: 170, LoadBalancer: 170, GKECluster: 170,
        ServiceAccount: 240, StaticIPAddress: 240,
        StorageBucket: 240, CloudSQLInstance: 240,
      };
      const byRadius = new Map();
      newNeighbors.forEach(n => {
        const r = RING_RADII[n.label] || 220;
        if (!byRadius.has(r)) byRadius.set(r, []);
        byRadius.get(r).push(n);
      });

      const introduced = new Set();
      const newRFNodes = [];
      byRadius.forEach((group, radius) => {
        const step = group.length > 1 ? (2 * Math.PI) / group.length : 0;
        group.forEach((n, i) => {
          introduced.add(n.asset_uuid);
          const angle = step * i - Math.PI / 2;
          newRFNodes.push({
            ...buildNode(n),
            position: { x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius },
          });
        });
      });

      const existingEdgeIds = new Set(edges.map(e => e.id));
      const newRFEdges = allRels.map(r => buildEdge(r, showLabels)).filter(e => !existingEdgeIds.has(e.id));

      setNodes(prev => {
        const updatedPrev = prev.map(n =>
          n.id === nodeId ? { ...n, data: { ...n.data, _expanded: true } } : n
        );
        const prevIds = new Set(updatedPrev.map(p => p.id));
        return [...updatedPrev, ...newRFNodes.filter(n => !prevIds.has(n.id))];
      });
      setEdges(prev => [...prev, ...newRFEdges]);

      if (introduced.size > 0) expansionMap.current.set(nodeId, introduced);
    } catch (_) {}
  }, [nodes, edges, showLabels]);

  // Collapse a node's expansion (handles both regular nodes and region groups)
  const collapseNode = useCallback((nodeId) => {
    const introduced = expansionMap.current.get(nodeId);
    if (!introduced || !introduced.size) return;
    expansionMap.current.delete(nodeId);

    const rgNode = regionGroupsRef.current.get(nodeId);

    if (rgNode) {
      // Re-insert region group node + restore its budget edges
      const budgetEdgesForRg = budgetStateRef.current.edges.filter(e =>
        e.source === nodeId || e.target === nodeId
      );
      setNodes(prev => {
        const withoutChildren = prev.filter(n => !introduced.has(n.id));
        return [...withoutChildren, rgNode];
      });
      setEdges(prev => {
        const withoutChildren = prev.filter(e => !introduced.has(e.source) && !introduced.has(e.target));
        const existingIds = new Set(withoutChildren.map(e => e.id));
        const toAdd = budgetEdgesForRg.filter(e => !existingIds.has(e.id));
        return [...withoutChildren, ...toAdd];
      });
      regionGroupsRef.current.delete(nodeId);
    } else {
      setNodes(prev => prev
        .filter(n => !introduced.has(n.id))
        .map(n => n.id === nodeId ? { ...n, data: { ...n.data, _expanded: false } } : n)
      );
      setEdges(prev => prev.filter(e => !introduced.has(e.source) && !introduced.has(e.target)));
    }
  }, []);

  // Collapse all: restore to saved budget state for cleanest result
  const collapseAll = useCallback(() => {
    expansionMap.current.clear();
    regionGroupsRef.current.clear();
    if (budgetStateRef.current.nodes.length > 0) {
      setNodes(budgetStateRef.current.nodes);
      setEdges(budgetStateRef.current.edges);
    } else {
      setNodes(prev => prev.map(n => ({ ...n, data: { ...n.data, _expanded: false } })));
    }
  }, []);

  // Expand all visible nodes
  const expandAll = useCallback(async () => {
    const count = nodes.length;
    if (!window.confirm(`Expand all ${count} visible nodes? This may be slow for large graphs.`)) return;
    for (const node of nodes) {
      if (node.type === 'regionGroup') {
        expandRegionGroup(node);
      } else {
        const rfNode = getNode(node.id);
        await expandNode(node.id, rfNode ? rfNode.position : node.position);
      }
    }
    setTimeout(() => fitView({ duration: 400, padding: 0.1 }), 200);
  }, [nodes, expandNode, expandRegionGroup, getNode, fitView]);

  // Node click: lock focus and load neighbor details
  const handleNodeClick = useCallback(async (_, node) => {
    setHoveredNode(null);
    setSelectedNode(node.data);
    if (node.type !== 'regionGroup') {
      try {
        const data = await apiGet(`/neighbors/${encodeURIComponent(node.id)}`);
        setNeighborData(data);
      } catch (_) { setNeighborData(null); }
    } else {
      setNeighborData(null);
    }
  }, []);

  // Node double-click: expand
  const handleNodeDoubleClick = useCallback((_, node) => {
    if (node.type === 'regionGroup') {
      expandRegionGroup(node);
    } else {
      expandNode(node.id, node.position);
    }
  }, [expandNode, expandRegionGroup]);

  // Navigate to a neighbor (from inspector relationship links)
  const navigateTo = useCallback(async (nodeData) => {
    const rfNode = getNode(nodeData.asset_uuid);
    if (rfNode) {
      setCenter(rfNode.position.x + 80, rfNode.position.y + 32, { zoom: 1.2, duration: 300 });
      setSelectedNode(nodeData);
      setPulsingId(nodeData.asset_uuid);
      setTimeout(() => setPulsingId(null), 1500);
      try {
        const data = await apiGet(`/neighbors/${encodeURIComponent(nodeData.asset_uuid)}`);
        setNeighborData(data);
      } catch (_) {}
    } else {
      const newNode = { ...buildNode(nodeData), position: { x: 0, y: 0 } };
      setNodes(prev => [...prev, newNode]);
      await expandNode(nodeData.asset_uuid, { x: 0, y: 0 });
      setSelectedNode(nodeData);
    }
  }, [getNode, setCenter, expandNode]);

  const handleSearchResult = useCallback(async (nodeData) => {
    await navigateTo(nodeData);
  }, [navigateTo]);

  const toggleType = useCallback((type) => {
    setHiddenTypes(prev => { const n = new Set(prev); n.has(type) ? n.delete(type) : n.add(type); return n; });
  }, []);

  const toggleRel = useCallback((rel) => {
    setHiddenRels(prev => { const n = new Set(prev); n.has(rel) ? n.delete(rel) : n.add(rel); return n; });
  }, []);

  // Focus mode: dim nodes not adjacent to the effective focus node.
  // Click locks focus (selectedNode); hover gives temporary focus when nothing is locked.
  const displayNodes = useMemo(() => {
    const withVisibility = nodes.map(n => ({
      ...n,
      hidden: hiddenTypes.has(n.data.label),
      className: n.id === pulsingId ? 'pulsing' : '',
    }));

    const effectiveNode = selectedNode || (hoveredNode && hoveredNode.data);
    if (!effectiveNode || !effectiveNode.asset_uuid) return withVisibility;

    const focusedIds = new Set([effectiveNode.asset_uuid]);
    edges.forEach(e => {
      if (e.source === effectiveNode.asset_uuid || e.target === effectiveNode.asset_uuid) {
        focusedIds.add(e.source);
        focusedIds.add(e.target);
      }
    });

    return withVisibility.map(n => ({
      ...n,
      data: { ...n.data, dimmed: !focusedIds.has(n.id) },
    }));
  }, [nodes, edges, hiddenTypes, pulsingId, selectedNode, hoveredNode]);

  const displayEdges = useMemo(() => {
    const visIds = new Set(displayNodes.filter(n => !n.hidden).map(n => n.id));
    const filtered = edges.filter(e =>
      visIds.has(e.source) && visIds.has(e.target) &&
      !(e.data && hiddenRels.has(e.data.relationship_type))
    );

    const effectiveNode = selectedNode || (hoveredNode && hoveredNode.data);
    if (!effectiveNode || !effectiveNode.asset_uuid) return filtered;

    return filtered.map(e => {
      const isFocused = e.source === effectiveNode.asset_uuid || e.target === effectiveNode.asset_uuid;
      return {
        ...e,
        style: isFocused
          ? { stroke: '#94a3b8', strokeWidth: 2, opacity: 0.9, strokeLinecap: 'round' }
          : { ...e.style, opacity: 0.08 },
        animated: isFocused,
      };
    });
  }, [edges, displayNodes, hiddenRels, selectedNode, hoveredNode]);

  const isSelectedExpanded = selectedNode &&
    expansionMap.current.has(selectedNode.asset_uuid);

  const isEmpty = !loading && nodes.length === 0 && activeProject;

  return html`
    <div style=${{ display: 'flex', height: '100%', width: '100%', overflow: 'hidden' }}>
      <${LeftPanel}
        summary=${summary}
        projects=${projects}
        activeProject=${activeProject}
        onSelectProject=${loadProject}
        hiddenTypes=${hiddenTypes}
        onToggleType=${toggleType}
        hiddenRels=${hiddenRels}
        onToggleRel=${toggleRel}
        onSearchResult=${handleSearchResult}
        nodes=${nodes}
      />

      <div class="graph-canvas" style=${{ position: 'relative', flex: 1 }}>
        ${loading && html`<${GraphSkeleton} />`}
        ${isEmpty && html`<${EmptyState} />`}
        ${!loading && !isEmpty && html`
          <${ReactFlow}
            nodes=${displayNodes}
            edges=${displayEdges}
            nodeTypes=${nodeTypes}
            onNodesChange=${onNodesChange}
            onEdgesChange=${onEdgesChange}
            onNodeClick=${handleNodeClick}
            onNodeDoubleClick=${handleNodeDoubleClick}
            onNodeMouseEnter=${(_, node) => { if (!selectedNode) setHoveredNode(node); }}
            onNodeMouseLeave=${()        => { if (!selectedNode) setHoveredNode(null); }}
            onPaneClick=${() => {
              const now = Date.now();
              if (now - lastPaneClickTs.current < 280) fitView({ duration: 400, padding: 0.12 });
              lastPaneClickTs.current = now;
              setSelectedNode(null);
              setHoveredNode(null);
            }}
            onMoveEnd=${(_, vp) => { zoomRef.current = vp.zoom; }}
            fitView
            fitViewOptions=${{ padding: 0.12 }}
            panOnScroll
            panOnScrollMode="free"
            panOnDrag=${[1, 2]}
            zoomOnPinch
            zoomOnDoubleClick=${false}
            minZoom=${0.3}
            maxZoom=${2.5}
          >
            <${Background} variant=${BackgroundVariant.Dots} gap=${24} color="rgba(255,255,255,0.04)" />
            <${Controls} showInteractive=${false} />
            ${showMinimap && html`
              <${MiniMap}
                nodeColor=${n => {
                  const label = n.data && n.data.label;
                  return (NODE_CONFIG[label] ? NODE_CONFIG[label].accent : '#6b7280') + 'cc';
                }}
                maskColor="rgba(10,10,14,0.75)"
                style=${{ right: 16, bottom: 16 }}
                zoomable
                pannable
              />
            `}
          <//>
          <div class="graph-stats-widget">
            <div class="graph-stat">
              <div class="graph-stat-value">${displayNodes.filter(n => !n.hidden).length}</div>
              <div class="graph-stat-label">Nodes</div>
            </div>
            <div class="graph-stat">
              <div class="graph-stat-value">${displayEdges.length}</div>
              <div class="graph-stat-label">Edges</div>
            </div>
            ${activeProject && html`
              <div class="graph-stat">
                <div class="graph-stat-value"
                     style=${{ fontSize: 9, fontWeight: 500, maxWidth: 80, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', lineHeight: 1.4 }}>
                  ${activeProject}
                </div>
                <div class="graph-stat-label">Project</div>
              </div>
            `}
          </div>
        `}
        <${Toolbar}
          mode=${mode}
          onSwitchMode=${switchMode}
          selectedNode=${selectedNode}
          isExpanded=${isSelectedExpanded}
          showLabels=${showLabels}
          showMinimap=${showMinimap}
          onFitView=${() => fitView({ duration: 350, padding: 0.12 })}
          onResetLayout=${handleResetLayout}
          onExpandSelected=${() => {
            if (!selectedNode) return;
            const rfNode = getNode(selectedNode.asset_uuid);
            if (selectedNode.label === 'RegionGroup') {
              const rgFlowNode = nodes.find(n => n.id === selectedNode.asset_uuid);
              if (rgFlowNode) expandRegionGroup(rgFlowNode);
            } else {
              expandNode(selectedNode.asset_uuid, rfNode ? rfNode.position : { x: 0, y: 0 });
            }
          }}
          onCollapseSelected=${() => selectedNode && collapseNode(selectedNode.asset_uuid)}
          onCollapseAll=${collapseAll}
          onExpandAll=${expandAll}
          onToggleLabels=${() => setShowLabels(v => !v)}
          onToggleMinimap=${() => setShowMinimap(v => !v)}
        />
      </div>

      <${RightPanel}
        selectedNode=${selectedNode}
        neighborData=${neighborData}
        onNavigate=${navigateTo}
      />
    </div>
  `;
}

// ---------------------------------------------------------------------------
// GraphExplorerApp — ReactFlowProvider wrapper
// ---------------------------------------------------------------------------

function GraphExplorerApp() {
  return html`
    <${ReactFlowProvider}>
      <${InnerApp} />
    <//>
  `;
}

// ---------------------------------------------------------------------------
// Mount
// ---------------------------------------------------------------------------

const root = document.getElementById('graph-root');
if (root) {
  createRoot(root).render(createElement(GraphExplorerApp));
}
