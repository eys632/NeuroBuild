import type { BimObject } from './Viewer';
import type { Candidate } from './api';

// Only verified guest scenes. Their X/Y are world box centres, Z is the lower face.
// An overlap of these boxes alone does not prove a clash of the underlying solids.
export function potentialOverlaps(objects: BimObject[], measurements: Candidate['changes']) {
  const changed = new Set([
    ...(measurements.new_objects ?? []).map(item => item.guid),
    ...(measurements.changes ?? []).map(item => item.guid),
  ]);
  const tolerance = 0.0001;
  let count = 0;
  let firstPair = '';
  for (let i = 0; i < objects.length; i++) {
    const a = objects[i];
    for (let j = i + 1; j < objects.length; j++) {
      const b = objects[j];
      if (!changed.has(a.id) && !changed.has(b.id)) continue;
      const x = Math.min(a.x + a.width / 2, b.x + b.width / 2) - Math.max(a.x - a.width / 2, b.x - b.width / 2);
      const y = Math.min(a.y + a.depth / 2, b.y + b.depth / 2) - Math.max(a.y - a.depth / 2, b.y - b.depth / 2);
      const z = Math.min(a.z + a.height, b.z + b.height) - Math.max(a.z, b.z);
      if (Math.min(x, y, z) <= tolerance) continue;
      if (!count) firstPair = `${a.name.slice(0, 40)} / ${b.name.slice(0, 40)}`;
      count++;
    }
  }
  return count ? { count, firstPair } : null;
}
