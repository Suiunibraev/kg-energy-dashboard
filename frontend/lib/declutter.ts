export interface LabelBox { left: number; right: number; top: number; bottom: number; weight: number }

/** Which boxes to hide so that no two of the rest overlap. Heavier boxes are placed first; ties keep their order. */
export function hiddenLabels(boxes: LabelBox[], slack = 1): boolean[] {
  const kept: LabelBox[] = [];
  const hidden = boxes.map(() => false);
  for (const i of boxes.map((_, k) => k).sort((a, b) => boxes[b].weight - boxes[a].weight || a - b)) {
    const b = boxes[i];
    hidden[i] = kept.some((k) => b.left < k.right - slack && k.left < b.right - slack && b.top < k.bottom - slack && k.top < b.bottom - slack);
    if (!hidden[i]) kept.push(b);
  }
  return hidden;
}
