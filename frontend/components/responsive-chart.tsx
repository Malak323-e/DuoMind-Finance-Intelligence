"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { EChartsOption } from "echarts";

const ECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

/** Do not instantiate ECharts until a visible parent has non-zero dimensions. */
export default function ResponsiveChart({ option, style, notMerge, lazyUpdate }: {
  option: EChartsOption; style?: CSSProperties; notMerge?: boolean; lazyUpdate?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(entries => {
      const size = entries[0]?.contentRect;
      setVisible(Boolean(size && size.width > 0 && size.height > 0));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return <div ref={host} style={{ width: "100%", ...style }} className="min-w-0">
    {visible && <ECharts option={option} notMerge={notMerge} lazyUpdate={lazyUpdate} autoResize style={{ width: "100%", height: "100%" }} />}
  </div>;
}
