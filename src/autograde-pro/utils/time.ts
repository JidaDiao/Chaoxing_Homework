export const parseServerTime = (value?: string | null): Date | null => {
  if (!value) return null;
  const hasTimezone = /[zZ]$|[+-]\d{2}:\d{2}$/.test(value);
  return new Date(hasTimezone ? value : `${value}Z`);
};

export const formatLocalTime = (value?: string | null): string => {
  const parsed = parseServerTime(value);
  return parsed ? parsed.toLocaleString() : '---';
};

export const diffSeconds = (start?: string | null, end?: string | null): string | null => {
  const startDate = parseServerTime(start);
  const endDate = parseServerTime(end);
  if (!startDate || !endDate) return null;
  const seconds = (endDate.getTime() - startDate.getTime()) / 1000;
  return `${seconds.toFixed(1)} 秒`;
};
