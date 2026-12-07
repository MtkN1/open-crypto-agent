import { useState, type MouseEvent } from 'react'
import type { ChatState } from './chat.ts'
import {
  activity,
  equity,
  ideas,
  strategies,
  type IdeaStage,
  type Strategy,
} from './sampleData.ts'

const usd = (value: number) =>
  `${value < 0 ? '-' : value > 0 ? '+' : ''}$${Math.abs(value).toLocaleString('en-US', { maximumFractionDigits: 0 })}`

// A dashboard for the demo. Everything here is SAMPLE DATA, except the agent count.
export default function Overview({ state }: { state: ChatState }) {
  const live = strategies.filter((s) => s.status === 'live')
  const pnl = live.reduce((sum, s) => sum + s.pnl30d, 0)
  const running = Object.values(state.runs).filter((run) => run.status === 'running').length

  return (
    <main className="overview">
      <div className="sample-banner">
        <strong>Sample data</strong> This page is a mockup for the demo. The numbers are not real
        trades or results.
      </div>

      <section className="tiles">
        <Tile label="P&L, last 30 days" value={usd(pnl)} tone={pnl >= 0 ? 'up' : 'down'} sample />
        <Tile label="Live strategies" value={String(live.length)} sample />
        <Tile label="Ideas in the ledger" value={String(ideas.length)} sample />
        <Tile label="Agents working now" value={String(running)} />
      </section>

      <section className="card">
        <h2>
          Account equity <SampleTag />
        </h2>
        <p className="card-sub">USD, last 30 days, live strategies only</p>
        <EquityChart />
      </section>

      <section className="card">
        <h2>
          Strategies <SampleTag />
        </h2>
        <StrategyTable />
      </section>

      <div className="overview-row">
        <section className="card">
          <h2>
            Idea ledger <SampleTag />
          </h2>
          <IdeaBoard />
        </section>
        <section className="card">
          <h2>
            Agent activity <SampleTag />
          </h2>
          <ul className="activity">
            {activity.map((item, index) => (
              <li key={index}>
                <time>{item.time}</time>
                <span className="activity-agent">{item.agent}</span>
                <span>{item.text}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </main>
  )
}

function SampleTag() {
  return <span className="sample-tag">Sample</span>
}

type TileProps = { label: string; value: string; tone?: 'up' | 'down'; sample?: boolean }

function Tile({ label, value, tone, sample }: TileProps) {
  return (
    <div className="tile">
      <div className="tile-label">
        {label} {sample && <SampleTag />}
      </div>
      <div className={`tile-value${tone ? ` tone-${tone}` : ''}`}>{value}</div>
    </div>
  )
}

// One line with a crosshair and a tooltip on hover.
function EquityChart() {
  const [hover, setHover] = useState<number | null>(null)
  const width = 760
  const height = 200
  const pad = { top: 12, right: 16, bottom: 26, left: 52 }
  const values = equity.map((point) => point.value)
  const min = Math.floor(Math.min(...values) / 100) * 100
  const max = Math.ceil(Math.max(...values) / 100) * 100
  const x = (i: number) => pad.left + (i / (equity.length - 1)) * (width - pad.left - pad.right)
  const y = (v: number) => pad.top + (1 - (v - min) / (max - min)) * (height - pad.top - pad.bottom)
  const path = equity.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i)},${y(p.value)}`).join(' ')
  const area = `${path} L${x(equity.length - 1)},${y(min)} L${x(0)},${y(min)} Z`
  const ticks = [min, (min + max) / 2, max]
  const last = equity.length - 1

  function onMove(event: MouseEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const px = ((event.clientX - box.left) / box.width) * width
    const i = Math.round(((px - pad.left) / (width - pad.left - pad.right)) * last)
    setHover(Math.max(0, Math.min(last, i)))
  }

  const shown = hover ?? last
  return (
    <div className="chart">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Account equity over 30 days (sample data)"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="grid" x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} />
            <text className="axis" x={pad.left - 8} y={y(tick) + 4} textAnchor="end">
              ${tick.toLocaleString('en-US')}
            </text>
          </g>
        ))}
        {[0, 10, 20, last].map((i) => (
          <text key={i} className="axis" x={x(i)} y={height - 6} textAnchor="middle">
            {equity[i].day.slice(5)}
          </text>
        ))}
        <path className="area" d={area} />
        <path className="line" d={path} />
        {hover !== null && (
          <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={pad.top} y2={height - pad.bottom} />
        )}
        <circle className="dot" cx={x(shown)} cy={y(equity[shown].value)} r={4.5} />
      </svg>
      <div className="chart-readout">
        {equity[shown].day} · <strong>${equity[shown].value.toLocaleString('en-US')}</strong>
      </div>
    </div>
  )
}

function Sparkline({ daily }: { daily: number[] }) {
  const points = daily.map((_, i) => daily.slice(0, i + 1).reduce((a, b) => a + b, 0))
  const min = Math.min(0, ...points)
  const max = Math.max(0, ...points)
  const w = 96
  const h = 28
  const x = (i: number) => (i / (points.length - 1)) * w
  const y = (v: number) => 2 + (1 - (v - min) / (max - min || 1)) * (h - 4)
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden="true">
      <line className="grid" x1={0} x2={w} y1={y(0)} y2={y(0)} />
      <path className="line" d={points.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join(' ')} />
    </svg>
  )
}

const statusLabel: Record<Strategy['status'], string> = {
  live: 'Live',
  paper: 'Paper',
  backtest: 'Backtest',
}

function StrategyTable() {
  return (
    <table className="strategies">
      <thead>
        <tr>
          <th>Strategy</th>
          <th>Status</th>
          <th>Agent</th>
          <th className="num">P&L 30d</th>
          <th className="num">Sharpe</th>
          <th className="num">Max DD</th>
          <th>Trend</th>
        </tr>
      </thead>
      <tbody>
        {strategies.map((s) => (
          <tr key={s.name}>
            <td>
              <div className="strategy-name">{s.name}</div>
              <div className="strategy-market">{s.market}</div>
            </td>
            <td>
              <span className={`pill pill-${s.status}`}>{statusLabel[s.status]}</span>
            </td>
            <td>{s.agent}</td>
            <td className={`num tone-${s.pnl30d >= 0 ? 'up' : 'down'}`}>{usd(s.pnl30d)}</td>
            <td className="num">{s.sharpe.toFixed(1)}</td>
            <td className="num">{s.maxDrawdown.toFixed(1)}%</td>
            <td>
              <Sparkline daily={s.daily} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

const stages: { stage: IdeaStage; label: string }[] = [
  { stage: 'seed', label: 'Seed' },
  { stage: 'testing', label: 'Testing' },
  { stage: 'live', label: 'Live' },
  { stage: 'dropped', label: 'Dropped' },
]

function IdeaBoard() {
  return (
    <div className="idea-board">
      {stages.map(({ stage, label }) => {
        const list = ideas.filter((idea) => idea.stage === stage)
        return (
          <div key={stage} className="idea-column">
            <div className="idea-head">
              {label} <span>{list.length}</span>
            </div>
            {list.map((idea) => (
              <div key={idea.title} className={`idea idea-${stage}`}>
                <div className="idea-title">{idea.title}</div>
                <div className="idea-note">
                  {idea.note} · from {idea.source}
                </div>
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}
