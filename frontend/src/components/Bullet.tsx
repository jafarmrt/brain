import type { TargetBlock } from "../api";

/**
 * Target bullet: the track is the whole target, the bar is actual sales and
 * the dark tick is where we should be by today. Over-achievement extends past
 * the target end. Scale: 0 … max(target, actual, expected) × 1.05.
 */
export function Bullet({ block, label }: { block: TargetBlock; label: string }) {
  const top = Math.max(block.target, block.actual, block.expected_to_date) * 1.05 || 1;
  const pct = (v: number) => `${Math.max(0, Math.min(100, (v / top) * 100))}%`;
  const within = Math.min(block.actual, block.target);
  return (
    <div className="bullet" role="img" aria-label={label}>
      <div className="track" style={{ width: pct(block.target) }} />
      <div className="fill" style={{ width: pct(within) }} />
      {block.actual > block.target && (
        <div className="over" style={{ insetInlineStart: pct(block.target), width: pct(block.actual - block.target) }} />
      )}
      <div className="target-end" style={{ insetInlineStart: pct(block.target) }} />
      <div className="expected" style={{ insetInlineStart: pct(block.expected_to_date) }} title="انتظار تا امروز" />
    </div>
  );
}
