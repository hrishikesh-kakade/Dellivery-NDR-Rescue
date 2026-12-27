import { Alert, Badge, Card, Center, Group, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import { IconAlertTriangle, IconInbox } from '@tabler/icons-react'
import { createContext, useContext } from 'react'

// Whether the AI can act right now, shared so every page labels the handler the same way.
export const AiStatus = createContext({ status: 'active', paused: [] })

export const STATES = ['NEW', 'AWAITING_CUSTOMER', 'AWAITING_CONFIRMATION', 'ACTION_PENDING', 'NEEDS_OPS', 'RESOLVED', 'CLOSED']
export const REASONS = ['CUSTOMER_NOT_REACHABLE', 'ADDRESS_ISSUE', 'FUTURE_DELIVERY_REQUESTED', 'CUSTOMER_REFUSED', 'COD_NOT_READY']
export const LANGUAGES = [
  { value: 'en', label: 'English' }, { value: 'hinglish', label: 'Hinglish' }, { value: 'hi', label: 'Hindi' },
  { value: 'ta', label: 'Tamil' }, { value: 'ta-latn', label: 'Tamil (Latin)' },
]
const COLORS = {
  NEW: 'gray', AWAITING_CUSTOMER: 'blue', AWAITING_CONFIRMATION: 'indigo', ACTION_PENDING: 'orange',
  NEEDS_OPS: 'red', NEEDS_REVIEW: 'pink', RESOLVED: 'teal', CLOSED: 'dark', VERIFIED: 'teal', UNKNOWN: 'red', FAILED: 'red',
  PENDING: 'orange', IN_FLIGHT: 'orange', ACKNOWLEDGED: 'yellow',
}
export const CLOSE_REASONS = {
  opted_out: 'This phone number opted out (STOP). All its shipments stay silent.',
  abuse: 'Closed politely after abusive messages.', superseded: 'A newer delivery attempt replaced this one.',
  shipment_closed: 'The shipment is no longer waiting for action.', ops_closed: 'Closed by operations.',
}

export const words = (value) => (value || '').replaceAll('_', ' ').toLowerCase().replace(/^./, (c) => c.toUpperCase())
export const when = (value) => new Date(value).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: 'numeric', minute: '2-digit' })
export const duration = (minutes) => {
  if (minutes === null || minutes === undefined) return '–'
  if (minutes < 60) return `${minutes}m`
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
  return `${Math.floor(minutes / 1440)}d ${Math.floor((minutes % 1440) / 60)}h`
}

// Only what the state badge does not already say.
export function stateNote(c) {
  if (c.unproven) return 'TMS write unproven, needs a check'
  if (c.state === 'CLOSED' && c.close_reason) return words(c.close_reason)
  if (c.needs_review) return 'Customer sent TEAM'
  if (c.change_requested) return 'Change requested, not yet checked'
  return ''
}

export function handlerOf(c, ai = { status: 'active', paused: [] }) {
  if (c.state === 'RESOLVED' || c.state === 'CLOSED') return null
  if (c.control_mode === 'human') return 'Operator'
  if (c.state === 'NEEDS_OPS') return 'Awaiting operator'
  if (ai.status === 'paused' || ai.paused.includes(c.brand)) return 'AI — Disabled'
  if (c.state === 'NEW') return 'Unassigned'
  return ai.status === 'error' ? 'AI — rules only' : 'AI'
}

const HANDLER = { AI: 'blue', 'AI — rules only': 'yellow', 'AI — Disabled': 'red', Operator: 'grape', 'Awaiting operator': 'orange', Unassigned: 'gray' }

export const Handler = ({ item }) => {
  const who = handlerOf(item, useContext(AiStatus))
  return who
    ? <Badge variant="outline" radius="sm" color={HANDLER[who]} style={{ flexShrink: 0 }}>{who}</Badge>
    : <Text size="sm" c="dimmed">–</Text>
}

// "Needs review" is not a stored state: it is NEEDS_OPS because the customer sent TEAM.
export const labelOf = (c) => (c.needs_review ? 'NEEDS_REVIEW' : c.state)

export const State = ({ value }) => <Badge color={COLORS[value] || 'gray'} variant="light" radius="sm">{words(value)}</Badge>

export const PageHead = ({ title, note, children }) => (
  <Group justify="space-between" align="flex-end" mb="lg">
    <div><Title order={2}>{title}</Title><Text c="dimmed" size="sm">{note}</Text></div>
    <Group gap="sm">{children}</Group>
  </Group>
)

export const Panel = ({ title, action, children, ...props }) => (
  <Card withBorder radius="lg" padding="lg" {...props}>
    {title && <Group justify="space-between" mb="sm"><Text fw={700}>{title}</Text>{action}</Group>}
    {children}
  </Card>
)

export const Empty = ({ title, note }) => (
  <Center py="xl">
    <Stack align="center" gap={4}>
      <ThemeIcon size="xl" radius="xl" variant="light" color="gray"><IconInbox size={22} /></ThemeIcon>
      <Text fw={600}>{title}</Text><Text size="sm" c="dimmed" ta="center">{note}</Text>
    </Stack>
  </Center>
)

export const Problem = ({ error }) => error
  ? <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} />} mb="md">{error}</Alert> : null

export function Sparkline({ values, color }) {
  if (!values?.some(Boolean)) return <svg className="spark" />
  const max = Math.max(...values)
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 100},${28 - (v / max) * 24}`).join(' ')
  return (
    <svg className="spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
      <polygon points={`0,30 ${points} 100,30`} fill={`var(--mantine-color-${color}-1)`} />
      <polyline points={points} fill="none" stroke={`var(--mantine-color-${color}-6)`} strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

export const LINES = [['contacted', 'blue', 'Contacted'], ['resolved', 'teal', 'Resolved'], ['needs_ops', 'orange', 'Needs attention']]

export function Chart({ series }) {
  const max = Math.max(4, ...series.flatMap((p) => LINES.map(([k]) => p[k])))
  const x = (i) => 34 + (i / Math.max(series.length - 1, 1)) * 660
  const y = (v) => 180 - (v / max) * 165
  const hour = (at) => new Date(at).toLocaleTimeString('en-IN', { hour: 'numeric' })
  return (
    <>
      <Group gap="lg" mb={8}>
        {LINES.map(([key, color, label]) => (
          <Group key={key} gap={6}><span className="dot" style={{ background: `var(--mantine-color-${color}-6)` }} /><Text size="xs">{label}</Text></Group>
        ))}
      </Group>
      <svg viewBox="0 0 704 204" width="100%" role="img" aria-label="Cases per hour over the last 24 hours">
        {[0, 0.5, 1].map((f) => (
          <g key={f}><line x1="34" x2="694" y1={y(max * f)} y2={y(max * f)} stroke="#e8ecf4" /><text x="0" y={y(max * f) + 4} className="axis">{Math.round(max * f)}</text></g>
        ))}
        {LINES.map(([key, color]) => (
          <polyline key={key} fill="none" strokeWidth="2.2" strokeLinejoin="round" stroke={`var(--mantine-color-${color}-6)`}
            points={series.map((p, i) => `${x(i)},${y(p[key])}`).join(' ')} />
        ))}
        {series.map((p, i) => (
          <g key={p.at}>
            {i % 4 === 0 && <text x={x(i)} y="200" textAnchor="middle" className="axis">{hour(p.at)}</text>}
            <rect x={x(i) - 13} y="10" width="26" height="172" fill="transparent">
              <title>{`${hour(p.at)}: ${p.contacted} contacted, ${p.resolved} resolved, ${p.needs_ops} needing attention`}</title>
            </rect>
          </g>
        ))}
      </svg>
    </>
  )
}
