import { Alert, Badge, Button, Checkbox, Code, CopyButton, Group, Modal, Select, Skeleton, Stack, Table, Tabs, Text, TextInput, Textarea, Timeline, Tooltip } from '@mantine/core'
import { useState } from 'react'
import { call, fail, toast, useApi } from '../api'
import { Composer, Messages } from '../conversation'
import { CLOSE_REASONS, Empty, Handler, labelOf, Problem, State, when, words } from '../ui'

const OPEN = ['NEW', 'AWAITING_CUSTOMER', 'AWAITING_CONFIRMATION', 'ACTION_PENDING', 'NEEDS_OPS']
const UNPROVEN = ['PENDING', 'IN_FLIGHT', 'ACKNOWLEDGED', 'UNKNOWN']

const RESOLVABLE = ['NEW', 'AWAITING_CUSTOMER', 'AWAITING_CONFIRMATION', 'NEEDS_OPS']
const OUTCOMES = [
  { value: 'reattempt_booked', label: 'Delivery re-attempt booked in TMS' },
  { value: 'address_corrected', label: 'Address corrected in TMS' },
  { value: 'prepaid_switched', label: 'Switched to prepaid in TMS' },
  { value: 'return_confirmed', label: 'Return (RTO) confirmed in TMS' },
  { value: 'customer_contacted', label: 'Customer contacted and issue resolved' },
  { value: 'issue_resolved', label: 'Customer issue resolved' },
  { value: 'other', label: 'Other' },
]
const PROOF = {
  reattempt_booked: 'The TMS must show a booking on exactly this date and slot.',
  address_corrected: 'The TMS address must differ from the failed attempt.',
  prepaid_switched: 'The TMS must show prepaid pending.',
  return_confirmed: 'The TMS must show the return as confirmed.',
}
const CONTACTS = [{ value: 'phone', label: 'Phone call' }, { value: 'chat', label: 'Chat' }, { value: 'email', label: 'Email' }, { value: 'in_person', label: 'In person' }]
const SLOTS = [{ value: 'morning', label: 'Morning' }, { value: 'afternoon', label: 'Afternoon' }, { value: 'evening', label: 'Evening' }]
const ORIGIN = { agent: 'Agent (automatic)', operator: 'Operator', customer_stop: 'Customer STOP' }
const BLANK = { outcome: null, date: '', slot: null, contact: null, reference: '', verified: false }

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
  const [form, setForm] = useState(BLANK)
  const [changing, setChanging] = useState('') // 'reopen' or 'close' for a resolved case

  if (!detail.data) return detail.error ? <Problem error={detail.error} /> : <Skeleton h={400} />
  const { case: c, messages, actions, events } = detail.data
  const { ai_off: aiOff, phone_opted_out: blocked, confirmed_request: confirmed } = detail.data
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }))
  const verifications = events.filter((e) => e.type === 'tms_verification')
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
    const body = { text: note, outcome: form.outcome, verified_in_tms: form.verified, reference: form.reference,
      date: form.date || '', slot: form.slot || '', contact: form.contact || '' }
    if (await act('resolve', body, 'Case resolved')) setResolving(false)
  }
  const formReady = form.outcome && form.verified && note.trim()
    && (form.outcome !== 'reattempt_booked' || (form.date && form.slot))
    && (form.outcome !== 'customer_contacted' || form.contact)
  const resolveWhy = !RESOLVABLE.includes(c.state) ? `A ${words(c.state)} case cannot be resolved.`
    : blocked ? 'This number opted out (STOP).' : unproven ? 'A TMS write is pending or unproven. Re-check it first.' : ''
  const releaseWhy = aiOff ? 'AI is currently disabled. Enable AI in Controls before releasing this case.'
    : blocked ? 'This number opted out (STOP).' : !open ? `The case is ${words(c.state)}.` : unproven ? 'A TMS write is still unproven.'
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
      {blocked && <Alert color="red" variant="light" title="Opted out (STOP)">No message, reminder or outreach can be sent to this number.</Alert>}
      {aiOff && !blocked && <Alert color="orange" variant="light" title="AI is off">Customers get rule-based replies. A confirmed request waits here for you; nothing is written to the TMS automatically.</Alert>}
      {confirmed && (
        <Alert color="blue" variant="light" title="Customer confirmed, not yet done">
          {words(confirmed.type)}{confirmed.date ? `: ${confirmed.date}, ${confirmed.slot}` : ''}. Sending it writes to the TMS and reads it back. The customer is not messaged.
          <Group mt="xs"><Button size="xs" loading={busy === 'book'} onClick={() => act('book')}>Send to TMS</Button></Group>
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
        {c.state === 'NEW' && <Action why={blocked ? 'This number opted out (STOP).' : ''} loading={busy === 'outreach'} onClick={() => act('outreach')}>Send opening message</Action>}
        <Action why={!open ? `The case is ${words(c.state)}.` : c.control_mode === 'human' ? 'You already have this case.' : ''} onClick={() => act('takeover', {}, 'You have taken over')}>Take over</Action>
        <Action why={releaseWhy} onClick={() => act('release', {}, 'Returned to the AI')}>Release to AI</Action>
        <Action why={resolveWhy} onClick={() => { setNote(''); setForm(BLANK); setResolving(true) }}>Resolve</Action>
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
          {blocked ? <Text size="sm" c="red" mt="xs">This number opted out (STOP). Messages are blocked.</Text>
            : <Composer onSend={(text) => act('send', { text })} placeholder="Reply as operator (takes over from the AI)" />}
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
          {!actions.length && !verifications.length && <Empty title="No writes" note="Nothing has been sent to or checked in the TMS for this case." />}
          {actions.map((a) => (
            <Group key={a.id} gap="xs" mb={6}>
              <Text size="sm" fw={600}>{words(a.type)}</Text><State value={a.state} />
              <Badge variant="light" color={a.origin === 'operator' ? 'violet' : 'gray'}>{ORIGIN[a.origin]}</Badge>
              <Text size="xs" c="dimmed">{when(a.created_at)}{a.actor ? ` · ${a.actor.replace('operator:', '')}` : ''}{a.result?.reason ? ` · ${words(a.result.reason)}` : ''}</Text>
            </Group>
          ))}
          {verifications.map((e, i) => (
            <Alert key={i} variant="light" color="teal" mt="xs" title={`TMS checked, no write · ${OUTCOMES.find((o) => o.value === e.data.outcome)?.label || e.data.outcome}`}>
              <Text size="sm">Status {e.data.status} · Payment {e.data.payment_mode} · Next attempt {e.data.next_attempt ? `${e.data.next_attempt.date}, ${e.data.next_attempt.slot}` : 'none'}</Text>
              <Text size="sm">Note: {e.data.note}{e.data.reference ? ` · Ref ${e.data.reference}` : ''}</Text>
              <Text size="xs" c="dimmed">{e.actor.replace('operator:', '')} · {when(e.at)}</Text>
            </Alert>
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
          <Select label="Outcome" placeholder="Choose one" data={OUTCOMES} value={form.outcome} onChange={set('outcome')} comboboxProps={{ zIndex: 500 }} withAsterisk />
          {PROOF[form.outcome] && <Text size="xs" c="dimmed">{PROOF[form.outcome]}</Text>}
          {form.outcome === 'reattempt_booked' && (
            <Group grow>
              <TextInput type="date" label="Delivery date" value={form.date} onChange={(e) => set('date')(e.target.value)} withAsterisk />
              <Select label="Time slot" data={SLOTS} value={form.slot} onChange={set('slot')} comboboxProps={{ zIndex: 500 }} withAsterisk />
            </Group>
          )}
          {form.outcome === 'customer_contacted' && <Select label="Contacted by" data={CONTACTS} value={form.contact} onChange={set('contact')} comboboxProps={{ zIndex: 500 }} withAsterisk />}
          <TextInput label="TMS or booking reference (optional)" value={form.reference} onChange={(e) => set('reference')(e.target.value)} maxLength={60} />
          <Textarea label="What did you check and do?" description="No names, phone numbers or addresses." value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} autosize minRows={2} withAsterisk />
          <Checkbox checked={form.verified} onChange={(e) => set('verified')(e.target.checked)} label="I checked this shipment in the TMS. The app will read it again before resolving." />
          <Button disabled={!formReady} loading={busy === 'resolve'} onClick={resolve}>Confirm resolution</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}
