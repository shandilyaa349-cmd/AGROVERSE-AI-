export function validTradeDecimal(value: string, places: number, maxWholeDigits: number, allowZero = false) {
  const normalized = value.trim();
  const pattern = new RegExp(`^\\d{1,${maxWholeDigits}}(?:\\.\\d{1,${places}})?$`);
  return pattern.test(normalized) && (allowZero ? Number(normalized) >= 0 : Number(normalized) > 0);
}

export function localToday() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
