export interface ViewRange {
  start: number;
  end: number;
}

export function panViewRange(range: ViewRange, delta: number): ViewRange {
  const span = range.end - range.start;
  const start = Math.max(0, Math.min(100 - span, range.start + delta));
  return { start, end: start + span };
}

export function zoomViewRange(
  range: ViewRange,
  factor: number,
  minimumSpan: number,
  anchor = .5,
): ViewRange {
  const span = range.end - range.start;
  const nextSpan = Math.max(Math.min(100, minimumSpan), Math.min(100, span * factor));
  const position = range.start + span * anchor;
  const start = Math.max(0, Math.min(100 - nextSpan, position - nextSpan * anchor));
  return { start, end: start + nextSpan };
}
