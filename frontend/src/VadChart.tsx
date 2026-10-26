import { useId, useLayoutEffect, useRef, useState } from "react";
import { dimensions, type VAD } from "./types";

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

export function VadChart({ series }: { series: ChartSeries[] }) {
  const id = useId();
  const chart = useRef<HTMLDivElement>(null);
  const [availableWidth, setAvailableWidth] = useState(640);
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
  // Give every source a lane so equal scores and their labels never overlap.
  const lane = 48;
  const width = Math.max(
    availableWidth,
    500,
    64 + 3 * (series.length * lane + 20),
  );
  const height = 380;
  const top = 40;
  const bottom = 320;
  const groupWidth = (width - 64) / 3;
  const centers = dimensions.map((_, index) => 46 + groupWidth * (index + 0.5));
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
        aria-label="Score graph; scroll horizontally to see all scores"
      >
        <svg
          className="vad-chart"
          style={{ width }}
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-labelledby={`${id}-title ${id}-description`}
        >
          <title id={`${id}-title`}>
            Valence, arousal, and dominance scores
          </title>
          <desc id={`${id}-description`}>
            {description} The vertical scale is zero to one in increments of
            0.1. Markers are spaced horizontally to keep equal values visible.
          </desc>
          <text x={46} y={19} fill="#52615c" fontSize={12}>
            Normalized score
          </text>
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
          {series.map(
            ({ key, kind, color, label, values }, seriesIndex) =>
              values &&
              dimensions.map((dimension, index) => {
                const value = values[dimension];
                if (!Number.isFinite(value)) return null;
                const x =
                  centers[index] +
                  (seriesIndex - (series.length - 1) / 2) * lane;
                const y =
                  bottom - Math.max(0, Math.min(1, value)) * (bottom - top);
                const outOfRange = value < 0 || value > 1;
                const direction = value > 1 ? -1 : 1;
                return (
                  <g key={`${key}-${dimension}`}>
                    <title>
                      {label} · {titles[dimension]}: {score(value)}
                      {outOfRange ? " (outside 0–1)" : ""}
                    </title>
                    {outOfRange && (
                      <path
                        d={`M ${x} ${y + direction * 8} v ${direction * 12} m -4 ${-direction * 4} l 4 ${direction * 4} l 4 ${-direction * 4}`}
                        fill="none"
                        stroke={color}
                        strokeWidth={1.5}
                      />
                    )}
                    <Marker kind={kind} color={color} x={x} y={y} />
                    <text
                      x={x}
                      y={y - (value > 1 ? 25 : 13)}
                      textAnchor="middle"
                      fill={color}
                      fontSize={12}
                      fontWeight={600}
                      stroke="white"
                      strokeWidth={3}
                      paintOrder="stroke"
                    >
                      {score(value)}
                    </text>
                  </g>
                );
              }),
          )}
        </svg>
      </div>
      <figcaption className="chart-caption">
        Compare vertical position; markers are spaced apart to keep matching
        scores visible.
        {width > availableWidth && " Scroll across to see every dimension."}
        {outside && " Arrows mark values outside 0–1."}
      </figcaption>
    </figure>
  );
}
