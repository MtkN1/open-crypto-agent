import { strategies, type Strategy } from './sampleData.ts'

// A side panel for the chat: the strategies and their state.
// Everything here is SAMPLE DATA for the demo.
export default function LivePanel() {
  return (
    <aside className="live-panel">
      <div className="live-head">
        <h2>Strategies</h2>
        <span className="sample-tag">Sample</span>
      </div>
      {strategies.map((s) => (
        <StrategyCard key={s.name} strategy={s} />
      ))}
    </aside>
  )
}

function StrategyCard({ strategy }: { strategy: Strategy }) {
  const running = strategy.status !== 'backtest'
  const pnl = strategy.pnl30d
  return (
    <div className={`strategy-card status-${strategy.status}`}>
      <div className="strategy-card-top">
        <span className={`live-dot${running ? ' on' : ''}`} />
        <span className="strategy-name">{strategy.name}</span>
        <span className={`pill pill-${strategy.status}`}>{strategy.status}</span>
      </div>
      <div className="strategy-card-bottom">
        <span>{strategy.market}</span>
        <span className={`tone-${pnl >= 0 ? 'up' : 'down'}`}>
          {pnl >= 0 ? '+' : '-'}${Math.abs(pnl).toFixed(0)}
        </span>
      </div>
    </div>
  )
}
