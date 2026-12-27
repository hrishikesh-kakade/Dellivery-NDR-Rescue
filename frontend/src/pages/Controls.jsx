import { Alert, Badge, Button, Checkbox, Group, Modal, PasswordInput, SegmentedControl, SimpleGrid, Skeleton, Stack, Switch, Text, TextInput } from '@mantine/core'
import { useState } from 'react'
import { call, fail, toast, useApi } from '../api'
import { PageHead, Panel, Problem, when, words } from '../ui'
import { CARDS } from './Dashboard'

const PERIODS = [{ value: '1', label: '24 hours' }, { value: '7', label: '7 days' }, { value: '30', label: '30 days' }, { value: '0', label: 'All time' }]
const SPECS = { context_window: 'Context window', max_output_tokens: 'Maximum output tokens', owned_by: 'Owned by', input_modalities: 'Input', output_modalities: 'Output', capabilities: 'Capabilities', provider_active: 'Active at provider' }
const number = (v) => (v === null || v === undefined ? 'unavailable' : v.toLocaleString('en-IN'))
const text = (v) => (Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : typeof v === 'number' ? number(v) : String(v))

function KillSwitch({ info, reload, updated, after }) {
  const [asking, setAsking] = useState(false)
  const paused = info.kill_switch
  const pause = (body, done) => call('/console/pause', body).then(() => { toast(done, body.on ? 'orange' : 'teal'); after(); return reload() }).catch(fail)
  return (
    <Panel title="Kill switch" mb="md">
      <Switch size="lg" color="teal" checked={!paused} label={paused ? 'AI is paused' : 'AI is switched on'}
        onChange={() => (paused ? pause({ on: false }, 'AI resumed') : setAsking(true))} />
      <Alert mt="sm" variant="light" color={paused ? 'orange' : info.ai.status === 'error' ? 'red' : 'blue'}>
        {paused ? 'No model calls and no automatic messages or TMS writes. Customers still get rule-based replies; confirmed requests wait for an operator.'
          : `The AI is answering customers. Switching it off stops AI messages and TMS writes.${info.ai.status === 'error' ? ` Problem: ${info.ai.detail}.` : ''}`}
      </Alert>
      <Text size="xs" c="dimmed" mt="xs">{updated ? `Last changed ${when(updated.at)} by ${updated.by}` : 'Never changed'}</Text>
      {info.paused_brands.map((brand) => (
        <Group key={brand} mt="xs" gap="xs">
          <Text size="sm">The AI is still paused for {brand}.</Text>
          <Button size="compact-xs" variant="light" onClick={() => pause({ on: false, brand }, `${brand} resumed`)}>Resume</Button>
        </Group>
      ))}
      <Modal opened={asking} onClose={() => setAsking(false)} title="Pause the AI?">
        <Text size="sm" mb="md">AI messages and TMS writes stop until you resume. Operators can still work.</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setAsking(false)}>Keep running</Button>
          <Button color="red" onClick={() => { setAsking(false); pause({ on: true }, 'AI paused') }}>Pause AI</Button>
        </Group>
      </Modal>
    </Panel>
  )
}

function Specs({ id }) {
  const specs = useApi(`/console/models/${id}/specs`, 600000)
  if (!specs.data) return <Text size="xs" c="dimmed">Reading specifications from the provider…</Text>
  const found = Object.entries(specs.data.specs)
  return (
    <>
      <Text size="xs" fw={700} mt="xs">Specifications reported by the provider</Text>
      {found.map(([k, v]) => <Text key={k} size="sm">{SPECS[k]}: <b>{text(v)}</b></Text>)}
      <Text size="xs" c="dimmed">{specs.data.error ? `Unavailable: ${specs.data.error}.` : `Anything not listed is not reported${found.length ? '' : ' (the provider reports nothing)'}.`}</Text>
    </>
  )
}

function Model({ m, onChange }) {
  const [busy, setBusy] = useState(false)
  const act = (path, options, done) => {
    setBusy(true)
    const request = options ? fetch(`/api/console/models/${m.id}`, options).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail) }) : call(path, {})
    request.then(() => { toast(done); return onChange() }).catch(fail).finally(() => setBusy(false))
  }
  const u = m.usage
  return (
    <Panel padding="md">
      <Group justify="space-between" mb={4} wrap="nowrap">
        <Text fw={700}>{m.label}</Text>
        {m.active ? <Badge color={m.status === 'failed on the last call' ? 'red' : 'teal'}>Active</Badge> : <Badge color="gray" variant="light">Not active</Badge>}
      </Group>
      <Text size="sm">Model: <b>{m.model || 'not set'}</b></Text>
      <Text size="sm">Provider: <b>{m.provider || 'not set'}</b></Text>
      <Text size="sm" style={{ wordBreak: 'break-all' }}>Endpoint: {m.base_url || 'not set'}</Text>
      <Text size="sm">Status: {words(m.status)}{m.error ? ` (${m.error})` : ''}</Text>
      <Text size="sm">Configuration: {m.configuration} · API key {m.has_key ? 'set (hidden)' : 'not set'}</Text>
      {m.configuration === 'complete' && <Specs id={m.id} />}
      <Text size="xs" fw={700} mt="xs">Tokens used by this app</Text>
      {u.calls ? (
        <>
          <Text size="sm">Input {number(u.input)} · Output {number(u.output)} · Total {number(u.total)} · {u.calls} call{u.calls === 1 ? '' : 's'}</Text>
          <Text size="xs" c="dimmed">From {when(u.since)}, last update {when(u.last)}</Text>
        </>
      ) : <Text size="sm" c="dimmed">No usage recorded in this period.</Text>}
      <Text size="xs" fw={700} mt="xs">Remaining quota</Text>
      {u.quota?.remaining_tokens || u.quota?.remaining_requests ? (
        <Text size="sm">
          {u.quota.remaining_tokens && `${u.quota.remaining_tokens} tokens left${u.quota.reset_tokens ? ` (resets in ${u.quota.reset_tokens})` : ''}. `}
          {u.quota.remaining_requests && `${u.quota.remaining_requests} requests left. `}
          <Text span size="xs" c="dimmed">Provider rate-limit headers, {when(u.quota.as_of)}. Not a billing balance.</Text>
        </Text>
      ) : <Text size="sm" c="dimmed">Unavailable: the provider has not reported it.</Text>}
      <Group gap="xs" mt="sm">
        {!m.active && <Button size="xs" loading={busy} disabled={m.configuration !== 'complete'} onClick={() => act(`/console/models/${m.id}/activate`, null, `Now using ${m.model}`)}>Test and use</Button>}
        {!m.active && m.source === 'console' && <Button size="xs" variant="subtle" color="red" onClick={() => act('', { method: 'DELETE', headers: { 'x-console': '1' } }, 'Model removed')}>Remove</Button>}
      </Group>
    </Panel>
  )
}

const BLANK = { label: '', base_url: '', model: '', api_key: '' }

function Models() {
  const [days, setDays] = useState('30')
  const list = useApi('/console/models?days=' + days, 10000)
  const [form, setForm] = useState(null)
  const field = (name) => ({ value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }) })
  const add = (e) => {
    e.preventDefault()
    call('/console/models', form).then(() => { toast('Model added. Press Test and use to switch to it.'); setForm(null); return list.reload() }).catch(fail)
  }
  return (
    <Panel title="AI models" mb="md" action={<Button size="xs" onClick={() => setForm(BLANK)}>Add model</Button>}>
      <Text size="sm" c="dimmed" mb="sm">Rules read every message first; the active model is asked only when they cannot. OpenAI-compatible chat APIs only.</Text>
      <SegmentedControl size="xs" data={PERIODS} value={days} onChange={setDays} aria-label="Usage period" mb="sm" />
      <Problem error={list.error} />
      {!list.data ? <Skeleton h={160} /> : (
        <>
          {list.data.rules_only && <Alert variant="light" mb="sm">No AI model is in use. The rules answer on their own.</Alert>}
          <SimpleGrid cols={{ base: 1, md: 2 }}>{list.data.models.map((m) => <Model key={m.id} m={m} onChange={list.reload} />)}</SimpleGrid>
        </>
      )}
      <Modal opened={!!form} onClose={() => setForm(null)} title="Add a model">
        {form && (
          <form onSubmit={add}>
            <Stack gap="sm">
              <TextInput label="Name shown here" required maxLength={60} {...field('label')} />
              <TextInput label="API base URL" description="For example https://api.groq.com/openai/v1" required {...field('base_url')} />
              <TextInput label="Model identifier" required {...field('model')} />
              <PasswordInput label="API key" description="Stored encrypted, never shown again. Leave empty to reuse the environment key on the same URL." {...field('api_key')} />
              <Button type="submit">Save</Button>
            </Stack>
          </form>
        )}
      </Modal>
    </Panel>
  )
}

export default function Controls({ info, reload }) {
  const controls = useApi('/console/controls', 10000)
  const [pending, setPending] = useState(null) // the ticks show the choice while it is being saved
  if (!info || !controls.data) return controls.error ? <Problem error={controls.error} /> : <Skeleton h={300} />
  const { home_cards: saved, available_cards: cards, kill_switch_updated: updated } = controls.data
  const selected = pending || saved
  const save = (next) => {
    setPending(next)
    return call('/console/home-cards', { cards: next }).then(() => Promise.all([controls.reload(), reload()])).catch(fail).finally(() => setPending(null))
  }
  return (
    <>
      <PageHead title="Controls" note="AI on or off, which model it uses, and what the homepage shows." />
      <KillSwitch info={info} reload={reload} updated={updated} after={controls.reload} />
      <Models />
      <Panel title="Homepage cards">
        <Text size="sm" c="dimmed" mb="sm">Shared by all operators. Hiding a card deletes nothing.</Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          {cards.map((key) => (
            <Checkbox key={key} label={CARDS[key][0]} checked={selected.includes(key)}
              onChange={(e) => save(e.target.checked ? [...selected, key] : selected.filter((c) => c !== key))} />
          ))}
        </SimpleGrid>
      </Panel>
    </>
  )
}
