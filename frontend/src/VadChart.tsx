import { useId, useLayoutEffect, useRef, useState } from "react";
import { dimensions, type Dimension, type VAD } from "./types";

export type ChartSeries = {
  key: string;
  kind: "reference" | "model" | "participant";
  label: string;
  color: string;
  values: VAD | null;
};

const palette = [
  "#2867a4",
  "#9b5420",
  "#79519b",
  "#087975",
  "#b13c5e",
  "#647229",
  "#64544b",
];
export function seriesColor(index: number) {
  return palette[index % palette.length];
}
const titles = {
  valence: "Valence",
  arousal: "Arousal",
  dominance: "Dominance",
};

export function score(value: number | undefined) {
  return value === undefined || !Number.isFinite(value)
    ? "Not collected"
    : value.toFixed(3);
}

export function Marker({
  kind,
  color,
  x,
  y,
}: {
  kind: ChartSeries["kind"];
  color: string;
  x: number;
  y: number;
}) {
  const common = { fill: color, stroke: "white", strokeWidth: 2 };
  if (kind === "reference")
    return <path d={`M ${x} ${y - 8} l 8 8 l -8 8 l -8 -8 Z`} {...common} />;
  if (kind === "model")
    return (
      <rect x={x - 6} y={y - 6} width={12} height={12} rx={1} {...common} />
    );
  return <circle cx={x} cy={y} r={6.5} {...common} />;
}

type ChartPoint = ChartSeries & {
  dimension: Dimension;
  value: number;
  x: number;
  y: number;
  labelY?: number;
};

// Keep the exact score beside each point when there is room. Stagger nearby
// labels instead of widening the lanes or changing the plotted score.
function placeLabels(points: ChartPoint[], top: number, bottom: number) {
  const placed: { x: number; y: number; width: number }[] = [];
  return points.map((point) => {
    const width = score(point.value).length * 6.8 + 6;
    const offsets = [-15, 25, -33, 43, -51, 61, -69, 79, -87];
    const labelY = offsets
      .map((offset) => point.y + offset)
      .find((y) =>
        y >= top - 6 && y <= bottom + 23 &&
        !placed.some((label) =>
          Math.abs(point.x - label.x) < (width + label.width) / 2 &&
          Math.abs(y - label.y) < 15,
        ) &&
        !points.some((other) =>
          Math.abs(point.x - other.x) < width / 2 + 8 &&
          y - 12 < other.y + 9 && y + 3 > other.y - 9,
        ),
      );
    if (labelY !== undefined) placed.push({ x: point.x, y: labelY, width });
    return { ...point, labelY };
  });
}

export function VadChart({ series }: { series: ChartSeries[] }) {
  const id = useId();
  const chart = useRef<HTMLDivElement>(null);
  const [availableWidth, setAvailableWidth] = useState(640);
  const [active, setActive] = useState<string | null>(null);
  const [focused, setFocused] = useState<string | null>(null);
  useLayoutEffect(() => {
    const element = chart.current;
    if (!element) return;
    const resize = () =>
      setAvailableWidth(Math.round(element.getBoundingClientRect().width));
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  // Tight lanes keep each dimension together; missing scores take no space.
  const lane = 18;
  const groups = dimensions.map((dimension) =>
    series.filter(({ values }) => values && Number.isFinite(values[dimension])),
  );
  const largestGroup = Math.max(0, ...groups.map((group) => group.length));
  const width = Math.max(
    availableWidth,
    500,
    64 + 3 * (largestGroup * lane + 36),
  );
  const height = 380;
  const top = 40;
  const bottom = 320;
  const groupWidth = (width - 64) / 3;
  const centers = dimensions.map((_, index) => 46 + groupWidth * (index + 0.5));
  const points = dimensions.flatMap((dimension, index) =>
    placeLabels(
      groups[index].map((item, seriesIndex) => {
        const value = item.values![dimension];
        return {
          ...item,
          dimension,
          value,
          x: centers[index] + (seriesIndex - (groups[index].length - 1) / 2) * lane,
          y: bottom - Math.max(0, Math.min(1, value)) * (bottom - top),
        };
      }),
      top,
      bottom,
    ),
  );
  const activePoint = points.find(({ key, dimension }) => `${key}-${dimension}` === active);
  const activeText = activePoint
    ? `${activePoint.label} · ${titles[activePoint.dimension]}: ${score(activePoint.value)}${activePoint.value < 0 || activePoint.value > 1 ? " (outside 0–1)" : ""}`
    : "";
  const tooltipWidth = Math.min(width - 12, activeText.length * 6.8 + 20);
  const tooltipX = activePoint
    ? Math.max(6, Math.min(width - tooltipWidth - 6, activePoint.x - tooltipWidth / 2))
    : 0;
  const tooltipY = activePoint
    ? activePoint.y < top + 50 ? activePoint.y + 18 : activePoint.y - 43
    : 0;
  const outside = series.some(
    ({ values }) =>
      values && dimensions.some((key) => values[key] < 0 || values[key] > 1),
  );
  const description = series
    .map(
      ({ label, values }) =>
        `${label}: ${values ? dimensions.map((key) => `${titles[key]} ${score(values[key])}`).join(", ") : "no scores available"}.`,
    )
    .join(" ");
  return (
    <figure className="vad-figure">
      <div
        className="chart-scroll"
        ref={chart}
        tabIndex={width > availableWidth ? 0 : undefined}
        role="region"
        aria-label={`Score graph${width > availableWidth ? "; scroll horizontally to see all scores" : ""}`}
      >
        <svg
          className="vad-chart"
          style={{ width }}
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-labelledby={`${id}-title ${id}-description`}
        >
          <title id={`${id}-title`}>
            Valence, arousal, and dominance scores
          </title>
          <desc id={`${id}-description`}>
            {description} The vertical scale is zero to one in increments of
            0.1. Scores are grouped by dimension. Markers are spaced horizontally
            to keep equal values visible. Hover or focus a marker for its source
            and score; exact values are also listed in the table below.
          </desc>
          <text x={46} y={19} fill="#52615c" fontSize={12}>
            Normalized score
          </text>
          {dimensions.map((dimension, index) => (
            <g key={dimension} aria-hidden="true">
              <rect
                x={46 + groupWidth * index + 5}
                y={top}
                width={groupWidth - 10}
                height={bottom - top}
                fill="#f5f8f5"
              />
              {index > 0 && (
                <line
                  x1={46 + groupWidth * index}
                  x2={46 + groupWidth * index}
                  y1={top}
                  y2={bottom + 8}
                  stroke="#bac9c0"
                  strokeDasharray="3 4"
                />
              )}
            </g>
          ))}
          {Array.from({ length: 11 }, (_, index) => index / 10).map((tick) => {
            const y = bottom - tick * (bottom - top);
            return (
              <g key={tick}>
                <line
                  x1={46}
                  x2={width - 18}
                  y1={y}
                  y2={y}
                  stroke={tick === 0 || tick === 1 ? "#bac9c0" : "#e0e7e2"}
                />
                <text
                  x={34}
                  y={y + 4}
                  textAnchor="end"
                  fill="#52615c"
                  fontSize={12}
                >
                  {tick.toFixed(1)}
                </text>
              </g>
            );
          })}
          {dimensions.map((dimension, index) => (
            <text
              key={dimension}
              x={centers[index]}
              y={bottom + 40}
              textAnchor="middle"
              fill="#34443e"
              fontSize={15}
            >
              {titles[dimension]}
            </text>
          ))}
          {points.map(({ key, kind, color, label, dimension, value, x, y, labelY }) => {
            const pointId = `${key}-${dimension}`;
            const outOfRange = value < 0 || value > 1;
            const direction = value > 1 ? -1 : 1;
            const accessibleLabel = `${label} · ${titles[dimension]}: ${score(value)}${outOfRange ? " (outside 0–1)" : ""}`;
            const leaderY = labelY === undefined ? y : labelY < y ? labelY + 4 : labelY - 13;
            return (
              <g
                key={pointId}
                className="vad-point"
                tabIndex={0}
                role="img"
                aria-label={accessibleLabel}
                onMouseEnter={() => setActive(pointId)}
                onMouseLeave={() => setActive(null)}
                onFocus={() => {
                  setActive(pointId);
                  setFocused(pointId);
                }}
                onBlur={() => {
                  setActive(null);
                  setFocused(null);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Escape") setActive(null);
                }}
                style={{ outline: "none" }}
              >
                <title>{accessibleLabel}</title>
                {labelY !== undefined && Math.abs(labelY - y) > 20 && (
                  <line
                    x1={x}
                    x2={x}
                    y1={y + (labelY < y ? -8 : 8)}
                    y2={leaderY}
                    stroke={color}
                    strokeOpacity={0.5}
                  />
                )}
                {outOfRange && (
                  <path
                    d={`M ${x} ${y + direction * 8} v ${direction * 12} m -4 ${-direction * 4} l 4 ${direction * 4} l 4 ${-direction * 4}`}
                    fill="none"
                    stroke={color}
                    strokeWidth={1.5}
                  />
                )}
                {(active === pointId || focused === pointId) && (
                  <circle cx={x} cy={y} r={10} fill="none" stroke={color} strokeWidth={2} />
                )}
                <Marker kind={kind} color={color} x={x} y={y} />
                {labelY !== undefined && (
                  <text
                    x={x}
                    y={labelY}
                    textAnchor="middle"
                    fill={color}
                    fontSize={11}
                    fontWeight={600}
                    stroke="white"
                    strokeWidth={3}
                    paintOrder="stroke"
                  >
                    {score(value)}
                  </text>
                )}
              </g>
            );
          })}
          {activePoint && (
            <g aria-hidden="true" pointerEvents="none">
              <rect
                x={tooltipX}
                y={tooltipY}
                width={tooltipWidth}
                height={29}
                rx={4}
                fill="white"
                stroke="#bac9c0"
              />
              <text x={tooltipX + 10} y={tooltipY + 19} fill="#263b33" fontSize={12}>
                {activeText}
              </text>
            </g>
          )}
        </svg>
      </div>
      <figcaption className="chart-caption">
        Compare vertical position within each dimension. Hover or focus a marker
        for its score.
        {width > availableWidth && " Scroll across to see every dimension."}
        {outside && " Arrows mark values outside 0–1."}
      </figcaption>
    </figure>
  );
}
