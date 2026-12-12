// Positions on the timeline, worked out from seconds alone (ADR 0115,
// decision 8). Nothing here is read from a picture.
export const SVG_WIDTH = 2000;
export const LEFT = 140;
export const SPAN = 1780;
export const TICK_SECONDS = 10;

export const xOf = (seconds: number, axisEnd: number): number => LEFT + (seconds / axisEnd) * SPAN;

export const ticksOf = (axisEnd: number): number[] =>
  Array.from({ length: Math.floor(axisEnd / TICK_SECONDS) + 1 }, (_, i) => i * TICK_SECONDS);
