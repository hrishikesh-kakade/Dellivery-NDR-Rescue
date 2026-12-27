import { ActionIcon, Anchor, Badge, Grid, Group, SimpleGrid, Text } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { call, fail, useApi } from '../api'
import { Composer, Messages } from '../conversation'
import { duration, Empty, Handler, LANGUAGES, Panel, State, when, words } from '../ui'

const ROTATE_MS = 6000

const Fact = ({ label, children }) => <div><Text size="xs" c="dimmed">{label}</Text><Text size="sm" fw={600} component="div">{children}</Text></div>

const waited = (since) => duration(Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 60000)))

function Conversation({ item, onOpen, reload, onDraft }) {
  const detail = useApi('/console/cases/' + item.id, 5000)
  // A newer message seen by the overview refreshes the thread at once.
  const { reload: refresh } = detail
  useEffect(() => { refresh() }, [item.last_message_at, refresh])
  const send = (text) => call(`/console/cases/${item.id}/send`, { text }).then(() => { refresh(); reload() }).catch((e) => { fail(e); return false })
  return (
    <Panel title="Latest conversation" h="100%" action={<Anchor size="sm" component="button" onClick={() => onOpen(item.id)}>Open {item.awb}</Anchor>}>
      <Text size="xs" c="dimmed" mb="xs">{item.awb} · {item.brand} · last message {when(item.last_message_at)}</Text>
      <Messages messages={detail.data?.messages || []} paymentLink={detail.data?.payment_link} height={250} />
      <Composer onSend={send} onDraft={onDraft} placeholder="Reply as operator (takes over)" />
    </Panel>
  )
}

// The case card and the conversation share one selection, so they can never show different cases.
export default function Handling({ info, onOpen, reload }) {
  const items = info.active
  const [shown, setShown] = useState(null)
  const [hover, setHover] = useState(false)
  const [focus, setFocus] = useState(false)
  const [drafting, setDrafting] = useState(false)
  const held = hover || focus || drafting
  const fresh = shown && items.find((c) => c.id === shown.id)
  // While someone is reading or typing, keep their case even if it just left the list.
  const item = fresh || (held && shown) || items[0] || null
  const index = item ? items.findIndex((c) => c.id === item.id) : -1

  useEffect(() => {
    if (item && item.id !== shown?.id) { setShown(item); setDrafting(false) }
  }, [item, shown])

  const step = (by) => {
    if (items.length) setShown(items[(Math.max(index, 0) + by + items.length) % items.length])
    setDrafting(false)
  }
  // The data refreshes every few seconds; the timer must not restart each time it does.
  const next = useRef(step)
  useEffect(() => { next.current = step })
  useEffect(() => {
    if (held || items.length < 2) return undefined
    const timer = setTimeout(() => next.current(1), ROTATE_MS)
    return () => clearTimeout(timer)
  }, [held, items.length, item?.id])

  const busy = info.now.processing.some((c) => c.id === item?.id)
  return (
    <Grid mb="md" onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
      onFocus={(e) => setFocus(e.target.matches(':focus-visible'))} onBlur={(e) => e.currentTarget.contains(e.relatedTarget) || setFocus(false)}>
      <Grid.Col span={{ base: 12, lg: 5 }}>
        <Panel title="Latest open case with the AI" h="100%" data-testid="carousel"
          action={item && <Badge variant="dot" color={busy ? 'teal' : held ? 'gray' : 'blue'}>{busy ? 'Processing now' : held ? 'Paused' : `${index + 1} of ${items.length}`}</Badge>}>
          {!item ? <Empty title="No open case with the AI" note="Cases appear here while the AI is waiting on a customer." /> : (
            <>
              <div key={item.id} className="slide">
                <Group justify="space-between" mb="sm" wrap="nowrap">
                  <Anchor component="button" fw={800} fz="lg" onClick={() => onOpen(item.id)}>{item.awb}</Anchor>
                  <Handler item={{ ...item, control_mode: item.handler }} />
                </Group>
                <SimpleGrid cols={2}>
                  <Fact label="Brand">{item.brand}</Fact>
                  <Fact label="City">{item.city}</Fact>
                  <Fact label="Reason">{words(item.reason_code)}</Fact>
                  <Fact label="Language">{LANGUAGES.find((l) => l.value === item.language)?.label || 'Not known'}</Fact>
                  <Fact label="State"><State value={item.state} /></Fact>
                  <Fact label="With AI for">{item.since ? waited(item.since) : '–'}</Fact>
                </SimpleGrid>
              </div>
              <Group justify="center" mt="md" gap={6}>
                <ActionIcon variant="default" onClick={() => step(-1)} disabled={items.length < 2} aria-label="Previous case"><IconChevronLeft size={16} /></ActionIcon>
                {items.map((c) => <button type="button" key={c.id} className={`pip ${c.id === item.id ? 'on' : ''}`} aria-label={`Show ${c.awb}`} onClick={() => { setShown(c); setDrafting(false) }} />)}
                <ActionIcon variant="default" onClick={() => step(1)} disabled={items.length < 2} aria-label="Next case"><IconChevronRight size={16} /></ActionIcon>
              </Group>
            </>
          )}
        </Panel>
      </Grid.Col>
      <Grid.Col span={{ base: 12, lg: 7 }}>
        {item ? <Conversation key={item.id} item={item} onOpen={onOpen} reload={reload} onDraft={setDrafting} />
          : <Panel title="Latest conversation" h="100%"><Empty title="No open conversation" note="Past conversations are in NDR cases." /></Panel>}
      </Grid.Col>
    </Grid>
  )
}
