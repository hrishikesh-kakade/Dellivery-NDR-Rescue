import { Anchor, Badge, Button, Group, Pagination, Select, Skeleton, Table, Text, TextInput } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { useApi } from '../api'
import { Empty, Handler, labelOf, LANGUAGES, PageHead, Panel, Problem, REASONS, State, stateNote, STATES, when, words } from '../ui'

export function CaseTable({ cases, onOpen }) {
  const heads = ['AWB', 'Brand', 'Reason', 'State', 'Handler', 'Last status change', 'Attempted']
  return (
    <Table.ScrollContainer minWidth={860}>
      <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
        <Table.Thead><Table.Tr>{heads.map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>{cases.map((c) => (
          <Table.Tr key={c.id} onClick={() => onOpen(c.id)} style={{ cursor: 'pointer' }}>
            <Table.Td><Anchor component="button" fw={600} size="sm" onClick={(e) => { e.stopPropagation(); onOpen(c.id) }}>{c.awb}</Anchor></Table.Td>
            <Table.Td><Text size="sm">{c.brand}</Text></Table.Td>
            <Table.Td><Text size="sm">{words(c.reason_code)}</Text></Table.Td>
            <Table.Td>
              <State value={labelOf(c)} />
              {stateNote(c) && <Text size="xs" c={c.unproven ? 'red' : 'dimmed'}>{stateNote(c)}</Text>}
            </Table.Td>
            <Table.Td><Handler item={c} /></Table.Td>
            <Table.Td><Text size="sm">{c.status_changed_at ? when(c.status_changed_at) : '–'}</Text></Table.Td>
            <Table.Td><Text size="sm" c="dimmed">{when(c.attempted_at)}</Text></Table.Td>
          </Table.Tr>
        ))}</Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

const EMPTY = { q: '', state: null, reason: null, language: null, brand: null }
const METRIC = {
  contacted: 'Contacted: at least one message sent', opened: 'Opened: the customer opened the chat',
  resolved: 'Resolved, verified: a change proven in the TMS', rescued: 'Rescued: verified re-attempt, address or prepaid',
  escalated: 'Needs review: the customer sent TEAM', change_requested: 'Change requested, not yet checked', unproven: 'Has an unproven TMS write',
}

export default function Cases({ brands, onOpen, params }) {
  // The filter that brought you here lives in the address, so a reload keeps it.
  const metric = METRIC[params.get('metric')] ? params.get('metric') : ''
  const [filter, setFilter] = useState(EMPTY)
  const [page, setPage] = useState(1)
  const [q] = useDebouncedValue(filter.q, 300)
  const query = new URLSearchParams(Object.entries({ ...filter, metric, q: q.trim(), offset: (page - 1) * 50 }).filter(([, v]) => v))
  const list = useApi('/console/cases?' + query, 6000)
  const change = (name, value) => { setFilter((f) => ({ ...f, [name]: value })); setPage(1) }
  const select = (name, label, data) => (
    <Select placeholder={label} aria-label={label} data={data} value={filter[name]} onChange={(v) => change(name, v)} clearable w={190} />
  )
  const total = list.data?.total || 0
  return (
    <>
      <PageHead title="NDR cases" note={list.data ? `${total.toLocaleString('en-IN')} matching cases` : 'Loading cases'} />
      <Problem error={list.error} />
      <Panel>
        <Group mb="md">
          <TextInput leftSection={<IconSearch size={16} />} placeholder="Search AWB or brand" aria-label="Search AWB or brand"
            value={filter.q} onChange={(e) => change('q', e.target.value)} w={240} />
          {select('state', 'All states', [...STATES, 'NEEDS_REVIEW'].map((v) => ({ value: v, label: words(v) })))}
          {select('reason', 'All reasons', REASONS.map((v) => ({ value: v, label: words(v) })))}
          {select('language', 'All languages', LANGUAGES)}
          {select('brand', 'All brands', brands)}
          <Button variant="subtle" onClick={() => { setFilter(EMPTY); setPage(1); location.hash = '#/cases' }}>Clear</Button>
        </Group>
        {metric && (
          <Group mb="sm" gap="xs">
            <Badge size="lg" variant="light">{METRIC[metric]}</Badge>
            <Anchor size="sm" href="#/cases">Remove filter</Anchor>
          </Group>
        )}
        {!list.data || list.loading ? <Skeleton h={260} />
          : !list.data.cases.length ? <Empty title="No matching cases" note="Change or clear the filters." />
            : <CaseTable cases={list.data.cases} onOpen={onOpen} />}
        {total > 50 && <Group justify="center" mt="md"><Pagination total={Math.ceil(total / 50)} value={page} onChange={setPage} /></Group>}
      </Panel>
    </>
  )
}
