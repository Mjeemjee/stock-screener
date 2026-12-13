import type { labCountdown } from '@/lib/ops'
import { formatNumber } from '@/lib/screener'

export default function LabCountdown({ countdown, name, showProgress = true }: {
  countdown: ReturnType<typeof labCountdown>
  name: string
  showProgress?: boolean
}) {
  const { nextCheckpoint, remaining, progressPct, floorBreached, floorPct, worstPct } = countdown
  const clampedPct = progressPct === null ? null : Math.max(0, Math.min(100, progressPct))
  return <div className="space-y-1.5 text-xs tnum">
    {floorBreached && <p className="inline-block rounded border border-rose-200 bg-rose-50 px-2 py-1 font-semibold text-rose-800">
      跌破风控底线 {formatNumber(floorPct)}% · 最差 {formatNumber(worstPct)}%
    </p>}
    {showProgress && <>
      <p className={remaining === 0 ? 'font-medium text-amber-800' : 'text-muted-foreground'}>
        {nextCheckpoint === null ? '已走完固定检查点'
          : remaining === null ? `下个检查点 ${nextCheckpoint} 期 · 到期数待同步`
          : remaining === 0 ? `已到 ${nextCheckpoint} 期检查点 · 待审`
          : `距下个检查点（${nextCheckpoint} 期）剩 ${remaining} 期`}
      </p>
      {clampedPct !== null && <div
        role="progressbar"
        aria-label={`${name} 检查点进度`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clampedPct)}
        className={`relative h-1.5 w-full overflow-hidden rounded-full ${floorBreached ? 'bg-rose-100' : 'bg-primary/20'}`}
      >
        <div
          className={`h-full w-full flex-1 transition-all motion-reduce:transition-none ${floorBreached ? 'bg-rose-700' : 'bg-primary'}`}
          style={{ transform: `translateX(-${100 - clampedPct}%)` }}
        />
      </div>}
    </>}
  </div>
}
