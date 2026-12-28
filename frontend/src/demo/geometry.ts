// Positions on the timeline, worked out from seconds alone (ADR 0115,
// decision 8). Nothing here is read from a picture.
// The drawing is never shown narrower than SVG_WIDTH pixels, so its text
// is never drawn smaller than its own size (ADR 0115, 2026-12-28).
export const SVG_WIDTH = 1000;
export const LEFT = 100;
export const SPAN = 860;
export const TICK_SECONDS = 10;

export const xOf = (seconds: number, axisEnd: number): number => LEFT + (seconds / axisEnd) * SPAN;

export const ticksOf = (axisEnd: number): number[] =>
  Array.from({ length: Math.floor(axisEnd / TICK_SECONDS) + 1 }, (_, i) => i * TICK_SECONDS);
