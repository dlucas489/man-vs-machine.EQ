import { useId, useLayoutEffect, useRef, useState } from "react";
import { dimensions, type VAD } from "./types";

export type ChartSeries = {
  key: "reference" | "model" | "participant";
  label: string;
  values: VAD | null;
};

const colors = {
  reference: "#34443e",
  model: "#2867a4",
  participant: "#9b5420",
};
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
  x,
  y,
}: {
  kind: ChartSeries["key"];
  x: number;
  y: number;
}) {
  const common = { fill: colors[kind], stroke: "white", strokeWidth: 2 };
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
  const chart = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(640);
  useLayoutEffect(() => {
    const element = chart.current;
    if (!element) return;
    const resize = () => {
      const available = element.getBoundingClientRect().width;
      if (available > 0) setWidth(Math.min(640, Math.round(available)));
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const compact = width < 480;
  const height = compact ? 288 : 355;
  const top = 42;
  const bottom = height - 55;
  const centers =
    width === 640
      ? [135, 335, 535]
      : dimensions.map((_, index) => 46 + ((width - 69) * (index + 0.5)) / 3);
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
      <ul className="chart-legend" aria-label="Chart series">
        {series.map(({ key, label }) => (
          <li key={key} className={`legend-item series-${key}`}>
            <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
              <Marker kind={key} x={10} y={10} />
            </svg>
            <span>{label}</span>
          </li>
        ))}
      </ul>
      <svg
        ref={chart}
        className="vad-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-labelledby={`${id}-title ${id}-description`}
      >
        <title id={`${id}-title`}>
          Valence, arousal, and dominance compared with ground truth
        </title>
        <desc id={`${id}-description`}>
          {description} The vertical scale is zero to one. Markers are spaced
          horizontally to keep equal values visible.
        </desc>
        <text x={46} y={19} fill="#52615c" fontSize={12}>
          Normalized score
        </text>
        {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
          const y = bottom - tick * (bottom - top);
          return (
            <g key={tick}>
              <line
                x1={46}
                x2={width - 23}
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
                {tick.toFixed(tick === 0 || tick === 1 ? 0 : 2)}
              </text>
            </g>
          );
        })}
        {dimensions.map((dimension, index) => (
          <text
            key={dimension}
            x={centers[index]}
            y={bottom + 37}
            textAnchor="middle"
            fill="#34443e"
            fontSize={compact ? 12 : 15}
          >
            {titles[dimension]}
          </text>
        ))}
        {series.map(
          ({ key, label, values }, seriesIndex) =>
            values &&
            dimensions.map((dimension, index) => {
              const value = values[dimension];
              if (!Number.isFinite(value)) return null;
              const x =
                centers[index] + (seriesIndex - 1) * (compact ? 14 : 18);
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
                      stroke={colors[key]}
                      strokeWidth={1.5}
                    />
                  )}
                  <Marker kind={key} x={x} y={y} />
                </g>
              );
            }),
        )}
      </svg>
      <figcaption className="chart-caption">
        Compare vertical position; markers are spaced apart to keep matching
        scores visible.
        {outside &&
          " Arrows mark values outside 0–1; their exact values are listed below."}
      </figcaption>
    </figure>
  );
}
