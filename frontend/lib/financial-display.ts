/** Presentation of a value already expressed in billions, consistent with the financial narrative. */
export function formatBillions(value: number, english = false): string {
  const unit = english ? "bn USD" : "Md USD";
  const locale = english ? "en-US" : "fr-FR";
  const magnitude = Math.abs(value);
  const threshold = (0.001).toLocaleString(locale);
  if (magnitude > 0 && magnitude < 0.0005) {
    if (value > 0) return `<${threshold} ${unit}`;
    return english ? `between −${threshold} and 0 ${unit}` : `entre −${threshold} et 0 ${unit}`;
  }
  const number = value.toLocaleString(locale, { maximumFractionDigits: magnitude >= 1 ? 2 : 3 });
  return `${number} ${unit}`;
}

