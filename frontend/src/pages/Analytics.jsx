import { Group, Progress, SegmentedControl, SimpleGrid, Skeleton, Table, Text } from '@mantine/core'
import { useEffect, useState } from 'react'
import { useApi } from '../api'
import { Chart, duration, LANGUAGES, PageHead, Panel, Problem, words } from '../ui'

const PERIODS = [{ value: '1', label: '24 hours' }, { value: '7', label: '7 days' }, { value: '30', label: '30 days' }, { value: '0', label: 'All time' }]
const language = (v) => LANGUAGES.find((l) => l.value === v)?.label || 'Not known'
const percent = (r) => (r.percent === null ? '–' : `${r.percent}%`)

function Stat({ label, value, how }) {
  return (
    <Panel padding="md">
      <Text fz={24} fw={800} lh={1.2}>{value}</Text>
      <Text size="sm" fw={600}>{label}</Text>
      <Text size="xs" c="dimmed">{how}</Text>
    </Panel>
  )
}

const Rate = ({ label, rate, how }) => <Stat label={label} value={percent(rate)} how={`${rate.part} of ${rate.whole} ${how}`} />

function Bars({ title, note, rows, name = words, ...props }) {
  const max = Math.max(1, ...rows.map((r) => r.n))
  return (
    <Panel title={title} {...props}>
      {note && <Text size="xs" c="dimmed" mb="xs">{note}</Text>}
      {!rows.some((r) => r.n) && <Text size="sm" c="dimmed">No data.</Text>}
      {rows.some((r) => r.n) && rows.map((r) => (
        <div key={r.name} style={{ marginBottom: 8 }}>
          <Group justify="space-between"><Text size="sm">{name(r.name)}</Text><Text size="sm" fw={600}>{r.n}</Text></Group>
          <Progress value={(100 * r.n) / max} size="sm" />
        </div>
      ))}
    </Panel>
  )
}

function Recovery({ title, rows, name = words }) {
  return (
    <Panel title={title}>
      {!rows.length && <Text size="sm" c="dimmed">No contacted cases in this period.</Text>}
      {rows.map((r) => (
        <div key={r.name} style={{ marginBottom: 8 }}>
          <Group justify="space-between" wrap="nowrap"><Text size="sm">{name(r.name)}</Text><Text size="sm" fw={600}>{percent(r)} <Text span size="xs" c="dimmed">({r.part}/{r.whole})</Text></Text></Group>
          <Progress value={r.percent || 0} size="sm" color="teal" />
        </div>
      ))}
    </Panel>
  )
}

function Grid({ heads, rows }) {
  return (
    <Table.ScrollContainer minWidth={560}>
      <Table>
        <Table.Thead><Table.Tr>{heads.map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>{rows.map((cells) => <Table.Tr key={cells[0]}>{cells.map((c, i) => <Table.Td key={heads[i]}>{c}</Table.Td>)}</Table.Tr>)}</Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

export default function Analytics({ info, params }) {
  const view = params.get('view')
  const [days, setDays] = useState('0')
  const report = useApi('/console/analytics?days=' + days, 15000)
  const d = report.data
  const ready = !!d
  useEffect(() => { if (view && ready) document.getElementById(view)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }, [view, ready])
  return (
    <>
      <PageHead title="Analytics" note="Cases first contacted in the chosen period. Pending and unproven work is never counted as success.">
        <SegmentedControl data={PERIODS} value={days} onChange={setDays} aria-label="Period" />
      </PageHead>
      <Problem error={report.error} />
      {!d ? <Skeleton h={500} /> : (
        <>
          <SimpleGrid cols={{ base: 1, xs: 2, lg: 4 }} mb="md">
            <Rate label="Response rate" rate={d.response} how="contacted cases got a reply" />
            <Rate label="Confirmation rate" rate={d.confirmation} how="cases shown a proposal agreed to one" />
            <Rate label="Sent TEAM" rate={d.escalation} how="contacted cases" />
            <Rate label="Operator takeover" rate={d.takeover} how="contacted cases" />
            <Stat label="Time to first reply" value={duration(d.first_response_minutes === null ? null : Math.round(d.first_response_minutes))} how="Average, first message sent to first customer message" />
            <Stat label="Confirm to verified" value={d.verify_seconds === null ? '–' : `${d.verify_seconds}s`} how="Average, customer's yes to TMS proof" />
            <Stat label="Failed writes" value={d.failed_writes} how="Refused or cancelled" />
            <Stat label="Unproven writes" value={d.unproven_writes} how="Sent, not yet proven" />
          </SimpleGrid>
          <div id="rescue" className={view === 'rescue' ? 'focused' : ''}>
            <SimpleGrid cols={{ base: 1, md: 2 }} mb="md">
              <Panel title="Recovery rate">
                <Text fz={32} fw={800}>{percent(d.recovery)}</Text>
                <Text size="sm">{d.recovery.part} of {d.recovery.whole} contacted cases</Text>
                <Text size="xs" c="dimmed">A case counts when a re-attempt, address change or prepaid switch is verified in the TMS. Delivery after the re-attempt is not measured, so this is a proxy.</Text>
              </Panel>
              <Recovery title="By NDR reason" rows={d.by_reason} />
              <Recovery title="By brand" rows={d.by_brand} name={(v) => v} />
              <Recovery title="By language" rows={d.by_language} name={language} />
            </SimpleGrid>
          </div>
          <Panel title="TMS writes by type" mb="md">
            <Text size="xs" c="dimmed" mb="xs">Success rate = verified ÷ (verified + failed + unproven). Pending writes are left out. These are bookings and changes, not completed deliveries.</Text>
            <Grid heads={['Type', 'Verified', 'Failed', 'Unproven', 'Pending', 'Success rate']}
              rows={d.actions.map((a) => [{ reattempt: 'Re-attempt booking', address: 'Address correction', prepaid: 'Payment conversion', rto: 'Return to origin' }[a.type], a.verified, a.failed, a.unproven, a.pending, percent(a)])} />
          </Panel>
          <div id="resolution" className={view === 'resolution' ? 'focused' : ''}>
            <SimpleGrid cols={{ base: 1, md: 3 }} mb="md">
              <Bars title="Resolution time" name={(v) => v} rows={d.resolution_buckets}
                note={`Failed attempt to first resolved. Median: ${d.resolution_median_hours === null ? 'no data' : `${d.resolution_median_hours} hours`}.`} />
              <Bars title="Age of open cases" name={(v) => v} rows={d.open_age} note="All open cases now, since the failed attempt." />
              <Bars title="Where open cases are" rows={d.open_status} note="All open cases now." />
            </SimpleGrid>
          </div>
          <Panel title="Background jobs" mb="md">
            <Text size="xs" c="dimmed" mb="xs">All time: jobs carry no creation date.</Text>
            <Grid heads={['Job', 'Total', 'Done', 'Failed', 'Queued', 'Running', 'Retried']}
              rows={d.jobs.map((j) => [words(j.type), j.total, j.done, j.failed, j.queued, j.running, j.retried])} />
          </Panel>
          {info && <Panel title="Last 24 hours"><Chart series={info.series} /></Panel>}
        </>
      )}
    </>
  )
}
