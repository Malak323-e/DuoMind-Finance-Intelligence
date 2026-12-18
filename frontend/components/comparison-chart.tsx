
"use client";
import { formatBillions } from "../lib/financial-display";

import ReactECharts from "./responsive-chart";
import { bankColor } from "../lib/bank-color";
import type { EChartsOption } from "echarts";
import { statusLabel } from "../lib/data-integrity";

type Props = {
  label: string;
  bankA: string;
  bankB: string;
  valueA: number | null;
  valueB: number | null;
  english?: boolean;
};

export default function ComparisonChart({
  label,
  bankA,
  bankB,
  valueA,
  valueB,
  english = false,
}: Props) {
  const option: EChartsOption = {
    backgroundColor: "transparent",
    animation: true,
    animationDuration: 800,

    title: {text: label, left: 8, textStyle: {fontSize: 14, color: "#e2e8f0"}},
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      backgroundColor: "#111c30",
      borderColor: "#334155",
      textStyle: { color: "#f1f5f9" },
      valueFormatter: (value) => value == null || value === "-" ? statusLabel("unidentified", english) :
        formatBillions(Number(value), english),
    },

    toolbox: {
      right: 15,
      feature: {
        saveAsImage: {
          type: "png",
          name: `DuoMind-${bankA}-${bankB}-${label}`,
          title: english ? "Export PNG" : "Exporter en PNG",
          backgroundColor: "#101a2c",
        },
      },
      iconStyle: {
        borderColor: "#94a3b8",
      },
    },

    grid: {
      left: 14,
      right: 18,
      top: 78,
      bottom: 45,
      containLabel: true,
    },

    xAxis: {
      type: "category",
      data: [bankA, bankB],
      axisTick: { show: false },
      axisLine: {
        lineStyle: { color: "#334155" },
      },
      axisLabel: {
        color: "#cbd5e1",
        fontSize: 13,
      },
    },

    yAxis: {
      type: "value",
      name: english ? "USD billions" : "Md USD",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: {
        lineStyle: {
          color: "#243047",
          type: "dashed",
        },
      },
    },

    series: [
      {
        name: label,
        type: "bar",
        barMaxWidth: 90,
        data: [
          {
            value: valueA,
            itemStyle: {
              color: bankColor(bankA),
              borderRadius: [7, 7, 0, 0],
            },
          },
          {
            value: valueB,
            itemStyle: {
              color: bankColor(bankB),
              borderRadius: [7, 7, 0, 0],
            },
          },
        ],
        emphasis: { focus: "self" },
      },
    ],
  };

  return (
    <ReactECharts
      option={option}
      notMerge={true}
      lazyUpdate={true}
      style={{ height: 360, width: "100%" }}
    />
  );
}
