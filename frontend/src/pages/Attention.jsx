import { Anchor, Badge, Group, Select, Skeleton, Table, Text, TextInput } from '@mantine/core'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { useApi } from '../api'
import { Empty, PageHead, Panel, Problem, State, when, words } from '../ui'

const KINDS = {
  customer_request: ['Needs review (TEAM)', 'pink'], change_request: ['Change requested', 'grape'], needs_operator: ['Needs operator', 'orange'],
  unproven_write: ['Unproven write', 'red'], stuck_write: ['Unfinished write', 'yellow'], failed_action: ['Failed action', 'red'],
  job_failed: ['Failed job', 'red'], job_retrying: ['Job retrying', 'yellow'], job_stalled: ['Stalled job', 'orange'],
}

export default function Attention({ onOpen }) {
  const list = useApi('/console/attention', 5000)
  const [kind, setKind] = useState(null)
  const [q, setQ] = useState('')
  const items = list.data?.items || []
  const needle = q.trim().toLowerCase()
  const shown = items.filter((i) => (!kind || i.kind === kind)
    && (!needle || `${i.awb} ${i.brand} ${i.reason}`.toLowerCase().includes(needle)))
  const options = Object.entries(KINDS).map(([value, [label]]) => ({ value, label: `${label} (${items.filter((i) => i.kind === value).length})` }))
  return (
    <>
      <PageHead title="Attention required" note="Open problems only. Verified and completed work is not listed." />
      <Problem error={list.error} />
      <Panel>
        <Group mb="md">
          <Select placeholder="All kinds" aria-label="Kind" data={options} value={kind} onChange={setKind} clearable w={240} />
          <TextInput leftSection={<IconSearch size={16} />} placeholder="Search AWB, brand or reason" aria-label="Search attention items" value={q} onChange={(e) => setQ(e.target.value)} w={260} />
        </Group>
        {!list.data ? <Skeleton h={200} /> : !shown.length ? <Empty title="Nothing waiting" note={items.length ? 'No item matches these filters.' : 'No case or job needs a person right now.'} /> : (
          <Table.ScrollContainer minWidth={760}>
            <Table highlightOnHover verticalSpacing="sm">
              <Table.Thead><Table.Tr>{['Kind', 'Case', 'Brand', 'What happened', 'State', 'Since'].map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
              <Table.Tbody>{shown.map((i) => (
                <Table.Tr key={`${i.kind}-${i.case_id}-${i.job_id}-${i.at}`} onClick={() => i.case_id && onOpen(i.case_id)} style={{ cursor: i.case_id ? 'pointer' : 'default' }}>
                  <Table.Td><Badge variant="light" radius="sm" color={KINDS[i.kind][1]}>{KINDS[i.kind][0]}</Badge></Table.Td>
                  <Table.Td>{i.case_id ? <Anchor component="button" size="sm" fw={600}>{i.awb}</Anchor> : <Text size="sm">Job {i.job_id}</Text>}</Table.Td>
                  <Table.Td><Text size="sm">{i.brand || '–'}</Text></Table.Td>
                  <Table.Td><Text size="sm">{words(i.reason)}</Text></Table.Td>
                  <Table.Td>{i.state ? <State value={i.state} /> : '–'}</Table.Td>
                  <Table.Td><Text size="sm">{i.at ? when(i.at) : '–'}</Text></Table.Td>
                </Table.Tr>
              ))}</Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Panel>
    </>
  )
}
