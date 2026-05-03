export const money = (v: number): string =>
  Math.abs(v) >= 1
    ? "$" + v.toLocaleString("en-US", {
        minimumFractionDigits: 2, maximumFractionDigits: 2,
      })
    : "$" + v.toFixed(4);

export const num = (v: number): string =>
  v.toLocaleString("en-US");

export const pctReduction = (b: number, w: number): string =>
  b > 0 ? `${(100 * (1 - w / b)).toFixed(1)}%` : "—";

export const isReduction = (b: number, w: number): boolean => b > 0 && w < b;
