export function readNonNegativeThreshold(rawValue: string, label: string, max?: number): number | null {
  const trimmed = rawValue.trim();
  if (!trimmed) return null;
  const value = Number(trimmed);
  if (Number.isNaN(value)) {
    throw new Error(`${label}必须是数字`);
  }
  if (value < 0) {
    throw new Error(`${label}不能小于 0`);
  }
  if (max !== undefined && value > max) {
    throw new Error(`${label}不能大于 ${max}`);
  }
  return value;
}

export function guardNonNegativeNumberKey(event: KeyboardEvent<HTMLInputElement>) {
  if (["-", "+", "e", "E"].includes(event.key)) {
    event.preventDefault();
  }
}

export function sanitizeNonNegativeNumber(value: string, max?: number): string {
  const trimmed = value.trim();
  if (!trimmed || trimmed === "-") return trimmed === "-" ? "" : value;
  const withoutLeadingMinus = trimmed.startsWith("-") ? trimmed.replace(/^-+/, "") : value;
  const numberValue = Number(withoutLeadingMinus);
  if (!Number.isNaN(numberValue) && numberValue < 0) return "0";
  if (max !== undefined && !Number.isNaN(numberValue) && numberValue > max) return String(max);
  return withoutLeadingMinus;
}
import type { KeyboardEvent } from "react";
