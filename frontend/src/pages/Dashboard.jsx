import { Anchor, SimpleGrid, Skeleton, Text, ThemeIcon } from '@mantine/core'
import { IconAlertCircle, IconCircleCheck, IconClock, IconEye, IconHeadset, IconHelpCircle, IconLifebuoy, IconMessage } from '@tabler/icons-react'
import { useApi } from '../api'
import { Chart, duration, Empty, PageHead, Panel, Sparkline } from '../ui'
import { CaseTable } from './Cases'
import Handling from './Handling'

// key: [label, icon, colour, destination, sparkline]
export const CARDS = {
  contacted: ['Contacted', IconMessage, 'blue', '#/cases?metric=contacted', 'contacted'],
  opened: ['Opened', IconEye, 'grape', '#/cases?metric=opened'],
  resolved_verified: ['Resolved, verified', IconCircleCheck, 'teal', '#/cases?metric=resolved', 'resolved'],
  rescued_percent_proxy: ['Rescued % (proxy)', IconLifebuoy, 'orange', '#/analytics?view=rescue'],
  median_minutes_to_resolve: ['Median, failed attempt to resolved', IconClock, 'violet', '#/analytics?view=resolution'],
  escalated: ['Needs review (sent TEAM)', IconHeadset, 'pink', '#/cases?metric=escalated'],
  needs_attention: ['Attention items', IconAlertCircle, 'red', '#/attention'],
  unproven: ['Cases with unproven writes', IconHelpCircle, 'red', '#/cases?metric=unproven'],
}

export function Metrics({ info }) {
  if (!info.home_cards.length) return <Text size="sm" c="dimmed" mb="md">All cards are hidden. <Anchor href="#/controls">Choose cards in Controls</Anchor>.</Text>
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, md: Math.min(3, info.home_cards.length), xl: Math.min(5, info.home_cards.length) }} mb="md">
      {info.home_cards.map((key) => {
        const [label, Icon, color, href, line] = CARDS[key]
        const v = info.metrics[key]
        const shown = key === 'median_minutes_to_resolve' ? duration(v) : v === null ? '–' : key === 'rescued_percent_proxy' ? `${v}%` : v
        return (
          <Panel key={key} padding="md" component="a" href={href} className="metric">
            <ThemeIcon variant="light" color={color} radius="xl" size="lg"><Icon size={19} /></ThemeIcon>
            <Text fz={28} fw={800} mt={6} lh={1.1}>{shown}</Text>
            <Text size="sm" c="dimmed">{label}</Text>
            {key === 'rescued_percent_proxy' && <Text size="xs" c="dimmed">{info.metrics.rescued} of {info.metrics.contacted} contacted</Text>}
            <Sparkline color={color} values={line && info.series.map((p) => p[line])} />
          </Panel>
        )
      })}
    </SimpleGrid>
  )
}

export default function Dashboard({ info, reload, onOpen }) {
  const list = useApi('/console/cases', 6000)
  if (!info) return <Skeleton h={500} />
  const recent = list.data?.cases || []
  return (
    <>
      <PageHead title="Operations overview" note="Failed deliveries, and what is being done about them." />
      <Metrics info={info} />
      <Panel title="Recent cases" mb="md" action={<Anchor size="sm" href="#/cases">View all</Anchor>}>
        <Text size="xs" c="dimmed" mb="xs">Most recently active first, including resolved and closed.</Text>
        {!list.data ? <Skeleton h={200} /> : recent.length ? <CaseTable cases={recent.slice(0, 6)} onOpen={onOpen} /> : <Empty title="No cases yet" note="They appear after the first TMS poll." />}
      </Panel>
      <Handling info={info} onOpen={onOpen} reload={reload} />
      <Panel title="Last 24 hours"><Chart series={info.series} /></Panel>
    </>
  )
}
