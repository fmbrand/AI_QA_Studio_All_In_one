"use client";

// Small SVG charts for QA reports. Colors come from --viz-* tokens (validated categorical slots and the fixed
// status palette); every chart has a hover tooltip, a legend when it has two or more series, and a table view.

import { useState } from "react";

export interface Series {
  key: string;
  label: string;
  color: string; // a CSS value such as "var(--viz-1)"
}

type Row = { label: string } & Record<string, number | string | null>;

function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <ul className="flex flex-wrap gap-3 text-xs text-muted-foreground" aria-hidden>
      {series.map((s) => (
        <li key={s.key} className="flex items-center gap-1.5">
          <span className="inline-block size-2.5 rounded-sm" style={{ background: s.color }} />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

function TableView({ rows, series, format }: { rows: Row[]; series: Series[]; format: (v: number) => string }) {
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-muted-foreground">Show as table</summary>
      <table className="mt-2 w-full text-left">
        <thead>
          <tr className="text-muted-foreground">
            <th className="py-1 font-medium" />
            {series.map((s) => <th key={s.key} className="py-1 text-right font-medium">{s.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-t">
              <td className="py-1">{r.label}</td>
              {series.map((s) => (
                <td key={s.key} className="py-1 text-right tabular-nums">{r[s.key] == null ? "—" : format(Number(r[s.key]))}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function Tooltip({ row, series, format }: { row: Row; series: Series[]; format: (v: number) => string }) {
  return (
    <div className="pointer-events-none rounded-md border bg-popover px-2 py-1 text-xs shadow-sm">
      <p className="font-medium">{row.label}</p>
      {series.map((s) => (
        <p key={s.key} className="flex items-center gap-1.5">
          <span className="inline-block size-2 rounded-sm" style={{ background: s.color }} />
          {s.label}: <span className="tabular-nums">{row[s.key] == null ? "—" : format(Number(row[s.key]))}</span>
        </p>
      ))}
    </div>
  );
}

const H = 180;
const PAD = { top: 8, bottom: 24, left: 32 };

function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return Math.ceil(v / p) * p;
}

/** Vertical bars; `stacked` stacks the series, otherwise they sit side by side. */
export function BarChart({ title, rows, series, stacked = false, format = String, max, showValues = false }: {
  title: string;
  rows: Row[];
  series: Series[];
  stacked?: boolean;
  format?: (v: number) => string;
  max?: number;
  showValues?: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const totals = rows.map((r) => (stacked ? series.reduce((a, s) => a + Number(r[s.key] ?? 0), 0) : Math.max(...series.map((s) => Number(r[s.key] ?? 0)))));
  const top = max ?? niceMax(Math.max(0, ...totals));
  const width = Math.max(rows.length * (stacked ? 14 : 18 * series.length + 10), 240);
  const slot = (width - PAD.left) / Math.max(rows.length, 1);
  const barW = Math.min(stacked ? slot - 4 : (slot - 8) / series.length - 2, 28);
  const y = (v: number) => PAD.top + (H - PAD.top - PAD.bottom) * (1 - v / top);
  const labelEvery = Math.ceil(rows.length / 10);
  return (
    <figure className="grid gap-2">
      <figcaption className="text-sm font-medium">{title}</figcaption>
      <Legend series={series} />
      <div className="relative">
        <svg viewBox={`0 0 ${width} ${H}`} className="h-48 w-full" role="img" aria-label={title} preserveAspectRatio="none">
          {[0, 0.5, 1].map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width} y1={y(top * t)} y2={y(top * t)} stroke="var(--border)" strokeWidth={1} />
              <text x={PAD.left - 4} y={y(top * t) + 3} textAnchor="end" fontSize={9} fill="var(--muted-foreground)">{format(top * t)}</text>
            </g>
          ))}
          {rows.map((r, i) => {
            const x0 = PAD.left + i * slot + (slot - (stacked ? barW : (barW + 2) * series.length)) / 2;
            let acc = 0;
            return (
              <g key={r.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={PAD.left + i * slot} y={0} width={slot} height={H} fill="transparent" />
                {series.map((s, j) => {
                  const v = Number(r[s.key] ?? 0);
                  if (v <= 0) return null;
                  const yTop = y(stacked ? acc + v : v);
                  const yBottom = y(stacked ? acc : 0);
                  acc += v;
                  const x = stacked ? x0 : x0 + j * (barW + 2);
                  // 2px surface gap between stacked segments; rounded data end
                  const h = Math.max(1, yBottom - yTop - (stacked ? 2 : 0));
                  return <rect key={s.key} x={x} y={yTop} width={barW} height={h} rx={Math.min(4, barW / 2)} fill={s.color}
                    opacity={hover === null || hover === i ? 1 : 0.55} />;
                })}
                {showValues && !stacked && series.length === 1 && Number(r[series[0].key] ?? 0) > 0 && (
                  <text x={x0 + barW / 2} y={y(Number(r[series[0].key])) - 3} textAnchor="middle" fontSize={9} fill="var(--foreground)">
                    {format(Number(r[series[0].key]))}
                  </text>
                )}
                {i % labelEvery === 0 && (
                  <text x={PAD.left + i * slot + slot / 2} y={H - 8} textAnchor="middle" fontSize={9} fill="var(--muted-foreground)">{r.label}</text>
                )}
              </g>
            );
          })}
        </svg>
        {hover !== null && rows[hover] && (
          <div className="absolute top-0" style={{ left: `${Math.min(80, ((PAD.left + hover * slot) / width) * 100)}%` }}>
            <Tooltip row={rows[hover]} series={series} format={format} />
          </div>
        )}
      </div>
      <TableView rows={rows} series={series} format={format} />
    </figure>
  );
}

/** One line over time; points without a value leave a gap. */
export function LineChart({ title, rows, series, format = String, max }: {
  title: string;
  rows: Row[];
  series: Series;
  format?: (v: number) => string;
  max?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const width = Math.max(rows.length * 12, 240);
  const top = max ?? niceMax(Math.max(0, ...rows.map((r) => Number(r[series.key] ?? 0))));
  const step = (width - PAD.left) / Math.max(rows.length - 1, 1);
  const x = (i: number) => PAD.left + i * step;
  const y = (v: number) => PAD.top + (H - PAD.top - PAD.bottom) * (1 - v / top);
  const segments: string[] = [];
  let current = "";
  rows.forEach((r, i) => {
    const v = r[series.key];
    if (v == null) {
      if (current) segments.push(current);
      current = "";
    } else current += `${current ? "L" : "M"}${x(i)},${y(Number(v))}`;
  });
  if (current) segments.push(current);
  const labelEvery = Math.ceil(rows.length / 10);
  return (
    <figure className="grid gap-2">
      <figcaption className="text-sm font-medium">{title}</figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${width} ${H}`} className="h-48 w-full" role="img" aria-label={title} preserveAspectRatio="none"
          onMouseLeave={() => setHover(null)}>
          {[0, 0.5, 1].map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width} y1={y(top * t)} y2={y(top * t)} stroke="var(--border)" strokeWidth={1} />
              <text x={PAD.left - 4} y={y(top * t) + 3} textAnchor="end" fontSize={9} fill="var(--muted-foreground)">{format(top * t)}</text>
            </g>
          ))}
          {segments.map((d, i) => <path key={i} d={d} fill="none" stroke={series.color} strokeWidth={2} vectorEffect="non-scaling-stroke" />)}
          {rows.map((r, i) => (
            <g key={r.label}>
              <rect x={x(i) - step / 2} y={0} width={step} height={H} fill="transparent" onMouseEnter={() => setHover(i)} />
              {r[series.key] != null && (hover === i || rows.length < 15) && (
                <circle cx={x(i)} cy={y(Number(r[series.key]))} r={4} fill={series.color} stroke="var(--card)" strokeWidth={2} />
              )}
              {hover === i && <line x1={x(i)} x2={x(i)} y1={PAD.top} y2={H - PAD.bottom} stroke="var(--muted-foreground)" strokeWidth={1} />}
              {i % labelEvery === 0 && (
                <text x={x(i)} y={H - 8} textAnchor="middle" fontSize={9} fill="var(--muted-foreground)">{r.label}</text>
              )}
            </g>
          ))}
        </svg>
        {hover !== null && rows[hover] && (
          <div className="absolute top-0" style={{ left: `${Math.min(80, (x(hover) / width) * 100)}%` }}>
            <Tooltip row={rows[hover]} series={[series]} format={format} />
          </div>
        )}
      </div>
      <TableView rows={rows} series={[series]} format={format} />
    </figure>
  );
}
