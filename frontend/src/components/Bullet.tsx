import type { TargetBlock } from "../api";
import { percent } from "../format";

/**
 * Target bullet: the track is the whole target, the bar is actual sales and
 * the dark tick is where we should be by today. Over-achievement extends past
 * the target end. Scale: 0 … max(target, actual, expected).
 * `expectedLabel` writes the expected share above the tick (the large version).
 */
export function Bullet({ block, label, expectedLabel }: { block: TargetBlock; label: string; expectedLabel?: number }) {
  const top = Math.max(block.target, block.actual, block.expected_to_date) || 1;
  const at = (v: number) => Math.max(0, Math.min(100, (v / top) * 100));
  const pct = (v: number) => `${at(v)}%`;
  const expected = at(block.expected_to_date);
  return (
    <div className={`bullet${expectedLabel === undefined ? "" : " large"}`} role="img" aria-label={label}>
      {expectedLabel !== undefined && (
        <span className={`tick-label${expected > 70 ? " before" : ""}`} style={expected > 70 ? { insetInlineEnd: `${100 - expected}%` } : { insetInlineStart: `${expected}%` }}>
          باید تا امروز: <b>{percent(expectedLabel, 0)}</b>
        </span>
      )}
      <div className="track" style={{ width: pct(block.target) }} />
      <div className="fill" style={{ width: pct(Math.min(block.actual, block.target)) }} />
      {block.actual > block.target && (
        <div className="over" style={{ insetInlineStart: pct(block.target), width: pct(block.actual - block.target) }} />
      )}
      {block.actual > block.target && <div className="target-end" style={{ insetInlineStart: pct(block.target) }} />}
      <div className="expected" style={{ insetInlineStart: `${expected}%` }} />
    </div>
  );
}
