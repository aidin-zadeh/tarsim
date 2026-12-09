import { useId } from "react";
import type { RenderVariant } from "./types";

interface FigureCanvasProps {
  variant: RenderVariant;
  title: string;
  description: string;
  selectedElementId?: string;
  onSelect: (elementId: string) => void;
}

export function FigureCanvas({
  variant,
  title,
  description,
  selectedElementId,
  onSelect
}: FigureCanvasProps) {
  const { scene } = variant;
  const id = useId();
  return (
    <svg
      className="figure-canvas"
      viewBox={`0 0 ${scene.width} ${scene.height}`}
      role="img"
      aria-labelledby={`${id}-title ${id}-description`}
    >
      <title id={`${id}-title`}>{title}</title>
      <desc id={`${id}-description`}>{description}</desc>
      <defs>
        <marker id={`${id}-arrow`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#49636a" />
        </marker>
      </defs>
      <rect width="100%" height="100%" fill={scene.background ?? "#fff"} />
      {scene.heading?.map((run) => <text key={run.y} x={run.x} y={run.y}
        fontFamily={run.font_family} fontSize={run.font_size} fontWeight={700} fill="#172e2b">{run.text}</text>)}
      {scene.connections.map((connection) => (
        <polyline
          key={connection.id}
          points={connection.points.map((point) => `${point.x},${point.y}`).join(" ")}
          fill="none"
          stroke="#49636a"
          strokeWidth="2"
          markerEnd={`url(#${id}-arrow)`}
          className="canvas-connection"
          role="button"
          tabIndex={0}
          aria-label={connection.relationship_id.replaceAll("-", " ")}
          onClick={() => onSelect(connection.relationship_id)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              onSelect(connection.relationship_id);
            }
          }}
        />
      ))}
      {scene.objects.map((object) => {
        const selected = object.element_id === selectedElementId;
        return (
          <g
            key={object.id}
            role="button"
            tabIndex={0}
            aria-label={`Select ${object.element_id}`}
            className={selected ? "canvas-object selected" : "canvas-object"}
            onClick={() => onSelect(object.element_id)}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") onSelect(object.element_id);
            }}
          >
            <rect
              x={object.bounds.x}
              y={object.bounds.y}
              width={object.bounds.width}
              height={object.bounds.height}
              rx="12"
              fill={object.style.fill ?? "#f7f8fb"}
              stroke={selected ? "#d05a3a" : object.style.stroke ?? "#52616b"}
              strokeWidth={selected ? 4 : object.style.stroke_width ?? 1.5}
              strokeDasharray={object.style.dashed_outline ? "6 4" : undefined}
            />
            {object.text_runs.map((run, index) => (
              <text
                key={`${run.text}-${run.y}`}
                x={run.x}
                y={run.y}
                fontFamily={run.font_family}
                fontSize={run.font_size}
                fontWeight={(run.bold ?? index === 0) ? 700 : 400}
                fill={object.style.text_color ?? "#14212b"}
              >
                {run.text}
              </text>
            ))}
          </g>
        );
      })}
    </svg>
  );
}
