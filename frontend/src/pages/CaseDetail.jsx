import { Alert, Badge, Button, Checkbox, Code, CopyButton, Group, Modal, Skeleton, Stack, Table, Tabs, Text, Textarea, Timeline, Tooltip } from '@mantine/core'
import { useState } from 'react'
import { call, fail, toast, useApi } from '../api'
import { Composer, Messages } from '../conversation'
import { CLOSE_REASONS, Empty, Handler, labelOf, Problem, State, when, words } from '../ui'

const OPEN = ['NEW', 'AWAITING_CUSTOMER', 'AWAITING_CONFIRMATION', 'ACTION_PENDING', 'NEEDS_OPS']
const UNPROVEN = ['PENDING', 'IN_FLIGHT', 'ACKNOWLEDGED', 'UNKNOWN']

const MODEL = { not_needed: 'rules were enough', off: 'no model configured', ok: 'model used', failed: 'model failed, rules used' }
const understood = (d) => [
  d.day && `day ${d.day}`, d.slot && d.slot, d.tentative && 'tentative', d.rejected && 'rejected a day or time',
  d.beyond_window && 'outside the window', d.intent && `model intent: ${d.intent}`, MODEL[d.llm],
].filter(Boolean).join(' · ')

// A disabled button explains itself.
const Action = ({ why, children, ...props }) => (
  <Tooltip label={why} disabled={!why} multiline maw={260}>
    <span><Button size="xs" variant="default" disabled={!!why} {...props}>{children}</Button></span>
  </Tooltip>
)

export default function CaseDetail({ id, onChange }) {
  const detail = useApi('/console/cases/' + id, 8000)
  const [tms, setTms] = useState(null)
  const [link, setLink] = useState('')
  const [busy, setBusy] = useState('')
  const [resolving, setResolving] = useState(false)
  const [note, setNote] = useState('')
  const [checked, setChecked] = useState(false)
  const [changing, setChanging] = useState('') // 'reopen' or 'close' for a resolved case

  if (!detail.data) return detail.error ? <Problem error={detail.error} /> : <Skeleton h={400} />
  const { case: c, messages, actions, events } = detail.data
  const unproven = actions.some((a) => UNPROVEN.includes(a.state))
  const unknown = actions.some((a) => a.state === 'UNKNOWN')
  const open = OPEN.includes(c.state)
  const asked = events.filter((e) => e.type === 'escalated').at(-1)
  const paymentLink = detail.data.payment_link

  const act = async (what, body = {}, done = '') => {
    setBusy(what)
    try {
      const result = await call(`/console/cases/${id}/${what}`, body)
      if (result.token) setLink(`${location.origin}/#/chat/${result.token}`)
      if (result.message) toast(result.message, result.verified ? 'teal' : 'orange')
      else if (done) toast(done)
      await detail.reload()
      onChange?.()
      return true
    } catch (error) {
      fail(error)
      return false
    } finally {
      setBusy('')
    }
  }
  const checkTms = () => {
    setBusy('tms')
    call(`/console/cases/${id}?shipment=true`).then((d) => { setTms(d.shipment); detail.reload() }).catch(fail).finally(() => setBusy(''))
  }
  const resolve = async () => {
    if (await act('resolve', { text: note, confirm_unproven: checked }, 'Case resolved')) setResolving(false)
  }
  const releaseWhy = !open ? `The case is ${words(c.state)}.` : unproven ? 'A TMS write is still unproven.'
    : c.state !== 'NEEDS_OPS' && c.control_mode === 'ai' ? 'The AI already has this case.' : ''

  return (
    <Stack gap="sm">
      <Group gap="xs">
        <Text fw={800} size="lg">{c.awb}</Text>
        <State value={labelOf(c)} />
        <Handler item={c} />
        <Text size="sm" c="dimmed">{c.brand} · {words(c.reason_code)} · attempt {c.attempt_no}</Text>
      </Group>
      <Text size="sm"><b>{c.customer}</b> · {c.phone}<br />{c.address.line1}, {c.address.city} {c.address.pincode}</Text>
      {c.close_reason && <Alert color="gray" variant="light">{CLOSE_REASONS[c.close_reason] || words(c.close_reason)}</Alert>}
      {asked && (c.needs_review || c.control_mode === 'human') && open && (
        <Alert color="pink" variant="light" title="Customer sent TEAM">
          Requested {when(asked.at)}. {c.control_mode === 'human' ? 'An operator has the case.' : 'No operator has taken it yet. The AI has stopped replying on its own.'}
        </Alert>
      )}
      {c.change_requested && (
        <Alert color="grape" variant="light" title="The customer asked for a change">
          Nothing was changed in the booking or the payment. Check the conversation, then mark it as checked.
          <Group mt="xs"><Button size="xs" loading={busy === 'reviewed'} onClick={() => act('reviewed', {}, 'Marked as checked')}>Mark as checked</Button></Group>
        </Alert>
      )}
      {unknown && <Alert color="red" variant="light" title="Unproven TMS write">Nothing is confirmed. Re-check it, and look at the TMS timeline before contacting the customer.</Alert>}
      <Group gap="xs">
        <Action loading={busy === 'link'} onClick={() => act('link')}>Customer chat link</Action>
        {c.state === 'NEW' && <Action loading={busy === 'outreach'} onClick={() => act('outreach', {}, 'Opening message queued')}>Contact now</Action>}
        <Action why={!open ? `The case is ${words(c.state)}.` : c.control_mode === 'human' ? 'You already have this case.' : ''} onClick={() => act('takeover', {}, 'You have taken over')}>Take over</Action>
        <Action why={releaseWhy} onClick={() => act('release', {}, 'Returned to the AI')}>Release to AI</Action>
        <Action why={c.state !== 'NEEDS_OPS' ? 'Only cases that need attention can be resolved.' : ''} onClick={() => { setNote(''); setChecked(false); setResolving(true) }}>Resolve</Action>
        {c.state === 'RESOLVED' && <Action onClick={() => { setNote(''); setChanging('reopen') }}>Reopen</Action>}
        {c.state === 'RESOLVED' && <Action onClick={() => { setNote(''); setChanging('close') }}>Close</Action>}
        <Action why={!unknown ? 'There is no unknown write.' : ''} loading={busy === 'reconcile'} onClick={() => act('reconcile')}>Re-check unknown write</Action>
      </Group>
      {link && (
        <Alert variant="light">
          <Group justify="space-between" wrap="nowrap">
            <Text size="xs" component="a" href={link} target="_blank" rel="noreferrer" style={{ wordBreak: 'break-all' }}>{link}</Text>
            <CopyButton value={link}>{({ copied, copy }) => <Button size="compact-xs" variant="light" onClick={copy}>{copied ? 'Copied' : 'Copy'}</Button>}</CopyButton>
          </Group>
        </Alert>
      )}
      <Tabs defaultValue="chat">
        <Tabs.List>
          <Tabs.Tab value="chat">Conversation</Tabs.Tab>
          <Tabs.Tab value="tms">TMS verification</Tabs.Tab>
          <Tabs.Tab value="writes">Writes ({actions.length})</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="chat" pt="sm">
          <Messages messages={messages} paymentLink={paymentLink} height={340} />
          <Composer onSend={(text) => act('send', { text })} placeholder="Reply as operator (takes over from the AI)" />
        </Tabs.Panel>
        <Tabs.Panel value="tms" pt="sm">
          <Button size="xs" loading={busy === 'tms'} onClick={checkTms}>Read shipment from TMS</Button>
          {paymentLink && (
            <Text size="sm" mt="sm">Payment link for the verified switch to prepaid: <a href={paymentLink} target="_blank" rel="noopener noreferrer">{paymentLink}</a></Text>
          )}
          {tms?.error && <Problem error={`Could not read the TMS: ${tms.error}`} />}
          {tms && !tms.error && (
            <Stack gap="xs" mt="sm">
              <Text size="sm">Status <b>{tms.status}</b> · Payment <b>{tms.payment_mode}</b> · Opted out <b>{tms.opted_out ? 'yes' : 'no'}</b><br />
                Next attempt <b>{tms.next_attempt ? `${tms.next_attempt.date}, ${tms.next_attempt.slot}` : 'none booked'}</b></Text>
              <Table>
                <Table.Thead><Table.Tr><Table.Th>When</Table.Th><Table.Th>Event</Table.Th><Table.Th>Detail</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>{tms.timeline.map((e, i) => (
                  <Table.Tr key={i}><Table.Td>{when(e.at)}</Table.Td><Table.Td>{words(e.event)}</Table.Td><Table.Td>{typeof e.detail === 'string' ? e.detail : JSON.stringify(e.detail)}</Table.Td></Table.Tr>
                ))}</Table.Tbody>
              </Table>
            </Stack>
          )}
        </Tabs.Panel>
        <Tabs.Panel value="writes" pt="sm">
          {!actions.length && <Empty title="No writes" note="Nothing has been sent to the TMS for this case." />}
          {actions.map((a) => (
            <Group key={a.id} gap="xs" mb={6}>
              <Text size="sm" fw={600}>{words(a.type)}</Text><State value={a.state} />
              <Text size="xs" c="dimmed">{when(a.created_at)}{a.result?.reason ? ` · ${words(a.result.reason)}` : ''}</Text>
            </Group>
          ))}
        </Tabs.Panel>
        <Tabs.Panel value="history" pt="sm">
          <Timeline bulletSize={12} lineWidth={2} active={events.length}>
            {events.map((e, i) => (
              <Timeline.Item key={i} title={<Text size="sm" fw={600}>{words(e.type)}</Text>}>
                <Text size="xs" c="dimmed">{when(e.at)} · {e.actor}</Text>{e.type === 'turn' && <Text size="sm">{understood(e.data)}</Text>}<Code style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(e.data)}</Code>
              </Timeline.Item>
            ))}
          </Timeline>
        </Tabs.Panel>
      </Tabs>
      <Modal opened={!!changing} onClose={() => setChanging('')} title={changing === 'close' ? 'Close resolved case' : 'Reopen resolved case'} zIndex={400}>
        <Stack>
          <Text size="sm">{changing === 'close' ? 'The case becomes Closed.' : 'The case goes to Needs ops and you hold it; the AI stays silent.'} Verified changes stay as they are: nothing is sent to the TMS.</Text>
          <Textarea label="Why?" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} autosize minRows={2} data-autofocus />
          <Button disabled={!note.trim()} loading={busy === changing} onClick={async () => { if (await act(changing, { text: note }, 'Status changed')) setChanging('') }}>Confirm</Button>
        </Stack>
      </Modal>
      <Modal opened={resolving} onClose={() => setResolving(false)} title="Resolve case" zIndex={400}>
        <Stack>
          <Textarea label="What did you check or do?" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} autosize minRows={2} data-autofocus />
          {unproven && <Checkbox color="red" checked={checked} onChange={(e) => setChecked(e.target.checked)} label="A TMS write is still unproven. I checked the TMS timeline myself." />}
          <Button disabled={!note.trim() || (unproven && !checked)} loading={busy === 'resolve'} onClick={resolve}>Resolve</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}
