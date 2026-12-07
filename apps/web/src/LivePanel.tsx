import { useEffect, useState } from 'react'
import { strategies, type Strategy } from './sampleData.ts'

// A side panel for the chat: the strategies and a live feed of fills.
// Everything here is SAMPLE DATA, made up in the browser for the demo.

type Fill = {
  id: number
  time: string
  strategy: string
  side: 'BUY' | 'SELL'
  symbol: string
  size: string
  price: string
  pnl: number
}

const symbols: Record<string, { symbol: string; price: number; size: number }> = {
  'funding-arb-btc': { symbol: 'BTC-PERP', price: 97_420, size: 0.02 },
  'eth-mean-revert-5m': { symbol: 'ETH-PERP', price: 3_612, size: 0.4 },
  'listing-momentum': { symbol: 'NEW/USDT', price: 1.84, size: 300 },
}

let nextId = 1

function makeFill(): Fill {
  const names = Object.keys(symbols)
  const name = names[Math.floor(Math.random() * names.length)]
  const info = symbols[name]
  const price = info.price * (1 + (Math.random() - 0.5) * 0.004)
  return {
    id: nextId++,
    time: new Date().toLocaleTimeString('en-GB'),
    strategy: name,
    side: Math.random() > 0.5 ? 'BUY' : 'SELL',
    symbol: info.symbol,
    size: (info.size * (0.5 + Math.random())).toFixed(info.size < 1 ? 3 : 0),
    price: price.toLocaleString('en-US', { maximumFractionDigits: price < 10 ? 4 : 1 }),
    pnl: Math.round((Math.random() - 0.35) * 30 * 100) / 100,
  }
}

export default function LivePanel() {
  const [fills, setFills] = useState<Fill[]>(() => Array.from({ length: 6 }, makeFill))
  const [pnl, setPnl] = useState<Record<string, number>>(() =>
    Object.fromEntries(strategies.map((s) => [s.name, s.pnl30d])),
  )

  // A new fill every 2 to 4 seconds.
  useEffect(() => {
    let timer = 0
    const tick = () => {
      const fill = makeFill()
      setFills((list) => [fill, ...list].slice(0, 30))
      setPnl((old) => ({ ...old, [fill.strategy]: Math.round((old[fill.strategy] + fill.pnl) * 100) / 100 }))
      timer = window.setTimeout(tick, 2000 + Math.random() * 2000)
    }
    timer = window.setTimeout(tick, 2000)
    return () => window.clearTimeout(timer)
  }, [])

  return (
    <aside className="live-panel">
      <div className="live-head">
        <h2>Strategies</h2>
        <span className="sample-tag">Sample</span>
      </div>
      {strategies.map((s) => (
        <StrategyCard key={s.name} strategy={s} pnl={pnl[s.name]} />
      ))}
      <div className="live-head">
        <h2>Live fills</h2>
        <span className="sample-tag">Sample</span>
      </div>
      <ul className="fills">
        {fills.map((fill) => (
          <li key={fill.id} className="fill">
            <span className="fill-time">{fill.time}</span>
            <span className={`fill-side side-${fill.side.toLowerCase()}`}>{fill.side}</span>
            <span className="fill-main">
              {fill.size} {fill.symbol} @ {fill.price}
              <small>{fill.strategy}</small>
            </span>
            <span className={`fill-pnl tone-${fill.pnl >= 0 ? 'up' : 'down'}`}>
              {fill.pnl >= 0 ? '+' : ''}
              {fill.pnl.toFixed(2)}
            </span>
          </li>
        ))}
      </ul>
    </aside>
  )
}

function StrategyCard({ strategy, pnl }: { strategy: Strategy; pnl: number }) {
  const running = strategy.status !== 'backtest'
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
          {pnl >= 0 ? '+' : '-'}${Math.abs(pnl).toFixed(2)}
        </span>
      </div>
    </div>
  )
}
