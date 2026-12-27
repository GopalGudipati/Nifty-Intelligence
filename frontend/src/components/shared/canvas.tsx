import { useEffect, useRef, type DependencyList } from "react";
import { attachTouchGestures } from "@/lib/charts/engine";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

export type ChartCanvas = HTMLCanvasElement & {
  _w?: number; _h?: number; _view?: unknown; _drawings?: unknown;
  _chartScale?: { invertX: (px: number) => number; invertY: (py: number) => number };
};

interface Props extends Omit<React.ComponentProps<"canvas">, "ref"> {
  label: string;
  /** Height in CSS pixels; the width always follows the container. */
  height?: number;
  square?: boolean;
  gestures?: boolean;
  draw: (canvas: ChartCanvas) => void;
  deps: DependencyList;
  canvasRef?: React.RefObject<ChartCanvas | null>;
}

/** Sizes a canvas to its container at device resolution and redraws on data, size or theme changes. */
export function Canvas({ label, height = 260, square, gestures, draw, deps, canvasRef, className, ...props }: Props) {
  const own = useRef<ChartCanvas>(null);
  const ref = canvasRef ?? own;
  const theme = useTheme();
  const paint = useRef(draw);
  paint.current = draw;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const render = () => {
      const width = Math.round(canvas.parentElement!.clientWidth);
      if (!width) return;
      const h = square ? width : height;
      const dpr = window.devicePixelRatio || 1;
      canvas._w = width;
      canvas._h = h;
      canvas.width = width * dpr;
      canvas.height = h * dpr;
      canvas.style.height = `${h}px`;
      canvas.getContext("2d")!.setTransform(dpr, 0, 0, dpr, 0, 0);
      paint.current(canvas);
    };
    render();
    if (gestures) attachTouchGestures(canvas);
    let last = canvas._w;
    const observer = new ResizeObserver(() => {
      if (Math.round(canvas.parentElement!.clientWidth) !== last) { render(); last = canvas._w; }
    });
    observer.observe(canvas.parentElement!);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, theme, height, square]);

  return (
    <div className="w-full min-w-0">
      <canvas ref={ref} role="img" aria-label={label} className={cn("block w-full", className)} {...props} />
    </div>
  );
}
