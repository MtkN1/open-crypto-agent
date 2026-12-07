// SAMPLE DATA for the demo. None of these numbers are real trades or real results.
// The Overview view shows a "Sample data" label wherever this data is used.

export type StrategyStatus = 'live' | 'paper' | 'backtest'

export type Strategy = {
  name: string
  market: string
  status: StrategyStatus
  agent: string
  pnl30d: number // USD
  sharpe: number
  maxDrawdown: number // percent
  daily: number[] // daily P&L in USD, last 30 days
}

export type IdeaStage = 'seed' | 'testing' | 'live' | 'dropped'

export type Idea = { title: string; stage: IdeaStage; source: string; note: string }

export type Activity = { time: string; agent: string; text: string }

// A small fixed random generator, so the sample looks the same every time.
function random(seed: number) {
  let value = seed
  return () => {
    value = (value * 1103515245 + 12345) % 2147483648
    return value / 2147483648
  }
}

function dailyPnl(seed: number, drift: number, noise: number): number[] {
  const next = random(seed)
  return Array.from({ length: 30 }, () => Math.round(drift + (next() - 0.5) * noise))
}

const baseStrategies: Strategy[] = [
  {
    name: 'funding-arb-btc',
    market: 'BTC perp · Bybit / Hyperliquid',
    status: 'live',
    agent: 'builder',
    pnl30d: 0,
    sharpe: 2.4,
    maxDrawdown: 3.1,
    daily: dailyPnl(7, 14, 40),
  },
  {
    name: 'eth-mean-revert-5m',
    market: 'ETH perp · Binance',
    status: 'live',
    agent: 'builder',
    pnl30d: 0,
    sharpe: 1.3,
    maxDrawdown: 6.8,
    daily: dailyPnl(21, 6, 70),
  },
  {
    name: 'listing-momentum',
    market: 'New listings · spot',
    status: 'paper',
    agent: 'tester',
    pnl30d: 0,
    sharpe: 0.9,
    maxDrawdown: 11.2,
    daily: dailyPnl(42, 3, 90),
  },
  {
    name: 'sol-basis',
    market: 'SOL spot / perp',
    status: 'backtest',
    agent: 'tester',
    pnl30d: 0,
    sharpe: -0.4,
    maxDrawdown: 9.5,
    daily: dailyPnl(99, -4, 50),
  },
]

export const strategies: Strategy[] = baseStrategies.map((strategy) => ({
  ...strategy,
  pnl30d: strategy.daily.reduce((a, b) => a + b, 0),
}))

// The account's equity over 30 days: a start value plus the live strategies' P&L.
export const equity: { day: string; value: number }[] = (() => {
  const live = strategies.filter((s) => s.status === 'live')
  let value = 10000
  const today = new Date()
  return Array.from({ length: 30 }, (_, i) => {
    value += live.reduce((sum, s) => sum + s.daily[i], 0)
    const day = new Date(today)
    day.setDate(today.getDate() - 29 + i)
    return { day: day.toISOString().slice(0, 10), value: Math.round(value) }
  })
})()

export const ideas: Idea[] = [
  { title: 'Funding gap between two venues', stage: 'live', source: 'scout', note: 'Now funding-arb-btc' },
  { title: 'ETH snaps back after 5m spikes', stage: 'live', source: 'you', note: 'Now eth-mean-revert-5m' },
  { title: 'Buy new listings in the first hour', stage: 'testing', source: 'X watcher', note: 'Paper trading' },
  { title: 'SOL basis trade', stage: 'testing', source: 'scout', note: 'Backtest is weak' },
  { title: 'Follow a known trader on X', stage: 'seed', source: 'X watcher', note: 'Needs data' },
  { title: 'Weekend volume drop', stage: 'seed', source: 'scout', note: 'Not checked yet' },
  { title: 'Liquidation cascade fade', stage: 'dropped', source: 'scout', note: 'Fees eat the edge' },
]

export const activity: Activity[] = [
  { time: '18:42', agent: 'scout', text: 'Found a new idea: "Weekend volume drop". Added it to the ledger.' },
  { time: '18:20', agent: 'tester', text: 'Backtest of sol-basis finished. Sharpe -0.4, so it stays in backtest.' },
  { time: '17:55', agent: 'builder', text: 'Deployed eth-mean-revert-5m v3 with a smaller position size.' },
  { time: '17:10', agent: 'watcher', text: 'BTC funding on Bybit went above 0.05%. Woke up funding-arb-btc.' },
  { time: '16:30', agent: 'coordinator', text: 'Asked you to approve the move of listing-momentum to live. Waiting.' },
]
